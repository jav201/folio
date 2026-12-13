"""Independent core test suite for inc-2 (bookmarks and fileops hardening).

Covers R-BK-001, R-BK-002, R-FO-001, and R-FO-002.
All filesystem operations stay strictly inside pytest tmp_path and isolated
trash seams; operator state and real Trash are never touched.
"""
from __future__ import annotations

import builtins
import errno
import json
import os
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from folio.bookmarks import DEFAULT_GROUP, BookmarkStore
from folio.fileops import (
    ExtractPlan,
    FileOpError,
    OperationPlan,
    TrashOutcome,
    ZipPlan,
    plan_extract,
    plan_transfer,
    plan_zip,
    safe_create_file,
    safe_create_folder,
    safe_rename,
    send_to_trash,
)


from contextlib import contextmanager


def _is_non_root() -> bool:
    return os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() != 0


@contextmanager
def _deleted_cwd(path: Path):
    """Enter a deleted cwd on POSIX, or simulate ENOENT from os.getcwd() on Windows."""
    if os.name != "nt":
        path.mkdir(parents=True, exist_ok=True)
        orig_cwd = os.getcwd()
        try:
            os.chdir(path)
            path.rmdir()
            yield
        finally:
            os.chdir(orig_cwd)
    else:
        orig_getcwd = os.getcwd

        def _missing_cwd() -> str:
            raise FileNotFoundError(errno.ENOENT, "No such file or directory")

        os.getcwd = _missing_cwd  # type: ignore[assignment]
        try:
            yield
        finally:
            os.getcwd = orig_getcwd  # type: ignore[assignment]


def _patch_stat_for_target(
    monkeypatch: pytest.MonkeyPatch,
    match_substr: str,
    exc: Exception,
    *,
    include_lstat: bool = True,
) -> None:
    """Raise exc from os.stat (and optionally os.lstat) only for paths containing match_substr."""
    real_stat = os.stat
    real_lstat = os.lstat

    def _stat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
        if isinstance(p, (str, os.PathLike)) and match_substr in str(os.fspath(p)):
            raise exc
        return real_stat(p, *args, **kwargs)

    monkeypatch.setattr(os, "stat", _stat)
    if include_lstat:
        def _lstat(p: Any, *args: Any, **kwargs: Any) -> os.stat_result:
            if isinstance(p, (str, os.PathLike)) and match_substr in str(os.fspath(p)):
                raise exc
            return real_lstat(p, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", _lstat)


def _patch_path_resolve_for_target(
    monkeypatch: pytest.MonkeyPatch,
    match_substr: str,
    exc: Exception,
) -> None:
    """Raise exc from Path.resolve only for Path objects matching match_substr."""
    real_resolve = Path.resolve

    def _resolve(self: Path, *args: Any, **kwargs: Any) -> Path:
        if match_substr in str(self):
            raise exc
        return real_resolve(self, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", _resolve)


def _plan_error_reasons(plan: OperationPlan | ZipPlan | ExtractPlan) -> list[str]:
    """Collect all non-empty error/blocked reason strings reported by a plan."""
    reasons: list[str] = []
    for attr in ("destination_error", "archive_error", "name_error", "blocked_reason"):
        val = getattr(plan, attr, "")
        if isinstance(val, str) and val.strip():
            reasons.append(val.strip())
    for item in getattr(plan, "items", ()):
        br = getattr(item, "blocked_reason", "")
        if isinstance(br, str) and br.strip():
            reasons.append(br.strip())
    for blocked in getattr(plan, "blocked_sources", ()):
        if isinstance(blocked, tuple) and len(blocked) >= 2 and str(blocked[1]).strip():
            reasons.append(str(blocked[1]).strip())
        elif str(blocked).strip():
            reasons.append(str(blocked).strip())
    for unsafe in getattr(plan, "unsafe_entries", ()):
        if str(unsafe).strip():
            reasons.append(str(unsafe).strip())
    return reasons


# ---------------------------------------------------------------------------
# R-BK-001: Safe bookmark relinking (BookmarkStore.relink_path)
# ---------------------------------------------------------------------------


def test_r_bk_001_rejects_empty_quoted_nul_and_missing_targets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    store_file = tmp_path / "bookmarks.json"
    old_offline = tmp_path / "offline_root"
    valid_target = tmp_path / "valid_target"
    valid_target.mkdir()
    regular_file = tmp_path / "not_a_dir.txt"
    regular_file.write_text("file", encoding="utf-8")

    store = BookmarkStore(storage_path=store_file)
    store.pin(str(old_offline), label="OrigPin", group="Work")

    # T-53: empty, whitespace, quoted-empty, NUL, missing, and file targets raise ValueError
    invalid_targets = (
        "",
        "   ",
        "\t\n",
        '""',
        "''",
        ' "   " ',
        "bad\x00path",
        f"{valid_target}\x00suffix",
        str(tmp_path / "does_not_exist"),
        str(regular_file),
    )
    for bad in invalid_targets:
        with pytest.raises(ValueError):
            store.relink_path(str(old_offline), bad)

    # Original pin remains intact after failed relink attempts
    assert store.pins_in_group("Work")[0].label == "OrigPin"
    assert store.pins_in_group("Work")[0].path == str(old_offline)

    # Positive control: valid readable dir (including quoted form) relinks cleanly
    summary = store.relink_path(str(old_offline), f'  "{valid_target}"  ')
    assert summary.offline is False
    assert summary.label == "OrigPin"
    assert summary.group == "Work"
    assert Path(summary.path).resolve() == valid_target.resolve()


def test_r_bk_001_rejects_real_chmod_000_directory(tmp_path: Path) -> None:
    if not _is_non_root():
        pytest.skip("chmod 0o000 directory access is bypassed when running as root")

    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    old_offline = tmp_path / "offline_root"
    store.pin(str(old_offline), label="NetShare", group="Work")

    locked_dir = tmp_path / "locked_target"
    locked_dir.mkdir()
    os.chmod(locked_dir, 0o000)
    try:
        # T-54: real chmod 0o000 dir must raise ValueError (not PermissionError, not succeed)
        with pytest.raises(ValueError):
            store.relink_path(str(old_offline), str(locked_dir))
    finally:
        os.chmod(locked_dir, 0o755)

    # Store was not mutated to point at the inaccessible directory
    assert store.pins_in_group("Work")[0].path == str(old_offline)


def test_r_bk_001_rejects_real_symlink_loop_target(tmp_path: Path) -> None:
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    old_offline = tmp_path / "offline_root"
    store.pin(str(old_offline), label="LoopPin", group="Work")

    loop_a = tmp_path / "loop_a"
    loop_b = tmp_path / "loop_b"
    os.symlink(loop_b, loop_a)
    os.symlink(loop_a, loop_b)

    # Real symlink loop raises ValueError, never unhandled RuntimeError or OSError
    with pytest.raises(ValueError):
        store.relink_path(str(old_offline), str(loop_a))


def test_r_bk_001_rejects_injected_resolve_permission_os_and_runtime_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    old_offline = tmp_path / "offline_root"
    store.pin(str(old_offline), label="InjectedPin", group="Work")

    target_dir = tmp_path / "resolve_boom_dir"
    target_dir.mkdir()

    # T-54 & negative control: Path.resolve raising PermissionError/OSError/RuntimeError -> ValueError
    for exc in (
        PermissionError(errno.EACCES, "Access denied on resolve"),
        OSError(errno.EIO, "SMB share unreachable"),
        RuntimeError("Symlink loop encountered"),
    ):
        with monkeypatch.context() as mp:
            _patch_path_resolve_for_target(mp, "resolve_boom_dir", exc)
            with pytest.raises(ValueError):
                store.relink_path(str(old_offline), str(target_dir))


def test_r_bk_001_relink_with_deleted_cwd_and_relative_old_path_does_not_crash(
    tmp_path: Path,
) -> None:
    store_file = tmp_path / "bookmarks.json"
    valid_target = tmp_path / "relocated_abs"
    valid_target.mkdir()
    valid_resolved = valid_target.resolve()

    # Seed store with both a stored relative pin and an absolute offline pin
    old_abs_offline = tmp_path / "offline_abs_pin"
    store_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(valid_resolved),
                "pins": [
                    {"label": "RelPin", "path": "rel_stored_dir", "group": "Work"},
                    {"label": "AbsOld", "path": str(old_abs_offline), "group": "Work"},
                ],
                "recents": [],
                "destinations": [],
            }
        ),
        encoding="utf-8",
    )
    store = BookmarkStore(storage_path=store_file)

    if os.name != "nt":
        ephemeral = tmp_path / "ephemeral_cwd"
        with _deleted_cwd(ephemeral):
            # Deleted cwd with relative old_path must raise ValueError (not FileNotFoundError)
            with pytest.raises(ValueError):
                store.relink_path("rel_old_path", str(valid_resolved))
            # Relinking an existing absolute pin while a stored relative pin exists must succeed cleanly
            summary = store.relink_path(str(old_abs_offline), str(valid_resolved))
    else:
        with pytest.raises(ValueError):
            store.relink_path("rel_old_path", str(valid_resolved))
        summary = store.relink_path(str(old_abs_offline), str(valid_resolved))

    assert summary.offline is False
    assert Path(summary.path).resolve() == valid_resolved


# ---------------------------------------------------------------------------
# R-BK-002: Safe bookmark root listing and pin lookup
# ---------------------------------------------------------------------------


def test_r_bk_002_is_pinned_guards_empty_whitespace_nul_and_deleted_cwd(
    tmp_path: Path,
) -> None:
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    pinned_cwd = tmp_path / "pinned_cwd"
    pinned_cwd.mkdir()
    store.pin(str(pinned_cwd), label="PinnedCwd", group="Work")

    # Positive control on real pinned directory
    assert store.is_pinned(str(pinned_cwd)) is True

    # T-55 & negative control: chdir into the pinned dir so unguarded norm_key("") == cwd -> True!
    orig_cwd = os.getcwd()
    try:
        os.chdir(pinned_cwd)
        assert store.is_pinned("") is False
        assert store.is_pinned("   ") is False
        assert store.is_pinned("\t\n") is False
        assert store.is_pinned("bad\x00path") is False
        assert store.is_pinned(f"{pinned_cwd}\x00x") is False
    finally:
        os.chdir(orig_cwd)

    # T-55: deleted cwd with relative path "rel" returns False without raising FileNotFoundError
    ephemeral = tmp_path / "ephemeral_pinned"
    with _deleted_cwd(ephemeral):
        assert store.is_pinned("rel") is False
        assert store.is_pinned("") is False
        assert store.is_pinned("bad\x00path") is False


def test_r_bk_002_group_for_path_guards_empty_whitespace_nul_and_deleted_cwd(
    tmp_path: Path,
) -> None:
    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    pinned_cwd = tmp_path / "pinned_work_cwd"
    pinned_cwd.mkdir()
    store.pin(str(pinned_cwd), label="WorkCwd", group="Work")

    # Positive control on real pinned directory
    assert store.group_for_path(str(pinned_cwd)) == "Work"

    # T-56 & negative control: chdir into the Work-pinned dir so unguarded "" would return "Work"!
    orig_cwd = os.getcwd()
    try:
        os.chdir(pinned_cwd)
        assert store.group_for_path("") == DEFAULT_GROUP
        assert store.group_for_path("   ") == DEFAULT_GROUP
        assert store.group_for_path("\t\n") == DEFAULT_GROUP
        assert store.group_for_path("bad\x00path") == DEFAULT_GROUP
        assert store.group_for_path(f"{pinned_cwd}\x00x") == DEFAULT_GROUP
    finally:
        os.chdir(orig_cwd)

    # T-56: deleted cwd with relative path "rel" returns DEFAULT_GROUP without raising
    ephemeral = tmp_path / "ephemeral_group"
    with _deleted_cwd(ephemeral):
        assert store.group_for_path("rel") == DEFAULT_GROUP
        assert store.group_for_path("") == DEFAULT_GROUP
        assert store.group_for_path("bad\x00path") == DEFAULT_GROUP


def test_r_bk_002_all_roots_by_frecency_default_handles_hostile_and_locked_roots(
    tmp_path: Path,
) -> None:
    good_dir = tmp_path / "good_root"
    good_dir.mkdir()
    missing_dir = tmp_path / "missing_root"
    locked_parent = tmp_path / "locked_parent"
    locked_child = locked_parent / "inner_root"
    locked_child.mkdir(parents=True)

    store_file = tmp_path / "bookmarks.json"
    store_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(good_dir),
                "pins": [
                    {"label": "Good", "path": str(good_dir), "group": "Work"},
                    {"label": "Missing", "path": str(missing_dir), "group": "Work"},
                    {"label": "Locked", "path": str(locked_child), "group": "Work"},
                    {"label": "NulRoot", "path": "bad\x00path", "group": "Work"},
                    {"label": "EmptyRoot", "path": "", "group": "Work"},
                    {"label": "RelRoot", "path": "relative_stored_root", "group": "Work"},
                ],
                "recents": [],
                "destinations": [],
            }
        ),
        encoding="utf-8",
    )
    store = BookmarkStore(storage_path=store_file)

    orig_cwd = os.getcwd()
    try:
        os.chdir(good_dir)
        if _is_non_root():
            os.chmod(locked_parent, 0o000)
        try:
            # Default exists_fn (safe_is_dir) must never raise on NUL, empty, or locked roots
            roots = store.all_roots_by_frecency()
            by_label = {r.label: r for r in roots}
            assert by_label["Good"].offline is False
            assert by_label["Missing"].offline is True
            if _is_non_root():
                assert by_label["Locked"].offline is True
            if "NulRoot" in by_label:
                assert by_label["NulRoot"].offline is True
            if "EmptyRoot" in by_label:
                assert by_label["EmptyRoot"].offline is True
        finally:
            if _is_non_root():
                os.chmod(locked_parent, 0o755)
    finally:
        os.chdir(orig_cwd)

    # Under deleted cwd, all_roots_by_frecency still tolerates stored relative pin without crashing
    ephemeral = tmp_path / "ephemeral_frecency"
    with _deleted_cwd(ephemeral):
        roots_deleted_cwd = store.all_roots_by_frecency()

    assert any(r.label == "Good" and r.offline is False for r in roots_deleted_cwd)


def test_r_bk_002_all_roots_by_frecency_catches_custom_exists_fn_errors(
    tmp_path: Path,
) -> None:
    good_dir = tmp_path / "healthy_root"
    flaky_dir = tmp_path / "flaky_net_root"
    good_dir.mkdir()
    flaky_dir.mkdir()

    store = BookmarkStore(storage_path=tmp_path / "bookmarks.json")
    store.pin(str(good_dir), label="Healthy", group="Work")
    store.pin(str(flaky_dir), label="FlakyNet", group="Work")

    # T-57: custom exists_fn raising PermissionError, OSError, RuntimeError, or ValueError -> offline=True
    for exc in (
        PermissionError(errno.EACCES, "SMB denied"),
        OSError(errno.EIO, "SMB disconnected"),
        RuntimeError("symlink loop"),
        ValueError("invalid path"),
    ):
        def _exists(path: str, _exc: Exception = exc) -> bool:
            if "flaky_net_root" in path:
                raise _exc
            return True

        roots = store.all_roots_by_frecency(exists_fn=_exists)
        by_label = {r.label: r for r in roots}
        assert by_label["Healthy"].offline is False
        assert by_label["FlakyNet"].offline is True


# ---------------------------------------------------------------------------
# R-FO-001: Safe file operation planning (plan_transfer, plan_zip, plan_extract)
# ---------------------------------------------------------------------------


def test_r_fo_001_plan_transfer_copy_and_move_reject_hostile_and_restricted_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_dir = tmp_path / "src"
    dst_dir = tmp_path / "dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    good_file = src_dir / "item.txt"
    good_file.write_text("payload", encoding="utf-8")

    # Symlink destination pointing to a real directory MUST remain rejected
    sym_dst = tmp_path / "sym_dst"
    sym_dst.symlink_to(dst_dir)

    # Real symlink loop
    loop_a = tmp_path / "loop_a"
    loop_b = tmp_path / "loop_b"
    os.symlink(loop_b, loop_a)
    os.symlink(loop_a, loop_b)

    monkeypatch.chdir(src_dir)

    for verb in ("COPY", "MOVE"):
        # Positive control
        ok_plan = plan_transfer(verb, [str(good_file)], str(dst_dir))
        assert isinstance(ok_plan, OperationPlan)
        assert ok_plan.can_commit is True

        # T-58: empty "" and whitespace sources MUST NOT plan cwd (src_dir)!
        for bad_src in ("", "   ", "bad\x00src", str(loop_a)):
            plan = plan_transfer(verb, [bad_src], str(dst_dir))
            assert isinstance(plan, OperationPlan)
            assert plan.can_commit is False
            assert _plan_error_reasons(plan)
            # Ensure cwd was never accepted as a committable source
            assert all(item.blocked_reason for item in plan.items) or plan.destination_error

        # Invalid destinations: empty, whitespace, NUL, symlink destination, symlink loop
        for bad_dst in ("", "   ", "bad\x00dst", str(sym_dst), str(loop_a)):
            plan = plan_transfer(verb, [str(good_file)], bad_dst)
            assert isinstance(plan, OperationPlan)
            assert plan.can_commit is False
            assert plan.destination_error.strip() != ""

    # Real chmod 0o000 parent on source and destination (non-root)
    if _is_non_root():
        locked_parent = tmp_path / "locked_transfer_parent"
        locked_src = locked_parent / "secret.txt"
        locked_dst = locked_parent / "inner_dst"
        locked_dst.mkdir(parents=True)
        locked_src.write_text("secret", encoding="utf-8")
        os.chmod(locked_parent, 0o000)
        try:
            for verb in ("COPY", "MOVE"):
                p_src = plan_transfer(verb, [str(locked_src)], str(dst_dir))
                assert p_src.can_commit is False
                assert _plan_error_reasons(p_src)

                p_dst = plan_transfer(verb, [str(good_file)], str(locked_dst))
                assert p_dst.can_commit is False
                assert p_dst.destination_error.strip() != ""
        finally:
            os.chmod(locked_parent, 0o755)

    # Deleted cwd with relative source or destination must not raise FileNotFoundError
    ephemeral = tmp_path / "ephemeral_transfer_cwd"
    with _deleted_cwd(ephemeral):
        for verb in ("COPY", "MOVE"):
            p_rel_src = plan_transfer(verb, ["rel_src"], str(dst_dir))
            assert isinstance(p_rel_src, OperationPlan)
            assert p_rel_src.can_commit is False
            assert _plan_error_reasons(p_rel_src)

            p_rel_dst = plan_transfer(verb, [str(good_file)], "rel_dst")
            assert isinstance(p_rel_dst, OperationPlan)
            assert p_rel_dst.can_commit is False
            assert p_rel_dst.destination_error.strip() != ""


def test_r_fo_001_plan_transfer_handles_injected_permission_os_and_keep_both_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_dir = tmp_path / "src_inj"
    dst_dir = tmp_path / "dst_inj"
    src_dir.mkdir()
    dst_dir.mkdir()
    src_file = src_dir / "report.txt"
    src_file.write_text("new", encoding="utf-8")
    (dst_dir / "report.txt").write_text("old", encoding="utf-8")

    # T-58: destination probing raising PermissionError / OSError / RuntimeError -> uncommittable plan
    for exc in (
        PermissionError(errno.EACCES, "SMB dst denied"),
        OSError(errno.EIO, "SMB dst offline"),
        RuntimeError("dst loop"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "dst_inj", exc, include_lstat=True)
            for verb in ("COPY", "MOVE"):
                plan = plan_transfer(verb, [str(src_file)], str(dst_dir))
                assert isinstance(plan, OperationPlan)
                assert plan.can_commit is False
                assert plan.destination_error.strip() != ""

    # Negative control: raw Path.resolve raising PermissionError / RuntimeError / OSError / ValueError
    # must produce an uncommittable plan (never escape unhandled and never fail open on symlinks!)
    sym_src = src_dir / "sym_inj_src"
    sym_src.symlink_to(src_file)
    for exc in (
        PermissionError(errno.EACCES, "resolve denied"),
        RuntimeError("symlink loop on resolve"),
        OSError(errno.EIO, "resolve network error"),
        ValueError("invalid symlink target"),
    ):
        with monkeypatch.context() as mp:
            _patch_path_resolve_for_target(mp, "dst_inj", exc)
            for verb in ("COPY", "MOVE"):
                plan = plan_transfer(verb, [str(src_file)], str(dst_dir))
                assert isinstance(plan, OperationPlan)
                assert plan.can_commit is False
                assert plan.destination_error.strip() != ""

        with monkeypatch.context() as mp:
            _patch_path_resolve_for_target(mp, "sym_inj_src", exc)
            for verb in ("COPY", "MOVE"):
                plan = plan_transfer(verb, [str(sym_src)], str(dst_dir))
                assert isinstance(plan, OperationPlan)
                assert plan.can_commit is False
                assert _plan_error_reasons(plan)
            zplan = plan_zip([str(sym_src)], str(dst_dir), "sym_pack")
            assert isinstance(zplan, ZipPlan)
            assert zplan.can_commit is False
            assert _plan_error_reasons(zplan)

    # resolve_keep_both_path candidate check raising PermissionError must not crash plan_transfer
    with monkeypatch.context() as mp:
        _patch_stat_for_target(
            mp,
            "report - copy",
            PermissionError(errno.EACCES, "candidate stat denied"),
            include_lstat=True,
        )
        for verb in ("COPY", "MOVE"):
            plan = plan_transfer(verb, [str(src_file)], str(dst_dir), policy="keep_both")
            assert isinstance(plan, OperationPlan)


def test_r_fo_001_plan_zip_rejects_hostile_symlink_and_restricted_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_dir = tmp_path / "zip_src"
    dst_dir = tmp_path / "zip_dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    good_file = src_dir / "notes.txt"
    good_file.write_text("zip me", encoding="utf-8")

    sym_dst = tmp_path / "zip_sym_dst"
    sym_dst.symlink_to(dst_dir)

    loop_a = tmp_path / "zip_loop_a"
    loop_b = tmp_path / "zip_loop_b"
    os.symlink(loop_b, loop_a)
    os.symlink(loop_a, loop_b)

    monkeypatch.chdir(src_dir)

    # Positive control
    ok_plan = plan_zip([str(good_file)], str(dst_dir), "release")
    assert isinstance(ok_plan, ZipPlan)
    assert ok_plan.can_commit is True

    # Empty, whitespace, NUL, and symlink-loop sources must never plan cwd or raise
    for bad_src in ("", "   ", "bad\x00src", str(loop_a)):
        plan = plan_zip([bad_src], str(dst_dir), "release")
        assert isinstance(plan, ZipPlan)
        assert plan.can_commit is False
        assert _plan_error_reasons(plan)

    # Empty, whitespace, NUL, symlink, and symlink-loop destinations return destination_error
    for bad_dst in ("", "   ", "bad\x00dst", str(sym_dst), str(loop_a)):
        plan = plan_zip([str(good_file)], bad_dst, "release")
        assert isinstance(plan, ZipPlan)
        assert plan.can_commit is False
        assert plan.destination_error.strip() != ""

    if _is_non_root():
        locked_parent = tmp_path / "zip_locked_parent"
        locked_dst = locked_parent / "inner_out"
        locked_src = locked_parent / "inner.txt"
        locked_dst.mkdir(parents=True)
        locked_src.write_text("locked", encoding="utf-8")
        os.chmod(locked_parent, 0o000)
        try:
            p_dst = plan_zip([str(good_file)], str(locked_dst), "release")
            assert p_dst.can_commit is False
            assert p_dst.destination_error.strip() != ""

            p_src = plan_zip([str(locked_src)], str(dst_dir), "release")
            assert p_src.can_commit is False
            assert _plan_error_reasons(p_src)
        finally:
            os.chmod(locked_parent, 0o755)


def test_r_fo_001_plan_zip_handles_injected_destination_os_and_permission_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_dir = tmp_path / "zip_inj_src"
    dst_dir = tmp_path / "zip_inj_dst"
    src_dir.mkdir()
    dst_dir.mkdir()
    good_file = src_dir / "data.csv"
    good_file.write_text("a,b\n1,2\n", encoding="utf-8")
    (dst_dir / "pack.zip").write_bytes(b"existing")

    # T-59: destination raising OSError / PermissionError / RuntimeError -> can_commit=False + destination_error
    for exc in (
        OSError(errno.EIO, "network destination offline"),
        PermissionError(errno.EACCES, "destination denied"),
        RuntimeError("destination symlink loop"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "zip_inj_dst", exc, include_lstat=True)
            plan = plan_zip([str(good_file)], str(dst_dir), "pack")
            assert isinstance(plan, ZipPlan)
            assert plan.can_commit is False
            assert plan.destination_error.strip() != ""

    # Keep-both candidate stat raising PermissionError must not crash plan_zip
    with monkeypatch.context() as mp:
        _patch_stat_for_target(
            mp,
            "pack - copy",
            PermissionError(errno.EACCES, "candidate denied"),
            include_lstat=True,
        )
        plan = plan_zip([str(good_file)], str(dst_dir), "pack.zip", policy="keep_both")
        assert isinstance(plan, ZipPlan)


def test_r_fo_001_plan_extract_rejects_hostile_locked_zip_slip_and_symlink_loop(
    tmp_path: Path,
) -> None:
    good_zip = tmp_path / "good.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("docs/readme.txt", "hello")

    clean_dest = tmp_path / "clean_extract"
    ok_plan = plan_extract(str(good_zip), str(clean_dest))
    assert isinstance(ok_plan, ExtractPlan)
    assert ok_plan.can_commit is True

    # Empty, whitespace, NUL archive paths -> can_commit=False with archive_error
    for bad_arch in ("", "   ", "bad\x00.zip"):
        p = plan_extract(bad_arch, str(clean_dest))
        assert isinstance(p, ExtractPlan)
        assert p.can_commit is False
        assert p.archive_error.strip() != ""

    # Empty, whitespace, NUL, and symlink destinations -> can_commit=False with destination_error
    real_dst = tmp_path / "real_dst"
    real_dst.mkdir()
    sym_dst = tmp_path / "sym_extract_dst"
    sym_dst.symlink_to(real_dst)
    for bad_dst in ("", "   ", "bad\x00dst", str(sym_dst)):
        p = plan_extract(str(good_zip), bad_dst)
        assert isinstance(p, ExtractPlan)
        assert p.can_commit is False
        assert p.destination_error.strip() != ""

    # T-60: real chmod 0o000 archive file -> can_commit=False with archive_error (no PermissionError)
    if _is_non_root():
        locked_zip = tmp_path / "locked.zip"
        with zipfile.ZipFile(locked_zip, "w") as zf:
            zf.writestr("a.txt", "data")
        os.chmod(locked_zip, 0o000)
        try:
            p_locked = plan_extract(str(locked_zip), str(tmp_path / "locked_out"))
            assert isinstance(p_locked, ExtractPlan)
            assert p_locked.can_commit is False
            assert p_locked.archive_error.strip() != ""
        finally:
            os.chmod(locked_zip, 0o644)

    # CWE-22 Zip Slip: relative traversal, absolute path, and non-dir "." members fail closed
    slip_zip = tmp_path / "slip.zip"
    with zipfile.ZipFile(slip_zip, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    p_slip = plan_extract(str(slip_zip), str(tmp_path / "slip_out"))
    assert p_slip.can_commit is False
    assert "../escape.txt" in p_slip.unsafe_entries

    dot_zip = tmp_path / "dot_member.zip"
    with zipfile.ZipFile(dot_zip, "w") as zf:
        zf.writestr(".", "not a file")
    p_dot = plan_extract(str(dot_zip), str(tmp_path / "dot_out"))
    assert p_dot.can_commit is False
    assert "." in p_dot.unsafe_entries

    # CWE-22 Symlink escape inside existing destination dir fails closed
    outside_dir = tmp_path / "outside_target"
    outside_dir.mkdir()
    sym_escape_dest = tmp_path / "sym_escape_dest"
    sym_escape_dest.mkdir()
    os.symlink(outside_dir, sym_escape_dest / "sub")
    sym_escape_zip = tmp_path / "sym_escape.zip"
    with zipfile.ZipFile(sym_escape_zip, "w") as zf:
        zf.writestr("sub/escape.txt", "pwned")
    p_sym_esc = plan_extract(str(sym_escape_zip), str(sym_escape_dest))
    assert p_sym_esc.can_commit is False
    assert "sub/escape.txt" in p_sym_esc.unsafe_entries

    # T-60: real symlink loop inside existing destination dir must NEVER raise AND must fail closed!
    loop_dest = tmp_path / "loop_extract_dest"
    loop_dest.mkdir()
    loop_a = loop_dest / "loop_a"
    loop_b = loop_dest / "loop_b"
    os.symlink(loop_b, loop_a)
    os.symlink(loop_a, loop_b)
    loop_zip = tmp_path / "loop_member.zip"
    with zipfile.ZipFile(loop_zip, "w") as zf:
        zf.writestr("loop_a/payload.txt", "inside loop")
    p_loop = plan_extract(str(loop_zip), str(loop_dest))
    assert isinstance(p_loop, ExtractPlan)
    assert p_loop.can_commit is False
    assert "loop_a/payload.txt" in p_loop.unsafe_entries


def test_r_fo_001_plan_extract_handles_injected_permission_and_resolve_errors_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good_zip = tmp_path / "inj_archive.zip"
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("nested_member/file.txt", "ok")
    dest_dir = tmp_path / "inj_extract_dst"
    dest_dir.mkdir()

    # T-60: archive_path raising PermissionError / OSError / RuntimeError -> uncommittable plan
    for exc in (
        PermissionError(errno.EACCES, "archive denied"),
        OSError(errno.EIO, "archive share offline"),
        RuntimeError("archive symlink loop"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_archive.zip", exc, include_lstat=True)
            plan = plan_extract(str(good_zip), str(dest_dir))
            assert isinstance(plan, ExtractPlan)
            assert plan.can_commit is False
            assert plan.archive_error.strip() != ""

    # Destination probing raising PermissionError / OSError -> uncommittable plan with destination_error
    for exc in (
        PermissionError(errno.EACCES, "dest denied"),
        OSError(errno.EIO, "dest offline"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_extract_dst", exc, include_lstat=True)
            plan = plan_extract(str(good_zip), str(dest_dir))
            assert isinstance(plan, ExtractPlan)
            assert plan.can_commit is False
            assert plan.destination_error.strip() != ""

    # Fail-closed CWE-22 invariant: Path.resolve error on member target MUST reject member (never abspath-bypass!)
    for exc in (
        PermissionError(errno.EACCES, "member resolve denied"),
        RuntimeError("member symlink loop"),
        OSError(errno.EIO, "member resolve IO error"),
    ):
        with monkeypatch.context() as mp:
            _patch_path_resolve_for_target(mp, "nested_member", exc)
            plan = plan_extract(str(good_zip), str(dest_dir))
            assert isinstance(plan, ExtractPlan)
            assert plan.can_commit is False
            assert "nested_member/file.txt" in plan.unsafe_entries


# ---------------------------------------------------------------------------
# R-FO-002: Safe single-item mutations and trash on restricted paths
# ---------------------------------------------------------------------------


def test_r_fo_002_safe_rename_rejects_hostile_restricted_and_handles_broken_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work_dir = tmp_path / "rename_cwd"
    work_dir.mkdir()
    monkeypatch.chdir(work_dir)

    # T-61: empty, whitespace, NUL, and missing source paths raise FileOpError without touching cwd
    for bad_src in ("", "   ", "bad\x00path", str(work_dir / "missing.txt")):
        with pytest.raises(FileOpError):
            safe_rename(bad_src, "renamed.txt")
    assert work_dir.is_dir()

    # Broken symlink: safe_stat(follow_symlinks=False) recognizes it cleanly
    broken = work_dir / "dangling_link"
    broken.symlink_to(work_dir / "nonexistent_target")
    existing_broken = work_dir / "taken_broken"
    existing_broken.symlink_to(work_dir / "another_missing_target")

    # Must refuse to overwrite an existing broken symlink
    with pytest.raises(FileOpError):
        safe_rename(str(broken), "taken_broken")
    assert broken.is_symlink()

    # Renaming the broken symlink itself succeeds cleanly
    renamed_link = safe_rename(str(broken), "renamed_dangling")
    assert renamed_link.is_symlink()
    assert renamed_link.name == "renamed_dangling"
    assert not broken.is_symlink()

    # Real restricted parent permissions (chmod 0o555 read-only and chmod 0o000 inaccessible)
    if _is_non_root():
        ro_dir = tmp_path / "ro_rename_dir"
        ro_dir.mkdir()
        ro_file = ro_dir / "locked_file.txt"
        ro_file.write_text("stay", encoding="utf-8")
        os.chmod(ro_dir, 0o555)
        try:
            with pytest.raises(FileOpError):
                safe_rename(str(ro_file), "moved.txt")
        finally:
            os.chmod(ro_dir, 0o755)

        noaccess_dir = tmp_path / "noaccess_rename_dir"
        noaccess_dir.mkdir()
        noaccess_file = noaccess_dir / "hidden.txt"
        noaccess_file.write_text("stay", encoding="utf-8")
        os.chmod(noaccess_dir, 0o000)
        try:
            with pytest.raises(FileOpError):
                safe_rename(str(noaccess_file), "moved.txt")
        finally:
            os.chmod(noaccess_dir, 0o755)


def test_r_fo_002_safe_rename_wraps_injected_permission_os_and_runtime_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "inj_rename_src.txt"
    target.write_text("data", encoding="utf-8")

    # Stat errors converted to FileOpError
    for exc in (
        PermissionError(errno.EACCES, "stat denied"),
        OSError(errno.EIO, "stat io error"),
        RuntimeError("stat runtime error"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_rename_src.txt", exc, include_lstat=True)
            with pytest.raises(FileOpError):
                safe_rename(str(target), "dest.txt")

    # Rename operation raising PermissionError / OSError converted to FileOpError
    real_rename = os.rename
    real_path_rename = Path.rename
    for exc in (
        PermissionError(errno.EACCES, "rename denied"),
        OSError(errno.EIO, "rename io error"),
    ):
        with monkeypatch.context() as mp:
            def _bad_os_rename(src: Any, dst: Any, _exc: Exception = exc) -> None:
                if "inj_rename_src.txt" in str(src):
                    raise _exc
                real_rename(src, dst)

            def _bad_path_rename(self: Path, dst: Any, _exc: Exception = exc) -> Path:
                if "inj_rename_src.txt" in str(self):
                    raise _exc
                return real_path_rename(self, dst)

            mp.setattr(os, "rename", _bad_os_rename)
            mp.setattr(Path, "rename", _bad_path_rename)
            with pytest.raises(FileOpError):
                safe_rename(str(target), "dest.txt")


def test_r_fo_002_safe_create_folder_rejects_hostile_and_restricted_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd_dir = tmp_path / "mkdir_cwd"
    cwd_dir.mkdir()
    monkeypatch.chdir(cwd_dir)

    # Empty, whitespace, NUL, and missing parent raise FileOpError without creating anything in cwd
    for bad_parent in ("", "   ", "bad\x00dir", str(tmp_path / "missing_parent")):
        with pytest.raises(FileOpError):
            safe_create_folder(bad_parent, "ghost_folder")
    assert not (cwd_dir / "ghost_folder").exists()

    # Real read-only (0o555) and inaccessible (0o000) parents raise FileOpError (kills negative control)
    if _is_non_root():
        ro_parent = tmp_path / "ro_mkdir_parent"
        ro_parent.mkdir()
        os.chmod(ro_parent, 0o555)
        try:
            with pytest.raises(FileOpError):
                safe_create_folder(str(ro_parent), "blocked_sub")
        finally:
            os.chmod(ro_parent, 0o755)

        noaccess_parent = tmp_path / "noaccess_mkdir_parent"
        noaccess_parent.mkdir()
        os.chmod(noaccess_parent, 0o000)
        try:
            with pytest.raises(FileOpError):
                safe_create_folder(str(noaccess_parent), "blocked_sub")
        finally:
            os.chmod(noaccess_parent, 0o755)

    # Positive control: valid writable parent creates the folder cleanly
    created = safe_create_folder(str(cwd_dir), "real_sub")
    assert created.is_dir()
    assert created.name == "real_sub"


def test_r_fo_002_safe_create_folder_wraps_injected_permission_and_os_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "inj_mkdir_parent"
    parent.mkdir()

    # T-62: parent stat raising PermissionError / OSError / RuntimeError -> FileOpError
    for exc in (
        PermissionError(errno.EACCES, "parent stat denied"),
        OSError(errno.EIO, "parent share offline"),
        RuntimeError("parent runtime failure"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_mkdir_parent", exc, include_lstat=True)
            with pytest.raises(FileOpError):
                safe_create_folder(str(parent), "sub_a")

    # T-62: mkdir itself raising PermissionError / OSError -> FileOpError
    real_mkdir = os.mkdir
    real_path_mkdir = Path.mkdir
    for exc in (
        PermissionError(errno.EACCES, "mkdir denied"),
        OSError(errno.EIO, "mkdir io error"),
    ):
        with monkeypatch.context() as mp:
            def _bad_os_mkdir(p: Any, *args: Any, _exc: Exception = exc, **kwargs: Any) -> None:
                if "inj_mkdir_parent" in str(p):
                    raise _exc
                real_mkdir(p, *args, **kwargs)

            def _bad_path_mkdir(self: Path, *args: Any, _exc: Exception = exc, **kwargs: Any) -> None:
                if "inj_mkdir_parent" in str(self):
                    raise _exc
                real_path_mkdir(self, *args, **kwargs)

            mp.setattr(os, "mkdir", _bad_os_mkdir)
            mp.setattr(Path, "mkdir", _bad_path_mkdir)
            with pytest.raises(FileOpError):
                safe_create_folder(str(parent), "sub_b")


def test_r_fo_002_safe_create_file_rejects_hostile_and_restricted_parents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd_dir = tmp_path / "mkfile_cwd"
    cwd_dir.mkdir()
    monkeypatch.chdir(cwd_dir)

    # T-63: empty, whitespace, NUL, and missing parent raise FileOpError without creating in cwd
    for bad_parent in ("", "   ", "bad\x00dir", str(tmp_path / "missing_file_parent")):
        with pytest.raises(FileOpError):
            safe_create_file(bad_parent, "ghost.txt")
    assert not (cwd_dir / "ghost.txt").exists()

    # Real read-only (0o555) and inaccessible (0o000) parents raise FileOpError
    if _is_non_root():
        ro_parent = tmp_path / "ro_mkfile_parent"
        ro_parent.mkdir()
        os.chmod(ro_parent, 0o555)
        try:
            with pytest.raises(FileOpError):
                safe_create_file(str(ro_parent), "blocked.txt")
        finally:
            os.chmod(ro_parent, 0o755)

        noaccess_parent = tmp_path / "noaccess_mkfile_parent"
        noaccess_parent.mkdir()
        os.chmod(noaccess_parent, 0o000)
        try:
            with pytest.raises(FileOpError):
                safe_create_file(str(noaccess_parent), "blocked.txt")
        finally:
            os.chmod(noaccess_parent, 0o755)

    # Positive control: valid writable parent creates the file cleanly
    created = safe_create_file(str(cwd_dir), "real.txt")
    assert created.is_file()
    assert created.name == "real.txt"


def test_r_fo_002_safe_create_file_wraps_injected_permission_and_os_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent = tmp_path / "inj_mkfile_parent"
    parent.mkdir()

    for exc in (
        PermissionError(errno.EACCES, "parent stat denied"),
        OSError(errno.EIO, "parent share offline"),
        RuntimeError("parent runtime failure"),
    ):
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_mkfile_parent", exc, include_lstat=True)
            with pytest.raises(FileOpError):
                safe_create_file(str(parent), "a.txt")

    # Creation call raising PermissionError / OSError -> FileOpError
    real_open = builtins.open
    real_os_open = os.open
    for exc in (
        PermissionError(errno.EACCES, "create denied"),
        OSError(errno.EIO, "create io error"),
    ):
        with monkeypatch.context() as mp:
            def _bad_open(file: Any, *args: Any, _exc: Exception = exc, **kwargs: Any) -> Any:
                if isinstance(file, (str, os.PathLike)) and "inj_mkfile_parent" in str(os.fspath(file)):
                    raise _exc
                return real_open(file, *args, **kwargs)

            def _bad_os_open(path: Any, *args: Any, _exc: Exception = exc, **kwargs: Any) -> int:
                if isinstance(path, (str, os.PathLike)) and "inj_mkfile_parent" in str(os.fspath(path)):
                    raise _exc
                return real_os_open(path, *args, **kwargs)

            mp.setattr(builtins, "open", _bad_open)
            mp.setattr(os, "open", _bad_os_open)
            with pytest.raises(FileOpError):
                safe_create_file(str(parent), "b.txt")


def test_r_fo_002_send_to_trash_guards_empty_nul_locked_and_handles_broken_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cwd_dir = tmp_path / "trash_cwd"
    cwd_dir.mkdir()
    monkeypatch.chdir(cwd_dir)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "isolated_xdg"))

    # Spy backend: must NEVER be invoked on "", "   ", ".", NUL, missing, or locked targets
    backend_calls: list[str] = []

    def _spy_win32(path: str) -> None:
        backend_calls.append(path)

    # Negative control: [""] MUST NOT call backend on "." / cwd!
    out_empty = send_to_trash([""], platform_name="win32", win32_trash_fn=_spy_win32)
    assert isinstance(out_empty, TrashOutcome)
    assert out_empty.trashed == ()
    assert len(out_empty.failed) == 1
    assert out_empty.failed[0][0] == ""
    assert out_empty.failed[0][1].strip() != ""
    assert backend_calls == []
    assert cwd_dir.is_dir()

    # T-64: ["", "bad\x00path"] records 2 failures cleanly without raising or calling backend
    out_pair = send_to_trash(
        ["", "bad\x00path"], platform_name="win32", win32_trash_fn=_spy_win32
    )
    assert out_pair.trashed == ()
    assert len(out_pair.failed) == 2
    assert all(reason.strip() != "" for _p, reason in out_pair.failed)
    assert backend_calls == []

    # Whitespace and missing path recorded cleanly via gio seam without calling run_cmd
    gio_cmds: list[list[str]] = []

    def _spy_gio(argv: list[str], **_kw: Any) -> SimpleNamespace:
        gio_cmds.append(list(argv))
        return SimpleNamespace(returncode=0, stderr="")

    out_ws_missing = send_to_trash(
        ["   ", str(cwd_dir / "missing.txt")],
        platform_name="linux",
        which=lambda name: "/usr/bin/gio" if name == "gio" else None,
        run_cmd=_spy_gio,
    )
    assert out_ws_missing.trashed == ()
    assert len(out_ws_missing.failed) == 2
    assert gio_cmds == []

    # Real chmod 0o000 parent child -> recorded in outcome.failed without raising
    if _is_non_root():
        locked_parent = tmp_path / "trash_locked_parent"
        locked_child = locked_parent / "secret.txt"
        locked_parent.mkdir()
        locked_child.write_text("keep", encoding="utf-8")
        os.chmod(locked_parent, 0o000)
        try:
            out_locked = send_to_trash(
                [str(locked_child)],
                platform_name="win32",
                win32_trash_fn=_spy_win32,
            )
            assert out_locked.trashed == ()
            assert len(out_locked.failed) == 1
            assert backend_calls == []
        finally:
            os.chmod(locked_parent, 0o755)

    # Broken symlink: safe_stat(follow_symlinks=False) recognizes it and dispatches cleanly
    broken = cwd_dir / "dangling_trash_link"
    broken.symlink_to(cwd_dir / "gone_target")
    out_broken = send_to_trash(
        [str(broken)],
        platform_name="linux",
        which=lambda name: "/usr/bin/gio" if name == "gio" else None,
        run_cmd=_spy_gio,
    )
    assert out_broken.failed == ()
    assert out_broken.trashed == (str(broken),)
    assert gio_cmds == [["/usr/bin/gio", "trash", "--", str(broken)]]


def test_r_fo_002_send_to_trash_records_injected_stat_errors_without_raising(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "inj_trash_target.txt"
    target.write_text("data", encoding="utf-8")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "isolated_xdg_inj"))

    for exc in (
        PermissionError(errno.EACCES, "stat denied"),
        OSError(errno.EIO, "share offline"),
        RuntimeError("stat runtime failure"),
    ):
        backend_calls: list[str] = []
        with monkeypatch.context() as mp:
            _patch_stat_for_target(mp, "inj_trash_target.txt", exc, include_lstat=True)
            outcome = send_to_trash(
                [str(target)],
                platform_name="win32",
                win32_trash_fn=lambda p: backend_calls.append(p),
            )
            assert isinstance(outcome, TrashOutcome)
            assert outcome.trashed == ()
            assert len(outcome.failed) == 1
            assert outcome.failed[0][0] == str(target)
            assert outcome.failed[0][1].strip() != ""
            assert backend_calls == []
