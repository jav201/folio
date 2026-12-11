"""Unit tests for folio.fileops: pre-flight safety, collision policies, partial failures, rename, mkdir."""
from __future__ import annotations

import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from folio.fileops import (
    FileOpError,
    execute_extract,
    execute_transfer,
    execute_zip,
    plan_extract,
    plan_transfer,
    plan_zip,
    safe_create_file,
    safe_create_folder,
    safe_rename,
    send_to_trash,
)


def test_copy_keep_both_creates_numbered_copies_without_overwrite(tmp_path: Path):
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()

    src_file = src_dir / "report.docx"
    src_file.write_text("new content", encoding="utf-8")
    existing = dst_dir / "report.docx"
    existing.write_text("original content", encoding="utf-8")

    plan1 = plan_transfer("COPY", [str(src_file)], str(dst_dir), policy="keep_both")
    assert plan1.can_commit is True
    assert plan1.collision_count == 1
    assert Path(plan1.items[0].resolved_destination).name == "report - copy.docx"

    out1 = execute_transfer(plan1)
    assert len(out1.succeeded) == 1
    assert existing.read_text(encoding="utf-8") == "original content"
    assert (dst_dir / "report - copy.docx").read_text(encoding="utf-8") == "new content"

    # Second copy increments to `- copy 2`
    plan2 = plan_transfer("COPY", [str(src_file)], str(dst_dir), policy="keep_both")
    assert Path(plan2.items[0].resolved_destination).name == "report - copy 2.docx"
    out2 = execute_transfer(plan2)
    assert len(out2.succeeded) == 1
    assert (dst_dir / "report - copy 2.docx").exists()


def test_skip_and_overwrite_policies_behave_explicitly(tmp_path: Path):
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    src_file = src_dir / "data.csv"
    src_file.write_text("v2", encoding="utf-8")
    dst_file = dst_dir / "data.csv"
    dst_file.write_text("v1", encoding="utf-8")

    skip_plan = plan_transfer("COPY", [str(src_file)], str(dst_dir), policy="skip")
    skip_out = execute_transfer(skip_plan)
    assert len(skip_out.skipped) == 1
    assert len(skip_out.succeeded) == 0
    assert dst_file.read_text(encoding="utf-8") == "v1"

    ow_plan = plan_transfer("COPY", [str(src_file)], str(dst_dir), policy="overwrite")
    ow_out = execute_transfer(ow_plan)
    assert len(ow_out.succeeded) == 1
    assert dst_file.read_text(encoding="utf-8") == "v2"


def test_self_containment_and_same_folder_move_are_blocked(tmp_path: Path):
    proj = tmp_path / "proj"
    child = proj / "sub"
    child.mkdir(parents=True)
    f = proj / "a.txt"
    f.write_text("x", encoding="utf-8")

    # Cannot copy/move a folder into itself or its descendant
    bad_copy = plan_transfer("COPY", [str(proj)], str(child))
    assert bad_copy.can_commit is False
    assert bad_copy.blocked_count == 1
    assert "inside itself" in bad_copy.items[0].blocked_reason

    # Cannot move a file onto the exact folder it already lives in
    bad_move = plan_transfer("MOVE", [str(f)], str(proj))
    assert bad_move.can_commit is False
    assert bad_move.blocked_count == 1


def test_move_folder_preserves_contents_and_partial_failure_reports_honestly(tmp_path: Path):
    src_root = tmp_path / "src"
    dst_root = tmp_path / "dst"
    bundle = src_root / "bundle"
    bundle.mkdir(parents=True)
    dst_root.mkdir()
    (bundle / "inner.txt").write_text("payload", encoding="utf-8")
    vanishing = src_root / "vanish.txt"
    vanishing.write_text("gone soon", encoding="utf-8")

    plan = plan_transfer("MOVE", [str(bundle), str(vanishing)], str(dst_root))
    assert plan.can_commit is True

    # Delete second source after planning to force a real runtime partial failure
    vanishing.unlink()
    outcome = execute_transfer(plan)
    assert len(outcome.succeeded) == 1
    assert len(outcome.failed) == 1
    assert (dst_root / "bundle" / "inner.txt").read_text(encoding="utf-8") == "payload"
    assert not bundle.exists()


def test_cancel_event_stops_transfer_before_remaining_items(tmp_path: Path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    f1 = src / "one.txt"
    f1.write_text("1", encoding="utf-8")

    plan = plan_transfer("COPY", [str(f1)], str(dst))
    ev = threading.Event()
    ev.set()
    outcome = execute_transfer(plan, cancel_event=ev)
    assert outcome.cancelled is True
    assert len(outcome.succeeded) == 0
    assert not (dst / "one.txt").exists()


def test_execute_transfer_reports_progress_and_cancels_mid_directory_copy(tmp_path: Path):
    src = tmp_path / "src"
    dst = tmp_path / "dst"
    big_dir = src / "pack"
    big_dir.mkdir(parents=True)
    dst.mkdir()
    for i in range(4):
        (big_dir / f"f{i}.bin").write_bytes(b"DATA")
    extra = src / "tail.txt"
    extra.write_text("tail", encoding="utf-8")

    # 1. Verify on_progress fires sequentially for every planned item
    plan_ok = plan_transfer("COPY", [str(big_dir), str(extra)], str(dst))
    seen: list[tuple[int, int, str]] = []
    outcome_ok = execute_transfer(plan_ok, on_progress=lambda i, t, n: seen.append((i, t, n)))
    assert outcome_ok.cancelled is False
    assert len(outcome_ok.succeeded) == 2
    assert seen == [(1, 2, "pack"), (2, 2, "tail.txt")]

    # 2. Verify cooperative cancel mid-transfer halts before remaining items without recording failure
    dst2 = tmp_path / "dst2"
    dst2.mkdir()
    ev = threading.Event()
    plan_cancel = plan_transfer("COPY", [str(big_dir), str(extra)], str(dst2))

    def _cancel_on_first(idx: int, _total: int, _name: str) -> None:
        if idx == 1:
            ev.set()

    outcome_cancel = execute_transfer(plan_cancel, cancel_event=ev, on_progress=_cancel_on_first)
    assert outcome_cancel.cancelled is True
    assert outcome_cancel.failed == ()
    assert not (dst2 / "tail.txt").exists()


def test_safe_rename_and_safe_create_folder_enforce_safety(tmp_path: Path):
    f1 = tmp_path / "old.txt"
    f2 = tmp_path / "taken.txt"
    f1.write_text("hello", encoding="utf-8")
    f2.write_text("keep", encoding="utf-8")

    # Rejects path traversal and sibling collision
    with pytest.raises(FileOpError, match="path separators"):
        safe_rename(f1, "../escape.txt")
    with pytest.raises(FileOpError, match="already exists"):
        safe_rename(f1, "taken.txt")

    renamed = safe_rename(f1, "new.txt")
    assert renamed.name == "new.txt"
    assert renamed.read_text(encoding="utf-8") == "hello"
    assert not f1.exists()

    # Create folder and reject duplicate / traversal
    created = safe_create_folder(tmp_path, "sub_new")
    assert created.is_dir()
    with pytest.raises(FileOpError, match="already exists"):
        safe_create_folder(tmp_path, "sub_new")
    with pytest.raises(FileOpError, match="path separators"):
        safe_create_folder(tmp_path, "a/b")


def test_zip_create_keep_both_deduplicates_names_and_handles_cancel(tmp_path: Path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    out_dir = tmp_path / "out"
    for d in (dir_a, dir_b, out_dir):
        d.mkdir()
    f_a = dir_a / "notes.txt"
    f_b = dir_b / "notes.txt"
    f_a.write_text("from A", encoding="utf-8")
    f_b.write_text("from B", encoding="utf-8")
    (dir_b / "sub").mkdir()
    (dir_b / "sub" / "cal.csv").write_text("rpm,nm\n1000,120\n", encoding="utf-8")

    plan1 = plan_zip([str(f_a), str(f_b), str(dir_b / "sub")], str(out_dir), "release_pack")
    assert plan1.can_commit is True
    assert plan1.archive_name == "release_pack.zip"
    out1 = execute_zip(plan1)
    assert out1.error == ""
    assert out1.files_added == 3
    with zipfile.ZipFile(out1.archive_path, "r") as zf:
        names = set(zf.namelist())
        assert "notes.txt" in names
        assert "notes (2).txt" in names
        assert "sub/cal.csv" in names

    # Second zip with same name under default KEEP BOTH -> creates "release_pack - copy.zip"
    plan2 = plan_zip([str(f_a)], str(out_dir), "release_pack.zip", policy="keep_both")
    assert plan2.collision is True
    assert plan2.archive_name == "release_pack - copy.zip"
    out2 = execute_zip(plan2)
    assert Path(out2.archive_path).name == "release_pack - copy.zip"
    assert Path(out2.archive_path).exists()

    # Cancelled zip discards temp archive cleanly without leaving partial output
    ev = threading.Event()
    ev.set()
    plan3 = plan_zip([str(f_a)], str(out_dir), "aborted.zip")
    out3 = execute_zip(plan3, cancel_event=ev)
    assert out3.cancelled is True
    assert not (out_dir / "aborted.zip").exists()
    assert list(out_dir.glob(".folio-zip-*")) == []


def test_zip_extract_blocks_zip_slip_and_extracts_clean_archive(tmp_path: Path):
    evil_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil_zip, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    evil_dest = tmp_path / "extract_evil"
    evil_plan = plan_extract(str(evil_zip), str(evil_dest))
    assert evil_plan.can_commit is False
    assert "../escape.txt" in evil_plan.unsafe_entries
    evil_out = execute_extract(evil_plan)
    assert evil_out.extracted == ()
    assert not (tmp_path / "escape.txt").exists()

    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("docs/readme.txt", "hello folio")
        zf.writestr("cal.csv", "a,b\n1,2\n")

    dest_new = tmp_path / "good_out"
    plan = plan_extract(str(good_zip), str(dest_new), policy="keep_both")
    assert plan.can_commit is True
    assert plan.will_create_dir is True
    assert plan.entry_count == 2

    out = execute_extract(plan)
    assert len(out.extracted) == 2
    assert (dest_new / "docs" / "readme.txt").read_text(encoding="utf-8") == "hello folio"
    assert (dest_new / "cal.csv").read_text(encoding="utf-8") == "a,b\n1,2\n"

    # Re-extracting under KEEP BOTH preserves existing files without overwrite
    out_again = execute_extract(plan_extract(str(good_zip), str(dest_new), policy="keep_both"))
    assert len(out_again.extracted) == 2
    assert (dest_new / "cal - copy.csv").exists()


def test_send_to_trash_dispatches_win32_gio_and_xdg_fallback(monkeypatch, tmp_path: Path):
    f1 = tmp_path / "old_log.txt"
    f1.write_text("log", encoding="utf-8")

    # 1. Windows Recycle Bin seam
    win_calls: list[str] = []
    res_win = send_to_trash([str(f1)], platform_name="win32", win32_trash_fn=lambda p: win_calls.append(p))
    assert res_win.backend == "win32-recycle-bin"
    assert res_win.trashed == (str(f1),)
    assert win_calls == [str(f1)]

    # 2. Linux gio trash argv-list seam
    cmds: list[list[str]] = []

    def fake_run(argv, **_kw):
        cmds.append(list(argv))
        return SimpleNamespace(returncode=0, stderr="")

    res_gio = send_to_trash(
        [str(f1)],
        platform_name="linux",
        which=lambda name: "/usr/bin/gio" if name == "gio" else None,
        run_cmd=fake_run,
    )
    assert res_gio.backend == "gio-trash"
    assert cmds == [["/usr/bin/gio", "trash", "--", str(f1)]]

    # 3. Pure XDG Trash fallback (isolated XDG_DATA_HOME, never touches real user Trash)
    xdg_home = tmp_path / "xdg_data"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg_home))
    res_xdg = send_to_trash(
        [str(f1)],
        platform_name="linux",
        which=lambda _name: None,
    )
    assert res_xdg.backend == "xdg-trash"
    assert res_xdg.trashed == (str(f1),)
    assert not f1.exists()
    assert (xdg_home / "Trash" / "files" / "old_log.txt").read_text(encoding="utf-8") == "log"
    assert (xdg_home / "Trash" / "info" / "old_log.txt.trashinfo").exists()


def test_safe_rename_and_create_folder_block_windows_reserved_names_illegal_chars_and_trailing_dots(tmp_path: Path):
    src = tmp_path / "clean.txt"
    src.write_text("ok", encoding="utf-8")

    bad_names = (
        "CON",
        "prn",
        "AUX",
        "nul.txt",
        "COM1",
        "lpt9.log",
        "bad<name.txt",
        "bad>name.txt",
        "bad:name.txt",
        'bad"name.txt',
        "bad|name.txt",
        "bad?name.txt",
        "bad*name.txt",
        "ctrl\x07bell.txt",
        "trailing_dot.",
    )
    for bad in bad_names:
        with pytest.raises(FileOpError):
            safe_rename(str(src), bad)
        with pytest.raises(FileOpError):
            safe_create_folder(str(tmp_path), bad)

    # Valid names with dots, brackets, or reserved-looking prefixes remain allowed
    for ok_name in ("console.txt", "com10.log", "report[2026].txt", ".hidden_cfg"):
        created = safe_create_folder(str(tmp_path), ok_name)
        assert created.is_dir()
        created.rmdir()


def test_safe_create_file_uses_exact_literal_extension_and_refuses_overwrite(tmp_path: Path):
    exact_names = ("notes.md", "script.ps1", "torque.a2l", ".env", "Makefile", "release.tar.gz")
    for fname in exact_names:
        created = safe_create_file(str(tmp_path), fname)
        assert created.is_file()
        assert created.name == fname
        assert created.stat().st_size == 0
        # Never appends .txt on any extension or extensionless filename
        assert not (tmp_path / f"{fname}.txt").exists()

    # Refuses silent overwrite of existing file content
    existing = tmp_path / "notes.md"
    existing.write_text("keep me", encoding="utf-8")
    with pytest.raises(FileOpError, match="already exists"):
        safe_create_file(str(tmp_path), "notes.md")
    assert existing.read_text(encoding="utf-8") == "keep me"

    # Blocks Windows-reserved device names, illegal chars, and trailing dot
    for bad in ("CON.txt", "nul", "bad:file.md", "foo."):
        with pytest.raises(FileOpError):
            safe_create_file(str(tmp_path), bad)
