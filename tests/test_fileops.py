"""Unit tests for folio.fileops: pre-flight safety, collision policies, partial failures, rename, mkdir."""
from __future__ import annotations

import threading
from pathlib import Path

import pytest

from folio.fileops import (
    FileOpError,
    execute_transfer,
    plan_transfer,
    safe_create_folder,
    safe_rename,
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
