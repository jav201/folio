"""Independent core test suite for folio v2.2 inc-1 (Fast Progressive Folder Compare Engine).

Covers R-CMPF-001 through R-CMPF-016 against the frozen interfaces in
.dev-flow-v2.2/inc-1/interfaces.md and graph in .dev-flow-v2.2/inc-1/graph.md.

Imports of folio.compare_folder are kept inside test bodies so pytest collects
cleanly before src/folio/compare_folder.py exists on base.
"""
from __future__ import annotations

import builtins
import concurrent.futures
import dataclasses
import errno
import importlib
import io
import math
import os
import pathlib
import stat
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


_PROC_MOUNTS_PATHS = frozenset({"/proc/mounts", "/proc/self/mounts"})
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
_EXPECTED_COUNT_KEYS = frozenset(
    {
        "all",
        "diff",
        "diff_size",
        "diff_content",
        "type_mismatch",
        "left_only",
        "right_only",
        "same",
        "link",
        "error",
    }
)


# ---------------------------------------------------------------------------
# Shared test helpers (no product implementation assumptions)
# ---------------------------------------------------------------------------


def _write_bytes(path: Path, data: bytes, *, mtime: float | None = None) -> Path:
    """Create parent dirs, write exact bytes, and optionally pin mtime."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def _strip_win_long_prefix(path: str) -> str:
    """Normalize optional Windows extended-length prefix for portable mock matching."""
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _row_sort_key(row: Any) -> tuple[str, str, str, str, str]:
    """Frozen deterministic row sort key from interfaces.md (F-7)."""
    return (
        row.rel_path.casefold(),
        row.rel_path,
        row.status,
        row.left_path or "",
        row.right_path or "",
    )


def _assert_no_terminal_controls(text: str | None) -> None:
    """Verify error text is non-empty, <=200 chars, whitespace-collapsed, and ESC/control-free."""
    assert isinstance(text, str)
    assert 0 < len(text) <= 200
    assert "\x1b" not in text
    assert text == text.strip()
    assert "  " not in text
    for ch in text:
        code = ord(ch)
        assert not (0x00 <= code <= 0x1F), f"C0 control char U+{code:04X} leaked in {text!r}"
        assert not (0x7F <= code <= 0x9F), f"C1/DEL control char U+{code:04X} leaked in {text!r}"


def _assert_counts_reconcile(result: Any) -> None:
    """Verify exact 10-key counts dict reconciles with result.rows."""
    assert set(result.counts.keys()) == _EXPECTED_COUNT_KEYS
    assert result.counts["all"] == len(result.rows)
    assert result.counts["diff"] == (
        result.counts["diff_size"]
        + result.counts["diff_content"]
        + result.counts["type_mismatch"]
    )
    for status in (
        "diff_size",
        "diff_content",
        "type_mismatch",
        "left_only",
        "right_only",
        "same",
        "link",
        "error",
    ):
        expected = sum(1 for r in result.rows if r.status == status)
        assert result.counts[status] == expected, f"count mismatch for {status}"


def _install_file_open_spy(monkeypatch: pytest.MonkeyPatch, tracked_root: Path) -> list[str]:
    """Install pass-through open spy recording any file open targeting tracked_root."""
    opened: list[str] = []
    root_norm = os.path.normpath(str(tracked_root))
    root_real = os.path.realpath(root_norm)

    def _maybe_record(target: Any) -> None:
        if not isinstance(target, (str, os.PathLike)):
            return
        raw = _strip_win_long_prefix(os.fspath(target))
        if raw in _PROC_MOUNTS_PATHS:
            return
        norm = os.path.normpath(raw)
        if norm.startswith(root_norm) or norm.startswith(root_real):
            opened.append(norm)

    orig_open = builtins.open
    orig_io_open = io.open
    orig_os_open = os.open
    orig_path_open = pathlib.Path.open

    def spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        _maybe_record(file)
        return orig_open(file, *args, **kwargs)

    def spy_io_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        _maybe_record(file)
        return orig_io_open(file, *args, **kwargs)

    def spy_os_open(path: Any, *args: Any, **kwargs: Any) -> Any:
        _maybe_record(path)
        return orig_os_open(path, *args, **kwargs)

    def spy_path_open(self: pathlib.Path, *args: Any, **kwargs: Any) -> Any:
        _maybe_record(self)
        return orig_path_open(self, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy_open)
    monkeypatch.setattr(io, "open", spy_io_open)
    monkeypatch.setattr(os, "open", spy_os_open)
    monkeypatch.setattr(pathlib.Path, "open", spy_path_open)
    return opened


class _FakeDirEntry:
    """Minimal os.DirEntry stand-in enforcing follow_symlinks=False when configured."""

    def __init__(
        self,
        name: str,
        path: str,
        *,
        is_dir: bool = False,
        is_file: bool = False,
        is_symlink: bool = False,
        stat_result: Any = None,
        error: Exception | None = None,
        forbid_follow: bool = True,
    ) -> None:
        self.name = name
        self.path = path
        self._is_dir = is_dir
        self._is_file = is_file
        self._is_symlink = is_symlink
        self._stat_result = stat_result
        self._error = error
        self._forbid_follow = forbid_follow

    def __fspath__(self) -> str:
        return self.path

    def is_symlink(self) -> bool:
        if self._error is not None:
            raise self._error
        return self._is_symlink

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        if self._forbid_follow:
            assert follow_symlinks is False, "is_dir must pass follow_symlinks=False"
        if self._error is not None:
            raise self._error
        return self._is_dir

    def is_file(self, follow_symlinks: bool = True) -> bool:
        if self._forbid_follow:
            assert follow_symlinks is False, "is_file must pass follow_symlinks=False"
        if self._error is not None:
            raise self._error
        return self._is_file

    def stat(self, follow_symlinks: bool = True) -> Any:
        if self._forbid_follow:
            assert follow_symlinks is False, "stat must pass follow_symlinks=False"
        if self._error is not None:
            raise self._error
        if self._stat_result is not None:
            return self._stat_result
        if self._is_symlink:
            mode = stat.S_IFLNK | 0o777
        elif self._is_dir:
            mode = stat.S_IFDIR | 0o755
        elif self._is_file:
            mode = stat.S_IFREG | 0o644
        else:
            mode = 0
        return SimpleNamespace(
            st_mode=mode,
            st_size=0,
            st_mtime=1000.0,
            st_dev=1,
            st_ino=1,
            st_file_attributes=0,
        )


class _FakeJunctionEntry(_FakeDirEntry):
    """DirEntry stand-in exposing Python 3.12+ is_junction()."""

    def __init__(self, *args: Any, is_junction: bool = True, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._is_junction = is_junction

    def is_junction(self) -> bool:
        if self._error is not None:
            raise self._error
        return self._is_junction


class _FakeScandirCM:
    """Context-manager iterator stand-in for os.scandir."""

    def __init__(self, entries: list[Any]) -> None:
        self._entries = list(entries)
        self.closed = False

    def __enter__(self) -> "_FakeScandirCM":
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.closed = True

    def __iter__(self) -> Any:
        return iter(self._entries)

    def close(self) -> None:
        self.closed = True


# ---------------------------------------------------------------------------
# R-CMPF-001: Recursive directory discovery and deterministic alignment
# ---------------------------------------------------------------------------


def test_r_cmpf_001_recursive_alignment_one_sided_files_and_empty_dirs(
    tmp_path: Path,
) -> None:
    """R-CMPF-001 (T-301): Alignment, one-sided files, one-sided empty dirs, shared dirs, and contracts."""
    from folio import compare_folder as cf

    # T-301 default options & frozen dataclass contracts.
    defaults = cf.FolderCompareOptions()
    assert defaults.mode == "fast"
    assert defaults.edge_bytes == 4096
    assert defaults.chunk_bytes == 65536
    assert defaults.follow_symlinks is False
    assert defaults.max_workers == 4
    with pytest.raises(dataclasses.FrozenInstanceError):
        defaults.mode = "content"  # type: ignore[misc]

    left = tmp_path / "left"
    right = tmp_path / "right"
    t0 = 1_700_000_000.0

    # Shared directories (non-empty and empty) must NOT emit rows for themselves.
    (left / "shared_empty").mkdir(parents=True)
    (right / "shared_empty").mkdir(parents=True)
    _write_bytes(left / "src" / "main.py", b"print(1)\n", mtime=t0)
    _write_bytes(right / "src" / "main.py", b"print(1)\n", mtime=t0)

    # One-sided files (root + nested under one-sided dir).
    _write_bytes(left / "only_left.txt", b"left-data", mtime=t0)
    _write_bytes(right / "only_right.txt", b"right-data", mtime=t0)
    _write_bytes(left / "l_tree" / "deep" / "leaf.txt", b"leaf", mtime=t0)

    # One-sided empty dirs must be emitted with is_dir=True, phase="meta-0B".
    (left / "empty_left_dir").mkdir(parents=True)
    (right / "empty_right_dir").mkdir(parents=True)

    res = cf.compare_folders(left, right)
    assert res.error is None
    assert res.truncated is False
    assert res.cancelled is False

    # Frozen contracts for result and row.
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.mode = "content"  # type: ignore[misc]
    assert res.rows
    with pytest.raises(dataclasses.FrozenInstanceError):
        res.rows[0].status = "error"  # type: ignore[misc]

    by_rel = {r.rel_path: r for r in res.rows}
    expected_rels = {
        "empty_left_dir",
        "empty_right_dir",
        "l_tree/deep/leaf.txt",
        "only_left.txt",
        "only_right.txt",
        "src/main.py",
    }
    assert set(by_rel.keys()) == expected_rels
    assert "shared_empty" not in by_rel
    assert "src" not in by_rel
    assert "l_tree" not in by_rel
    assert "l_tree/deep" not in by_rel

    # Verify per-side metadata and kinds.
    ol = by_rel["only_left.txt"]
    assert ol.status == "left_only"
    assert ol.phase == "meta-0B"
    assert ol.is_dir is False
    assert ol.left_kind == "file"
    assert ol.right_kind is None
    assert ol.left_path is not None and ol.right_path is None
    assert ol.left_size == len(b"left-data") and ol.right_size is None

    orow = by_rel["only_right.txt"]
    assert orow.status == "right_only"
    assert orow.phase == "meta-0B"
    assert orow.is_dir is False
    assert orow.left_kind is None
    assert orow.right_kind == "file"
    assert orow.left_path is None and orow.right_path is not None
    assert orow.left_size is None and orow.right_size == len(b"right-data")

    el = by_rel["empty_left_dir"]
    assert el.status == "left_only"
    assert el.phase == "meta-0B"
    assert el.is_dir is True
    assert el.left_kind == "dir"
    assert el.right_kind is None
    assert el.left_path is not None and el.right_path is None

    er = by_rel["empty_right_dir"]
    assert er.status == "right_only"
    assert er.phase == "meta-0B"
    assert er.is_dir is True
    assert er.left_kind is None
    assert er.right_kind == "dir"
    assert er.left_path is None and er.right_path is not None

    leaf = by_rel["l_tree/deep/leaf.txt"]
    assert leaf.status == "left_only"
    assert leaf.phase == "meta-0B"
    assert leaf.left_kind == "file"
    assert leaf.right_kind is None

    main = by_rel["src/main.py"]
    assert main.status == "same"
    assert main.left_kind == "file"
    assert main.right_kind == "file"
    _assert_counts_reconcile(res)


def test_r_cmpf_001_type_mismatch_prunes_descendants_not_sibling_prefixes(
    tmp_path: Path,
) -> None:
    """R-CMPF-001 (F-6): File-vs-dir and dir-vs-file type_mismatch prunes strict key+'/' descendants only."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"

    # Left file vs right directory with nested children + sibling prefix dirs.
    _write_bytes(left / "node", b"i am a file")
    _write_bytes(right / "node" / "child.txt", b"should be pruned")
    _write_bytes(right / "node" / "sub" / "deep.txt", b"also pruned")
    _write_bytes(right / "node2" / "keep.txt", b"sibling prefix must stay")
    _write_bytes(right / "node_extra" / "keep.txt", b"underscore sibling must stay")

    # Left directory with children vs right file + sibling prefix dir.
    _write_bytes(left / "pkg" / "hidden.py", b"pruned on left")
    _write_bytes(left / "pkg2" / "kept.py", b"kept on left")
    _write_bytes(right / "pkg", b"file on right")

    res = cf.compare_folders(left, right)
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}

    assert "node" in by_rel
    assert by_rel["node"].status == "type_mismatch"
    assert by_rel["node"].phase == "meta-0B"
    assert by_rel["node"].left_kind == "file"
    assert by_rel["node"].right_kind == "dir"

    assert "pkg" in by_rel
    assert by_rel["pkg"].status == "type_mismatch"
    assert by_rel["pkg"].phase == "meta-0B"
    assert by_rel["pkg"].left_kind == "dir"
    assert by_rel["pkg"].right_kind == "file"

    # Strict descendants under mismatched directories MUST be pruned.
    for pruned in ("node/child.txt", "node/sub/deep.txt", "pkg/hidden.py"):
        assert pruned not in by_rel, f"descendant under type_mismatch was leaked: {pruned}"

    # Sibling prefixes MUST NOT be pruned.
    assert by_rel["node2/keep.txt"].status == "right_only"
    assert by_rel["node_extra/keep.txt"].status == "right_only"
    assert by_rel["pkg2/kept.py"].status == "left_only"
    _assert_counts_reconcile(res)


def test_r_cmpf_001_deterministic_sorting_and_tie_breakers(tmp_path: Path) -> None:
    """R-CMPF-001 (F-7): Rows sorted deterministically by casefold rel_path, rel_path, status, paths."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"

    # Create files in deliberately unsorted mixed-case nested order.
    # Place "Alpha.txt" in left and "alpha.txt" in right so case-sensitive tie-breaking
    # works identically on case-insensitive filesystems (Windows NTFS / macOS APFS) (F-12).
    for rel in ("z_last.txt", "B/mid.txt", "a/b.txt", "a/a.txt", "Alpha.txt"):
        _write_bytes(left / rel, b"x")
    _write_bytes(right / "a" / "a.txt", b"x")
    _write_bytes(right / "alpha.txt", b"x")

    opts = cf.FolderCompareOptions(case_sensitive=True)
    res = cf.compare_folders(left, right, opts)
    assert res.error is None

    actual_order = [r.rel_path for r in res.rows]
    expected_rows = sorted(res.rows, key=_row_sort_key)
    assert list(res.rows) == expected_rows
    # Exact tie-break: "Alpha.txt" precedes "alpha.txt" under (casefold, rel_path, ...).
    assert actual_order.index("Alpha.txt") < actual_order.index("alpha.txt")
    # Forward-slash nested paths come before later root letters.
    assert actual_order.index("a/a.txt") < actual_order.index("a/b.txt") < actual_order.index("B/mid.txt")
    assert actual_order[-1] == "z_last.txt"


def test_r_cmpf_001_discovery_never_opens_file_contents(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-001: Directory discovery walks trees without opening any file contents."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "a.bin", b"secret-left-content" * 100)
    _write_bytes(left / "sub" / "only_l.bin", b"only-left" * 100)
    _write_bytes(right / "a.bin", b"secret-rigt-content" * 100)
    _write_bytes(right / "sub" / "only_r.bin", b"only-right" * 100)

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="size_only"))
    assert res.error is None
    assert res.bytes_read == 0
    assert opened == [], f"expected zero file opens during discovery/size_only, got {opened}"


def test_r_cmpf_001_sort_order_independent_of_scandir_yield_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-001: Reversed os.scandir yield order produces identical deterministic row ordering."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    def make_entries(root: Path, names: list[str]) -> list[_FakeDirEntry]:
        return [
            _FakeDirEntry(
                name,
                str(root / name),
                is_file=True,
                stat_result=SimpleNamespace(
                    st_mode=stat.S_IFREG | 0o644,
                    st_size=10,
                    st_mtime=1000.0,
                    st_dev=1,
                    st_ino=idx + 1,
                    st_file_attributes=0,
                ),
            )
            for idx, name in enumerate(names)
        ]

    left_norm = os.path.normpath(str(left))
    right_norm = os.path.normpath(str(right))
    orig_scandir = os.scandir

    def fake_scandir(path: Any = ".") -> Any:
        norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
        if norm == left_norm:
            return _FakeScandirCM(make_entries(left, ["z.txt", "m.txt", "a.txt"]))
        if norm == right_norm:
            return _FakeScandirCM(make_entries(right, ["y.txt", "b.txt"]))
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="size_only"))
    assert res.error is None
    assert [r.rel_path for r in res.rows] == ["a.txt", "b.txt", "m.txt", "y.txt", "z.txt"]


# ---------------------------------------------------------------------------
# R-CMPF-002: Hostile, missing, and non-directory root rejection
# ---------------------------------------------------------------------------


def test_r_cmpf_002_empty_whitespace_and_nul_roots_rejected(tmp_path: Path) -> None:
    """R-CMPF-002 (T-304, T-306): Empty, whitespace-only, and NUL roots return structured error with 0 B read."""
    from folio import compare_folder as cf

    valid_dir = tmp_path / "valid"
    valid_dir.mkdir()
    _write_bytes(valid_dir / "a.txt", b"hello")

    bad_roots = ("", "   ", "\t\n ", "/tmp\x00evil", str(valid_dir) + "\x00x")
    for bad in bad_roots:
        for l_arg, r_arg in ((bad, valid_dir), (valid_dir, bad)):
            res = cf.compare_folders(l_arg, r_arg)
            assert isinstance(res, cf.FolderCompareResult)
            assert res.error is not None and len(res.error.strip()) > 0
            assert res.rows == ()
            assert res.bytes_read == 0
            assert res.counts["all"] == 0


def test_r_cmpf_002_bad_tilde_and_expanduser_error_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-002 (T-306, F-4): Unexpandable tilde and expanduser() RuntimeError return structured error."""
    from folio import compare_folder as cf

    valid_dir = tmp_path / "valid"
    valid_dir.mkdir()

    # 1. Real unexpandable tilde user path.
    res_tilde = cf.compare_folders("~no_such_user_zz999", valid_dir)
    assert res_tilde.error is not None and len(res_tilde.error.strip()) > 0
    assert res_tilde.rows == ()
    assert res_tilde.bytes_read == 0

    # 2. Explicit Path.expanduser RuntimeError on right side.
    orig_expanduser = pathlib.Path.expanduser

    def boom_expanduser(self: pathlib.Path) -> pathlib.Path:
        if "boom_home" in str(self):
            raise RuntimeError("Could not determine home directory")
        return orig_expanduser(self)

    monkeypatch.setattr(pathlib.Path, "expanduser", boom_expanduser)
    res_boom = cf.compare_folders(valid_dir, "~boom_home/folder")
    assert res_boom.error is not None and len(res_boom.error.strip()) > 0
    assert res_boom.rows == ()
    assert res_boom.bytes_read == 0


def test_r_cmpf_002_missing_and_file_as_root_rejected(tmp_path: Path) -> None:
    """R-CMPF-002 (T-306): Missing path and regular file as either root return structured error."""
    from folio import compare_folder as cf

    valid_dir = tmp_path / "valid"
    valid_dir.mkdir()
    missing_dir = tmp_path / "does_not_exist"
    regular_file = _write_bytes(tmp_path / "not_a_dir.txt", b"file-content")

    for bad in (missing_dir, regular_file):
        for l_arg, r_arg in ((bad, valid_dir), (valid_dir, bad)):
            res = cf.compare_folders(l_arg, r_arg)
            assert res.error is not None and len(res.error.strip()) > 0
            assert res.rows == ()
            assert res.bytes_read == 0
            assert res.counts["all"] == 0


def test_r_cmpf_002_root_stat_permission_and_os_error_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-002 (F-4): PermissionError and OSError during root os.stat return sanitized error result."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    left_norm = os.path.normpath(str(left))
    right_norm = os.path.normpath(str(right))
    orig_stat = os.stat

    def failing_stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(path, (str, os.PathLike)):
            norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
            if norm == left_norm:
                raise PermissionError("root denied \x1b[31mred\x1b[0m\x1b]0;t\x07\r\n")
            if norm == right_norm:
                raise OSError(errno.EIO, "disk offline")
        return orig_stat(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", failing_stat)

    res_perm = cf.compare_folders(left, tmp_path)
    assert res_perm.error is not None
    _assert_no_terminal_controls(res_perm.error)
    assert res_perm.rows == ()
    assert res_perm.bytes_read == 0

    res_io = cf.compare_folders(tmp_path, right)
    assert res_io.error is not None
    _assert_no_terminal_controls(res_io.error)
    assert res_io.rows == ()
    assert res_io.bytes_read == 0


# ---------------------------------------------------------------------------
# R-CMPF-003: Tier 0 zero-byte metadata triage
# ---------------------------------------------------------------------------


def test_r_cmpf_003_size_mismatch_classified_zero_bytes_zero_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-003 (T-308): Differing sizes classify as diff_size at size-0B with 0 bytes and 0 opens."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    t0 = 1_700_000_000.0
    # Include NUL bytes to also verify is_binary_hint stays False on Tier 0 rows (F-10).
    _write_bytes(left / "data.bin", b"\x00" * 100, mtime=t0)
    _write_bytes(right / "data.bin", b"\x00" * 200, mtime=t0)

    for mode in ("fast", "content", "size_only"):
        with monkeypatch.context() as mp:
            opened = _install_file_open_spy(mp, tmp_path)
            res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode=mode))
        assert res.error is None
        assert res.bytes_read == 0
        assert res.zero_byte_skipped == 1
        assert opened == [], f"size mismatch in {mode} opened files: {opened}"
        assert len(res.rows) == 1
        row = res.rows[0]
        assert row.status == "diff_size"
        assert row.phase == "size-0B"
        assert row.left_size == 100
        assert row.right_size == 200
        assert row.is_binary_hint is False


def test_r_cmpf_003_size_only_equal_size_skips_with_zero_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-003: size_only mode classifies equal-size files as same at meta-0B with 0 opens."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "payload.bin", b"A" * 500, mtime=1_700_000_000.0)
    _write_bytes(right / "payload.bin", b"Z" * 500, mtime=1_700_000_500.0)

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="size_only"))
    assert res.error is None
    assert res.bytes_read == 0
    assert res.zero_byte_skipped == 1
    assert opened == []
    assert len(res.rows) == 1
    assert res.rows[0].status == "same"
    assert res.rows[0].phase == "meta-0B"


def test_r_cmpf_003_fast_mode_mtime_within_tolerance_skips_with_zero_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-003 (T-309): fast mode skips equal-size files with mtime delta within tolerance at 0 opens."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    base_t = 1_700_000_000.0
    # Different contents prove Tier 0 skipped without opening files.
    _write_bytes(left / "app.bin", b"\x00" + b"L" * 999, mtime=base_t)
    _write_bytes(right / "app.bin", b"\x00" + b"R" * 999, mtime=base_t + 1.0)

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="fast", mtime_tolerance_s=2.0)
    )
    assert res.error is None
    assert res.bytes_read == 0
    assert res.zero_byte_skipped == 1
    assert opened == []
    assert len(res.rows) == 1
    assert res.rows[0].status == "same"
    assert res.rows[0].phase == "meta-0B"
    assert res.rows[0].is_binary_hint is False


def test_r_cmpf_003_fast_mode_mtime_outside_tolerance_and_content_mode_verify_bytes(
    tmp_path: Path,
) -> None:
    """R-CMPF-003: fast mode beyond mtime tolerance and content mode with equal mtime both read bytes."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    base_t = 1_700_000_000.0
    _write_bytes(left / "changed.txt", b"left-version-123", mtime=base_t)
    _write_bytes(right / "changed.txt", b"rigt-version-123", mtime=base_t + 10.0)

    res_fast = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="fast", mtime_tolerance_s=2.0)
    )
    assert res_fast.error is None
    assert res_fast.bytes_read > 0
    assert res_fast.zero_byte_skipped == 0
    assert res_fast.rows[0].status == "diff_content"

    # Now pin identical mtime: content mode must STILL verify bytes and catch the diff.
    os.utime(right / "changed.txt", (base_t, base_t))
    res_content = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res_content.error is None
    assert res_content.bytes_read > 0
    assert res_content.zero_byte_skipped == 0
    assert res_content.rows[0].status == "diff_content"


# ---------------------------------------------------------------------------
# R-CMPF-004: Tier 1 bounded 4 KB head-and-tail edge probe
# ---------------------------------------------------------------------------


def test_r_cmpf_004_head_diff_stops_at_edge_4k_within_head_byte_ceiling(
    tmp_path: Path,
) -> None:
    """R-CMPF-004: Head-window difference in 120 KB pair stops at edge-4K reading <= 2 * 4096 bytes."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    edge = cf.DEFAULT_EDGE_BYTES
    size = 120_000
    assert size > 2 * edge

    base = bytearray(b"A" * size)
    other = bytearray(base)
    other[100] = ord("X")  # Difference strictly inside first 4 KB.

    _write_bytes(left / "big.dat", bytes(base))
    _write_bytes(right / "big.dat", bytes(other))

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.status == "diff_content"
    assert row.phase == "edge-4K"
    assert 0 < res.bytes_read <= 2 * edge


def test_r_cmpf_004_tail_diff_stops_at_edge_4k_within_head_plus_tail_ceiling(
    tmp_path: Path,
) -> None:
    """R-CMPF-004 (T-308): Tail-window difference in 120 KB pair stops at edge-4K reading <= 4 * 4096 bytes."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    edge = cf.DEFAULT_EDGE_BYTES
    size = 120_000
    assert size > 2 * edge

    base = bytearray(b"B" * size)
    other = bytearray(base)
    other[-50] = ord("Y")  # Difference strictly inside last 4 KB.

    _write_bytes(left / "tail.dat", bytes(base))
    _write_bytes(right / "tail.dat", bytes(other))

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.status == "diff_content"
    assert row.phase == "edge-4K"
    assert (2 * edge) < res.bytes_read <= (4 * edge)


def test_r_cmpf_004_custom_edge_bytes_ceiling_honored(tmp_path: Path) -> None:
    """R-CMPF-004: Custom edge_bytes=1024 bounds tail-mismatch reads to <= 4 * 1024 bytes."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    edge = 1024
    size = 60_000

    base = bytearray(b"C" * size)
    other = bytearray(base)
    other[-10] = ord("Z")

    _write_bytes(left / "custom_edge.dat", bytes(base))
    _write_bytes(right / "custom_edge.dat", bytes(other))

    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="content", edge_bytes=edge)
    )
    assert res.error is None
    row = res.rows[0]
    assert row.status == "diff_content"
    assert row.phase == "edge-4K"
    assert res.bytes_read <= 4 * edge


# ---------------------------------------------------------------------------
# R-CMPF-005: Tier 2 bounded 64 KB short-circuit streaming & live-size TOCTOU
# ---------------------------------------------------------------------------


def test_r_cmpf_005_interior_diff_short_circuits_at_chunk_64k_under_byte_ceiling(
    tmp_path: Path,
) -> None:
    """R-CMPF-005: Interior diff in 512 KB pair short-circuits at chunk-64K without reading remainder."""
    from folio import compare_folder as cf

    edge = cf.DEFAULT_EDGE_BYTES
    chunk = cf.DEFAULT_CHUNK_BYTES
    size = 512_000

    # Case 1: Difference in chunk 0 of interior ([edge, edge + chunk)).
    l1, r1 = tmp_path / "l1", tmp_path / "r1"
    a1 = bytearray(b"M" * size)
    b1 = bytearray(a1)
    b1[edge + 904] = ord("!")  # offset 5,000 -> inside chunk 0
    _write_bytes(l1 / "mid0.bin", bytes(a1))
    _write_bytes(r1 / "mid0.bin", bytes(b1))

    res1 = cf.compare_folders(l1, r1, cf.FolderCompareOptions(mode="content"))
    assert res1.error is None
    assert res1.rows[0].status == "diff_content"
    assert res1.rows[0].phase == "chunk-64K"
    expected_max_chunk0 = 2 * (2 * edge + chunk)
    assert res1.bytes_read <= expected_max_chunk0
    assert res1.bytes_read < 250_000

    # Case 2: Difference in chunk 1 of interior (offset 70,000, well past chunk 0 end 69,632).
    l2, r2 = tmp_path / "l2", tmp_path / "r2"
    a2 = bytearray(b"N" * size)
    b2 = bytearray(a2)
    b2[70_000] = ord("?")  # inside chunk 1 of interior
    _write_bytes(l2 / "mid1.bin", bytes(a2))
    _write_bytes(r2 / "mid1.bin", bytes(b2))

    res2 = cf.compare_folders(l2, r2, cf.FolderCompareOptions(mode="content"))
    assert res2.error is None
    assert res2.rows[0].status == "diff_content"
    assert res2.rows[0].phase == "chunk-64K"
    expected_max_chunk1 = 2 * (2 * edge + 2 * chunk)
    assert res2.bytes_read > expected_max_chunk0
    assert res2.bytes_read <= expected_max_chunk1
    assert res2.bytes_read < size  # Strictly less than even ONE full file (1,024,000 both).


def test_r_cmpf_005_matching_large_files_stream_interior_without_rereading_edges(
    tmp_path: Path,
) -> None:
    """R-CMPF-005: Identical 180 KB pair streams interior once and reads exactly 2 * size bytes."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    payload = bytes((i % 251) + 1 for i in range(180_000))  # No NUL bytes.
    _write_bytes(left / "identical.dat", payload)
    _write_bytes(right / "identical.dat", payload)

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.status == "same"
    assert row.phase == "chunk-64K"
    assert res.bytes_read == 2 * len(payload)


def test_r_cmpf_005_small_files_within_2x_edge_bytes_compare_via_chunk_64k(
    tmp_path: Path,
) -> None:
    """R-CMPF-005: Files <= 2*edge_bytes and edge_bytes=0 bypass Tier 1 and stream at chunk-64K."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    edge = cf.DEFAULT_EDGE_BYTES

    _write_bytes(left / "small_same.txt", b"hello world" * 10)
    _write_bytes(right / "small_same.txt", b"hello world" * 10)

    _write_bytes(left / "small_diff.txt", b"a" * 99 + b"1")
    _write_bytes(right / "small_diff.txt", b"a" * 99 + b"2")

    exact_boundary = b"B" * (2 * edge)
    _write_bytes(left / "exact_8k.txt", exact_boundary)
    _write_bytes(right / "exact_8k.txt", exact_boundary[:-1] + b"X")

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["small_same.txt"].status == "same"
    assert by_rel["small_same.txt"].phase == "chunk-64K"
    assert by_rel["small_diff.txt"].status == "diff_content"
    assert by_rel["small_diff.txt"].phase == "chunk-64K"
    assert by_rel["exact_8k.txt"].status == "diff_content"
    assert by_rel["exact_8k.txt"].phase == "chunk-64K"

    # edge_bytes=0 on a 200 KB file differing at byte 0 stops after 1st 64 KB chunk.
    l0, r0 = tmp_path / "l0", tmp_path / "r0"
    big = bytearray(b"Q" * 200_000)
    big_diff = bytearray(big)
    big_diff[0] = ord("W")
    _write_bytes(l0 / "no_edge.dat", bytes(big))
    _write_bytes(r0 / "no_edge.dat", bytes(big_diff))

    res0 = cf.compare_folders(
        l0, r0, cf.FolderCompareOptions(mode="content", edge_bytes=0)
    )
    assert res0.error is None
    assert res0.rows[0].status == "diff_content"
    assert res0.rows[0].phase == "chunk-64K"
    assert res0.bytes_read <= 2 * cf.DEFAULT_CHUNK_BYTES


def test_r_cmpf_005_concurrent_pre_read_and_post_read_size_drift_classified_diff_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-005 (T-308, F-2): Pre-read and post-read concurrent file growth classify as diff_size, not same."""
    from folio import compare_folder as cf

    # Sub-case A: file grows after discovery and before open/pre-read fstat.
    la, ra = tmp_path / "la", tmp_path / "ra"
    _write_bytes(la / "drift_pre.bin", b"A" * 10_000)
    right_pre = _write_bytes(ra / "drift_pre.bin", b"A" * 10_000)
    right_pre_norm = os.path.normpath(str(right_pre))

    orig_os_open = os.open
    grew_pre = {"done": False}

    def grow_before_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if isinstance(path, (str, os.PathLike)):
            norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
            if norm == right_pre_norm and not grew_pre["done"]:
                grew_pre["done"] = True
                with open(right_pre, "ab") as fp:
                    fp.write(b"GROW")
        return orig_os_open(path, flags, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(os, "open", grow_before_open)
        res_pre = cf.compare_folders(
            la, ra, cf.FolderCompareOptions(mode="content", max_workers=1)
        )
    assert res_pre.error is None
    assert grew_pre["done"] is True
    assert res_pre.rows[0].status == "diff_size"
    assert res_pre.rows[0].phase == "size-0B"

    # Sub-case B: file grows AFTER pre-read fstat and BEFORE post-read fstat stability check.
    lb, rb = tmp_path / "lb", tmp_path / "rb"
    _write_bytes(lb / "drift_post.bin", b"B" * 20_000)
    right_post = _write_bytes(rb / "drift_post.bin", b"B" * 20_000)
    right_post_ino = os.stat(right_post).st_ino

    orig_fstat = os.fstat
    fstat_hits = {"count": 0, "grew": False}

    def grow_on_post_fstat(fd: int) -> os.stat_result:
        st = orig_fstat(fd)
        if st.st_ino == right_post_ino:
            fstat_hits["count"] += 1
            if fstat_hits["count"] >= 2 and not fstat_hits["grew"]:
                fstat_hits["grew"] = True
                with open(right_post, "ab") as fp:
                    fp.write(b"APPEND")
                return orig_fstat(fd)
        return st

    with monkeypatch.context() as mp:
        mp.setattr(os, "fstat", grow_on_post_fstat)
        res_post = cf.compare_folders(
            lb, rb, cf.FolderCompareOptions(mode="content", max_workers=1)
        )
    assert res_post.error is None
    assert fstat_hits["grew"] is True, "post-read os.fstat stability check did not execute"
    assert res_post.rows[0].status == "diff_size"
    assert res_post.rows[0].phase == "size-0B"


# ---------------------------------------------------------------------------
# R-CMPF-006: Zero-byte empty file pair fast-path
# ---------------------------------------------------------------------------


def test_r_cmpf_006_empty_pair_fast_mode_short_circuits_without_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-006: Zero-byte pair with large mtime delta in fast mode short-circuits at meta-0B with 0 opens."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "empty.txt", b"", mtime=1_700_000_000.0)
    _write_bytes(right / "empty.txt", b"", mtime=1_700_003_600.0)

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="fast"))
    assert res.error is None
    assert res.bytes_read == 0
    assert res.zero_byte_skipped == 1
    assert opened == [], f"zero-byte pair in fast mode must not be opened: {opened}"
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.status == "same"
    assert row.phase == "meta-0B"
    assert row.left_size == 0
    assert row.right_size == 0


def test_r_cmpf_006_empty_pair_content_mode_short_circuits_without_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-006: Zero-byte pair in content mode short-circuits at meta-0B with 0 opens."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "empty.txt", b"")
    _write_bytes(right / "empty.txt", b"")

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    assert res.bytes_read == 0
    assert res.zero_byte_skipped == 1
    assert opened == [], f"zero-byte pair in content mode must not be opened: {opened}"
    assert len(res.rows) == 1
    assert res.rows[0].status == "same"
    assert res.rows[0].phase == "meta-0B"


# ---------------------------------------------------------------------------
# R-CMPF-007: Symbolic link, NTFS reparse-point, and special-file safety
# ---------------------------------------------------------------------------


def test_r_cmpf_007_symlink_dir_loop_safe_when_not_following_and_when_following(
    tmp_path: Path,
) -> None:
    """R-CMPF-007 (T-307, F-6): Symlinked parent loop never recurses infinitely under either policy."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "sub" / "ok.txt", b"hello")
    _write_bytes(right / "sub" / "ok.txt", b"hello")
    try:
        os.symlink(str(left), str(left / "sub" / "loop_root"))
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    # Default follow_symlinks=False: recorded as link and never descended.
    res_no_follow = cf.compare_folders(left, right, cf.FolderCompareOptions(follow_symlinks=False))
    assert res_no_follow.error is None
    by_rel = {r.rel_path: r for r in res_no_follow.rows}
    assert by_rel["sub/loop_root"].status == "link"
    assert by_rel["sub/loop_root"].phase == "link"
    assert by_rel["sub/loop_root"].is_link is True
    assert by_rel["sub/loop_root"].left_kind == "link"
    assert by_rel["sub/ok.txt"].status == "same"
    assert not any(r.rel_path.startswith("sub/loop_root/") for r in res_no_follow.rows)

    # follow_symlinks=True: ancestor cycle guard prevents infinite recursion WITHOUT
    # dropping legitimate non-symlink sibling directories when a symlink sorts earlier (F-14).
    _write_bytes(left / "real_dir" / "data.txt", b"payload")
    os.symlink(str(left / "real_dir"), str(left / "a_link"))

    res_follow = cf.compare_folders(
        left, right, cf.FolderCompareOptions(follow_symlinks=True, max_depth=8)
    )
    assert res_follow.error is None
    assert res_follow.truncated is False
    follow_by_rel = {r.rel_path: r for r in res_follow.rows}
    assert "sub/ok.txt" in follow_by_rel
    assert not any(r.rel_path.startswith("sub/loop_root/") for r in res_follow.rows)
    assert "a_link/data.txt" in follow_by_rel
    assert "real_dir/data.txt" in follow_by_rel
    assert follow_by_rel["real_dir/data.txt"].status == "left_only"
    assert "real_dir" not in follow_by_rel


def test_r_cmpf_007_one_sided_and_paired_symlinks_zero_bytes_no_target_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-007: One-sided, paired link-vs-link, and link-vs-file record link with 0 target opens."""
    from folio import compare_folder as cf

    outside_secret = _write_bytes(tmp_path / "outside_secret.txt", b"TOP-SECRET" * 50)
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    try:
        os.symlink(str(outside_secret), str(left / "one_sided_link"))
        os.symlink(str(outside_secret), str(left / "paired_links"))
        os.symlink(str(outside_secret), str(right / "paired_links"))
        os.symlink(str(outside_secret), str(left / "link_vs_file"))
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")
    _write_bytes(right / "link_vs_file", b"regular-file" * 10)

    opened = _install_file_open_spy(monkeypatch, tmp_path)
    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="content", follow_symlinks=False)
    )
    assert res.error is None
    assert res.bytes_read == 0
    assert opened == [], f"symlink comparison must not open link or targets: {opened}"

    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["one_sided_link"].status == "link"
    assert by_rel["one_sided_link"].phase == "link"
    assert by_rel["one_sided_link"].is_link is True
    assert by_rel["one_sided_link"].left_kind == "link"
    assert by_rel["one_sided_link"].right_kind is None

    assert by_rel["paired_links"].status == "link"
    assert by_rel["paired_links"].phase == "link"
    assert by_rel["paired_links"].is_link is True
    assert by_rel["paired_links"].left_kind == "link"
    assert by_rel["paired_links"].right_kind == "link"

    assert by_rel["link_vs_file"].status == "link"
    assert by_rel["link_vs_file"].phase == "link"
    assert by_rel["link_vs_file"].is_link is True
    assert by_rel["link_vs_file"].left_kind == "link"
    assert by_rel["link_vs_file"].right_kind == "file"


def test_r_cmpf_007_link_vs_dir_prunes_descendants_not_sibling_prefix(
    tmp_path: Path,
) -> None:
    """R-CMPF-007 (F-6): Link-vs-dir records link, prunes strict key+'/' descendants, keeps sibling prefix."""
    from folio import compare_folder as cf

    target_dir = tmp_path / "real_target"
    target_dir.mkdir()
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    try:
        os.symlink(str(target_dir), str(left / "linkdir"))
    except (OSError, NotImplementedError) as exc:
        pytest.skip(f"symlinks unavailable: {exc}")

    _write_bytes(right / "linkdir" / "inside.txt", b"must be pruned")
    _write_bytes(right / "linkdir" / "sub" / "deep.txt", b"must also be pruned")
    _write_bytes(right / "linkdir2" / "keep.txt", b"sibling prefix must remain")

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(follow_symlinks=False))
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}

    assert by_rel["linkdir"].status == "link"
    assert by_rel["linkdir"].phase == "link"
    assert by_rel["linkdir"].is_link is True
    assert by_rel["linkdir"].left_kind == "link"
    assert by_rel["linkdir"].right_kind == "dir"

    assert "linkdir/inside.txt" not in by_rel
    assert "linkdir/sub/deep.txt" not in by_rel
    assert by_rel["linkdir2/keep.txt"].status == "right_only"


def test_r_cmpf_007_ntfs_reparse_point_and_junction_recorded_as_link_not_descended(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-007: NTFS FILE_ATTRIBUTE_REPARSE_POINT (0x0400) and is_junction() recorded as link, not descended."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    reparse_stat = SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o755,
        st_size=0,
        st_mtime=1000.0,
        st_dev=1,
        st_ino=101,
        st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT,
    )
    junction_stat = SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o755,
        st_size=0,
        st_mtime=1000.0,
        st_dev=1,
        st_ino=102,
        st_file_attributes=0,
    )
    normal_stat = SimpleNamespace(
        st_mode=stat.S_IFREG | 0o644,
        st_size=5,
        st_mtime=1000.0,
        st_dev=1,
        st_ino=103,
        st_file_attributes=0,
    )

    reparse_path = str(left / "reparse_dir")
    junc_path = str(left / "junc_dir")
    normal_path = str(left / "normal.txt")

    fake_entries = [
        _FakeDirEntry(
            "reparse_dir",
            reparse_path,
            is_dir=True,
            is_symlink=False,
            stat_result=reparse_stat,
            forbid_follow=True,
        ),
        _FakeJunctionEntry(
            "junc_dir",
            junc_path,
            is_dir=True,
            is_symlink=False,
            is_junction=True,
            stat_result=junction_stat,
            forbid_follow=True,
        ),
        _FakeDirEntry(
            "normal.txt",
            normal_path,
            is_file=True,
            is_symlink=False,
            stat_result=normal_stat,
            forbid_follow=True,
        ),
    ]

    left_norm = os.path.normpath(str(left))
    reparse_norm = os.path.normpath(reparse_path)
    junc_norm = os.path.normpath(junc_path)
    scanned: list[str] = []
    orig_scandir = os.scandir
    orig_lstat = os.lstat

    def fake_scandir(path: Any = ".") -> Any:
        norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
        scanned.append(norm)
        if norm == left_norm:
            return _FakeScandirCM(fake_entries)
        if norm in (reparse_norm, junc_norm):
            raise AssertionError(f"must never descend into reparse/junction dir: {norm}")
        return orig_scandir(path)

    def fake_lstat(path: Any, *args: Any, **kwargs: Any) -> Any:
        norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
        if norm == reparse_norm:
            return reparse_stat
        if norm == junc_norm:
            return junction_stat
        return orig_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    monkeypatch.setattr(os, "lstat", fake_lstat)

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(follow_symlinks=False))
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["reparse_dir"].status == "link"
    assert by_rel["reparse_dir"].phase == "link"
    assert by_rel["reparse_dir"].is_link is True
    assert by_rel["junc_dir"].status == "link"
    assert by_rel["junc_dir"].phase == "link"
    assert by_rel["junc_dir"].is_link is True
    assert by_rel["normal.txt"].status == "left_only"
    assert reparse_norm not in scanned
    assert junc_norm not in scanned


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="POSIX mkfifo required")
def test_r_cmpf_007_posix_fifo_special_file_non_blocking_error_isolation(
    tmp_path: Path,
) -> None:
    """R-CMPF-007 (T-307, F-2): Real POSIX named pipe FIFO never blocks and isolates as error row."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "regular.txt", b"safe-content")
    _write_bytes(right / "regular.txt", b"safe-content")
    os.mkfifo(str(left / "only.fifo"))
    os.mkfifo(str(left / "paired.fifo"))
    os.mkfifo(str(right / "paired.fifo"))

    # Guard against blocking on FIFO open with a bounded worker join.
    holder: dict[str, Any] = {}

    def _run() -> None:
        try:
            holder["res"] = cf.compare_folders(
                left, right, cf.FolderCompareOptions(mode="content", max_workers=2)
            )
        except BaseException as exc:  # pragma: no cover - surfaced below
            holder["exc"] = exc

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    t.join(timeout=5.0)
    assert not t.is_alive(), "compare_folders blocked on POSIX FIFO special file"
    if "exc" in holder:
        raise holder["exc"]
    res = holder["res"]

    assert res.error is None
    only_rows = [r for r in res.rows if r.rel_path == "only.fifo"]
    assert len(only_rows) == 1
    assert only_rows[0].status == "error"
    assert only_rows[0].phase == "error"
    assert only_rows[0].left_path is not None and only_rows[0].right_path is None
    _assert_no_terminal_controls(only_rows[0].error)

    paired_rows = [r for r in res.rows if r.rel_path == "paired.fifo"]
    assert len(paired_rows) == 2
    assert all(r.status == "error" and r.phase == "error" for r in paired_rows)
    assert {bool(r.left_path) for r in paired_rows} == {True, False}
    assert {bool(r.right_path) for r in paired_rows} == {True, False}

    reg_rows = [r for r in res.rows if r.rel_path == "regular.txt"]
    assert len(reg_rows) == 1
    assert reg_rows[0].status == "same"


def test_r_cmpf_007_toctou_eloop_and_fstat_non_regular_safe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-007 (F-2): TOCTOU ELOOP on open maps to link; fstat non-regular maps to sanitized error."""
    from folio import compare_folder as cf

    # Sub-case A: ELOOP during file open maps to status="link", phase="link".
    la, ra = tmp_path / "la", tmp_path / "ra"
    _write_bytes(la / "race.txt", b"hello" * 10)
    right_race = _write_bytes(ra / "race.txt", b"hello" * 10)
    right_race_norm = os.path.normpath(str(right_race))
    orig_os_open = os.open

    def eloop_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if isinstance(path, (str, os.PathLike)):
            norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
            if norm == right_race_norm:
                raise OSError(errno.ELOOP, "Too many levels of symbolic links")
        return orig_os_open(path, flags, *args, **kwargs)

    with monkeypatch.context() as mp:
        mp.setattr(os, "open", eloop_open)
        res_eloop = cf.compare_folders(
            la, ra, cf.FolderCompareOptions(mode="content", max_workers=1)
        )
    assert res_eloop.error is None
    assert res_eloop.rows[0].status == "link"
    assert res_eloop.rows[0].phase == "link"

    # Sub-case B: fstat reports S_IFIFO (non-regular swap) -> sanitized error row.
    lb, rb = tmp_path / "lb", tmp_path / "rb"
    _write_bytes(lb / "swap.txt", b"world" * 10)
    right_swap = _write_bytes(rb / "swap.txt", b"world" * 10)
    swap_ino = os.stat(right_swap).st_ino
    orig_fstat = os.fstat

    def fifo_fstat(fd: int) -> Any:
        st = orig_fstat(fd)
        if st.st_ino == swap_ino:
            return SimpleNamespace(
                st_mode=stat.S_IFIFO | 0o600,
                st_ino=st.st_ino,
                st_dev=st.st_dev,
                st_nlink=st.st_nlink,
                st_uid=st.st_uid,
                st_gid=st.st_gid,
                st_size=st.st_size,
                st_atime=st.st_atime,
                st_mtime=st.st_mtime,
                st_ctime=st.st_ctime,
            )
        return st

    with monkeypatch.context() as mp:
        mp.setattr(os, "fstat", fifo_fstat)
        res_fifo = cf.compare_folders(
            lb, rb, cf.FolderCompareOptions(mode="content", max_workers=1)
        )
    assert res_fifo.error is None
    assert res_fifo.rows[0].status == "error"
    assert res_fifo.rows[0].phase == "error"
    _assert_no_terminal_controls(res_fifo.rows[0].error)


# ---------------------------------------------------------------------------
# R-CMPF-008: Per-entry permission and operating-system error isolation
# ---------------------------------------------------------------------------


def test_r_cmpf_008_unreadable_subdir_isolated_side_attributed_no_dup_empty_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-008 (T-307, F-7): Unreadable subdirs emit side-attributed errors with no duplicate empty-dir row."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    (left / "locked_left").mkdir(parents=True)
    (right / "locked_right").mkdir(parents=True)
    _write_bytes(left / "good.txt", b"ok")
    _write_bytes(right / "good.txt", b"ok")

    ll_norm = os.path.normpath(str(left / "locked_left"))
    lr_norm = os.path.normpath(str(right / "locked_right"))
    orig_scandir = os.scandir

    def fake_scandir(path: Any = ".") -> Any:
        norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
        if norm == ll_norm:
            raise PermissionError("left denied \x1b[31mred\x1b[0m")
        if norm == lr_norm:
            raise PermissionError("right denied \x1b]0;title\x07\x1bPdcs\x1b\\")
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content", max_workers=1))
    assert res.error is None

    # Exactly ONE row per errored dir (no duplicate left_only / right_only empty-dir row).
    ll_rows = [r for r in res.rows if r.rel_path == "locked_left"]
    assert len(ll_rows) == 1
    assert ll_rows[0].status == "error"
    assert ll_rows[0].phase == "error"
    assert ll_rows[0].left_path is not None and ll_rows[0].right_path is None
    _assert_no_terminal_controls(ll_rows[0].error)

    lr_rows = [r for r in res.rows if r.rel_path == "locked_right"]
    assert len(lr_rows) == 1
    assert lr_rows[0].status == "error"
    assert lr_rows[0].phase == "error"
    assert lr_rows[0].right_path is not None and lr_rows[0].left_path is None
    _assert_no_terminal_controls(lr_rows[0].error)

    good_rows = [r for r in res.rows if r.rel_path == "good.txt"]
    assert len(good_rows) == 1
    assert good_rows[0].status == "same"
    _assert_counts_reconcile(res)


@pytest.mark.skipif(
    os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0),
    reason="requires non-root POSIX permissions",
)
def test_r_cmpf_008_real_chmod_unreadable_subdir_and_file_isolated(
    tmp_path: Path,
) -> None:
    """R-CMPF-008: Real chmod 0o000 unreadable subdir and paired file isolate as errors while siblings finish."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    locked_dir = left / "secret_dir"
    locked_dir.mkdir(parents=True)
    locked_file = _write_bytes(left / "locked.txt", b"secret-bytes")
    _write_bytes(right / "locked.txt", b"secret-bytes")
    _write_bytes(left / "sibling.txt", b"same-content")
    _write_bytes(right / "sibling.txt", b"same-content")

    os.chmod(locked_dir, 0o000)
    os.chmod(locked_file, 0o000)
    try:
        res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    finally:
        os.chmod(locked_dir, 0o755)
        os.chmod(locked_file, 0o644)

    assert res.error is None
    dir_rows = [r for r in res.rows if r.rel_path == "secret_dir"]
    assert len(dir_rows) == 1
    assert dir_rows[0].status == "error"
    assert dir_rows[0].left_path is not None and dir_rows[0].right_path is None

    file_rows = [r for r in res.rows if r.rel_path == "locked.txt"]
    assert len(file_rows) == 1
    assert file_rows[0].status == "error"
    assert file_rows[0].phase == "error"
    _assert_no_terminal_controls(file_rows[0].error)

    sib_rows = [r for r in res.rows if r.rel_path == "sibling.txt"]
    assert len(sib_rows) == 1
    assert sib_rows[0].status == "same"


def test_r_cmpf_008_unreadable_paired_file_isolated_siblings_continue(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-008: PermissionError with terminal escapes on one paired file isolates it while siblings pass."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    bad_file = _write_bytes(left / "broken.bin", b"12345678")
    _write_bytes(right / "broken.bin", b"12345678")
    _write_bytes(left / "ok_a.txt", b"alpha")
    _write_bytes(right / "ok_a.txt", b"alpha")
    _write_bytes(left / "ok_b.txt", b"beta1")
    _write_bytes(right / "ok_b.txt", b"beta2")

    bad_norm = os.path.normpath(str(bad_file))
    orig_os_open = os.open

    def deny_one(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        if isinstance(path, (str, os.PathLike)):
            norm = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
            if norm == bad_norm:
                raise PermissionError(
                    "denied \x1b[31mred\x1b[0m\x1b]0;x\x07\x1bPdcs_secret\x1b\\\r\nline2"
                )
        return orig_os_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", deny_one)
    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content", max_workers=2))
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["broken.bin"].status == "error"
    assert by_rel["broken.bin"].phase == "error"
    _assert_no_terminal_controls(by_rel["broken.bin"].error)
    assert "dcs_secret" not in (by_rel["broken.bin"].error or "")
    assert "denied" in (by_rel["broken.bin"].error or "")
    assert by_rel["ok_a.txt"].status == "same"
    assert by_rel["ok_b.txt"].status == "diff_content"


def test_r_cmpf_008_error_sanitization_strips_osc_dcs_csi_esc_controls_and_caps_200() -> None:
    """R-CMPF-008 (T-305, F-10): _sanitize_error_text strips OSC/DCS/CSI/ESC/C0/C1 and caps at 200 chars."""
    from folio import compare_folder as cf

    # Exact graph example T-305.
    t305 = cf._sanitize_error_text(
        PermissionError("denied \x1b[31mred\x1b[0m\x1b]0;t\x07\r\nfoo")
    )
    assert t305 == "denied red foo"

    # Full 4-stage ANSI + 8-bit C1 sequence + C0/C1 control stripping check (F-15).
    hostile = (
        "err \x1b]2;window_title\x1b\\"
        "\x1bPdcs_body\x1b\\"
        "\x1b[1;31mbold\x1b[0m"
        "\x1bM"
        "\x9d0;c1_title\x9c"
        "\x90c1_dcs\x9c"
        "\x9b31mc1red\x9b0m"
        "\x00\x07\x1f\x7f\x85\x9b"
        "   tail\t\nend"
    )
    cleaned = cf._sanitize_error_text(hostile)
    _assert_no_terminal_controls(cleaned)
    assert "window_title" not in cleaned
    assert "dcs_body" not in cleaned
    assert "c1_title" not in cleaned
    assert "c1_dcs" not in cleaned
    assert "31m" not in cleaned
    assert "err" in cleaned and "bold" in cleaned and "c1red" in cleaned and "tail end" in cleaned

    # F-17: _read_exact on non-blocking stream returning None must raise EAGAIN, never spin.
    class _NoneStream:
        def read(self, _n: int = -1) -> Any:
            return None

    with pytest.raises(OSError) as exc_info:
        cf._read_exact(_NoneStream(), 16)  # type: ignore[arg-type]
    assert exc_info.value.errno == errno.EAGAIN

    # Length cap at 200 characters.
    long_msg = "x" * 500
    capped = cf._sanitize_error_text(OSError(long_msg))
    assert len(capped) <= 200
    assert capped.startswith("x")


# ---------------------------------------------------------------------------
# R-CMPF-009: Depth, entry-count, and exclude-pattern bounds
# ---------------------------------------------------------------------------


def test_r_cmpf_009_exclude_patterns_prune_dirs_and_omit_matching_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-009 (T-307, F-9): Exclude patterns omit matching files/paths and prune excluded dirs."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "node_modules" / "pkg" / "index.js", b"huge")
    _write_bytes(left / "scratch.tmp", b"temp")
    _write_bytes(left / "build" / "cache" / "obj.o", b"cached")
    _write_bytes(left / "src" / "app.py", b"keep")
    _write_bytes(right / "src" / "app.py", b"keep")

    scanned: list[str] = []
    orig_scandir = os.scandir

    def spy_scandir(path: Any = ".") -> Any:
        scanned.append(os.path.normpath(_strip_win_long_prefix(os.fspath(path))))
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", spy_scandir)
    opts = cf.FolderCompareOptions(exclude_patterns=("node_modules", "*.tmp", "build/cache"))
    res = cf.compare_folders(left, right, opts)

    assert res.error is None
    assert res.truncated is False
    rels = [r.rel_path for r in res.rows]
    assert rels == ["src/app.py"]
    assert not any("node_modules" in s for s in scanned), f"excluded dir was scanned: {scanned}"
    assert not any(
        s.endswith(os.path.join("build", "cache")) for s in scanned
    ), f"excluded rel_path dir was scanned: {scanned}"


def test_r_cmpf_009_exclude_patterns_respect_case_sensitivity(tmp_path: Path) -> None:
    """R-CMPF-009 (F-9): Exclude matching obeys case_sensitive=True vs case_sensitive=False."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "drop.TMP", b"upper")
    _write_bytes(left / "keep.tmp", b"lower")
    right.mkdir()

    res_cs = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(case_sensitive=True, exclude_patterns=("*.TMP",)),
    )
    assert [r.rel_path for r in res_cs.rows] == ["keep.tmp"]

    res_ci = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(case_sensitive=False, exclude_patterns=("*.TMP",)),
    )
    assert res_ci.rows == ()


def test_r_cmpf_009_max_depth_truncates_only_when_subdir_skipped(tmp_path: Path) -> None:
    """R-CMPF-009 (F-9): max_depth sets truncated=True only when an actual subdir is skipped."""
    from folio import compare_folder as cf

    # Deep tree: sub/deep/leaf.txt exceeds max_depth=1 -> truncated=True.
    l_deep, r_deep = tmp_path / "l_deep", tmp_path / "r_deep"
    _write_bytes(l_deep / "root.txt", b"0")
    _write_bytes(l_deep / "sub" / "lvl1.txt", b"1")
    _write_bytes(l_deep / "sub" / "deep" / "leaf.txt", b"2")
    r_deep.mkdir()

    res_trunc = cf.compare_folders(l_deep, r_deep, cf.FolderCompareOptions(max_depth=1))
    assert res_trunc.error is None
    assert res_trunc.truncated is True
    rels = {r.rel_path for r in res_trunc.rows}
    assert "root.txt" in rels
    assert "sub/lvl1.txt" in rels
    assert "sub/deep/leaf.txt" not in rels

    # Shallow tree: fits within max_depth=1 with NO subdir skipped -> truncated=False.
    l_ok, r_ok = tmp_path / "l_ok", tmp_path / "r_ok"
    _write_bytes(l_ok / "root.txt", b"0")
    _write_bytes(l_ok / "sub" / "lvl1.txt", b"1")
    r_ok.mkdir()

    res_ok = cf.compare_folders(l_ok, r_ok, cf.FolderCompareOptions(max_depth=1))
    assert res_ok.error is None
    assert res_ok.truncated is False
    assert {r.rel_path for r in res_ok.rows} == {"root.txt", "sub/lvl1.txt"}

    # Flat tree with max_depth=0 (no subdirs exist) -> truncated=False.
    l_flat, r_flat = tmp_path / "l_flat", tmp_path / "r_flat"
    _write_bytes(l_flat / "a.txt", b"a")
    r_flat.mkdir()
    res_flat = cf.compare_folders(l_flat, r_flat, cf.FolderCompareOptions(max_depth=0))
    assert res_flat.truncated is False
    assert [r.rel_path for r in res_flat.rows] == ["a.txt"]


def test_r_cmpf_009_max_entries_truncates_and_counts_error_rows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-009 (F-7, F-9): max_entries enforces per-tree cap, counts error rows, and sets truncated=True."""
    from folio import compare_folder as cf

    # Regular files exceeding max_entries=3.
    l1, r1 = tmp_path / "l1", tmp_path / "r1"
    for i in range(10):
        _write_bytes(l1 / f"f{i:02d}.txt", b"x")
    r1.mkdir()

    res_reg = cf.compare_folders(l1, r1, cf.FolderCompareOptions(max_entries=3))
    assert res_reg.error is None
    assert res_reg.truncated is True
    assert len(res_reg.rows) <= 3

    # Error rows (special FIFO entries) MUST count toward max_entries=3!
    l2, r2 = tmp_path / "l2", tmp_path / "r2"
    l2.mkdir()
    r2.mkdir()
    fifo_stat = SimpleNamespace(
        st_mode=stat.S_IFIFO | 0o600,
        st_size=0,
        st_mtime=1000.0,
        st_dev=1,
        st_ino=50,
        st_file_attributes=0,
    )
    reg_stat = SimpleNamespace(
        st_mode=stat.S_IFREG | 0o644,
        st_size=1,
        st_mtime=1000.0,
        st_dev=1,
        st_ino=60,
        st_file_attributes=0,
    )
    mixed = [
        _FakeDirEntry(f"a_err_{i}", str(l2 / f"a_err_{i}"), stat_result=fifo_stat)
        for i in range(4)
    ] + [
        _FakeDirEntry(f"z_ok_{i}.txt", str(l2 / f"z_ok_{i}.txt"), is_file=True, stat_result=reg_stat)
        for i in range(2)
    ]
    l2_norm = os.path.normpath(str(l2))
    orig_scandir = os.scandir

    def fake_scandir(path: Any = ".") -> Any:
        if os.path.normpath(_strip_win_long_prefix(os.fspath(path))) == l2_norm:
            return _FakeScandirCM(mixed)
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", fake_scandir)
    res_err_cap = cf.compare_folders(l2, r2, cf.FolderCompareOptions(max_entries=3))
    assert res_err_cap.error is None
    assert res_err_cap.truncated is True
    assert len(res_err_cap.rows) <= 3
    assert not any(r.rel_path.startswith("z_ok_") for r in res_err_cap.rows)


def test_r_cmpf_009_uncapped_comparison_not_truncated(tmp_path: Path) -> None:
    """R-CMPF-009: Normal tree below depth and entry bounds reports truncated=False."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "a" / "b.txt", b"1")
    _write_bytes(right / "a" / "b.txt", b"1")

    res = cf.compare_folders(left, right)
    assert res.error is None
    assert res.truncated is False
    assert len(res.rows) == 1


# ---------------------------------------------------------------------------
# R-CMPF-010: Cooperative cancellation during walk and byte verification
# ---------------------------------------------------------------------------


def test_r_cmpf_010_precancelled_returns_empty_cancelled_zero_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-010: Pre-set cancel_event returns cancelled=True, rows=(), bytes_read=0, 0 scans."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "a.txt", b"hello")
    _write_bytes(right / "a.txt", b"hello")

    scans: list[str] = []
    orig_scandir = os.scandir

    def spy_scandir(path: Any = ".") -> Any:
        scans.append(os.fspath(path))
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", spy_scandir)
    ev = threading.Event()
    ev.set()

    res = cf.compare_folders(left, right, cancel_event=ev)
    assert res.cancelled is True
    assert res.error is None
    assert res.rows == ()
    assert res.bytes_read == 0
    assert scans == []
    _assert_counts_reconcile(res)

    # F-13: pre-cancelled call still validates roots & respects remote single-worker cap.
    res_bad = cf.compare_folders("", right, cancel_event=ev)
    assert res_bad.error is not None
    assert res_bad.bytes_read == 0

    res_remote = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(max_workers=4),
        cancel_event=ev,
        is_remote_fn=lambda _p: True,
    )
    assert res_remote.cancelled is True
    assert res_remote.effective_workers == 1
    assert scans == []


def test_r_cmpf_010_mid_walk_cancel_stops_promptly_and_marks_cancelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-010 (F-13): Mid-walk cancel inside _walk_tree_entries stops subdir scanning promptly."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    for i in range(20):
        _write_bytes(left / f"d{i:02d}" / "f.txt", b"x")
    right.mkdir()

    ev = threading.Event()
    scanned_paths: list[str] = []
    subdir_scans = {"count": 0}
    orig_scandir = os.scandir

    def cancelling_scandir(path: Any = ".") -> Any:
        p = os.path.normpath(_strip_win_long_prefix(os.fspath(path)))
        scanned_paths.append(p)
        base = os.path.basename(p)
        if base.startswith("d"):
            subdir_scans["count"] += 1
            if subdir_scans["count"] >= 2:
                ev.set()
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", cancelling_scandir)
    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(max_workers=1), cancel_event=ev
    )
    assert res.cancelled is True
    assert res.error is None
    # Non-vacuous proof that _walk_tree_entries actually ran into subdirs and stopped early (F-13).
    assert subdir_scans["count"] >= 2
    assert subdir_scans["count"] < 15
    assert len(scanned_paths) < 16
    _assert_counts_reconcile(res)


def test_r_cmpf_010_mid_stream_cancel_omits_unverified_pair_and_stops_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-010 (T-308, F-1): Mid-stream cancel omits unverified pair rather than marking same or error."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    size = 600_000
    payload = b"S" * size
    lfile = _write_bytes(left / "huge.bin", payload)
    rfile = _write_bytes(right / "huge.bin", payload)
    target_inos = {os.stat(lfile).st_ino, os.stat(rfile).st_ino}

    ev = threading.Event()
    read_calls = {"count": 0}
    orig_fdopen = os.fdopen

    class _CancelAfterReadsProxy:
        def __init__(self, fp: Any) -> None:
            self._fp = fp

        def read(self, n: int = -1) -> bytes:
            data = self._fp.read(n)
            read_calls["count"] += 1
            # Trigger cancellation during Tier 2 interior chunk 0 (after 4 Tier-1 edge reads).
            if read_calls["count"] >= 5:
                ev.set()
            return data

        def __enter__(self) -> "_CancelAfterReadsProxy":
            self._fp.__enter__()
            return self

        def __exit__(self, *args: Any) -> Any:
            return self._fp.__exit__(*args)

        def __getattr__(self, name: str) -> Any:
            return getattr(self._fp, name)

    def wrapped_fdopen(fd: int, *args: Any, **kwargs: Any) -> Any:
        st_ino = os.fstat(fd).st_ino
        fp = orig_fdopen(fd, *args, **kwargs)
        if st_ino in target_inos:
            return _CancelAfterReadsProxy(fp)
        return fp

    monkeypatch.setattr(os, "fdopen", wrapped_fdopen)
    res = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=1),
        cancel_event=ev,
    )
    assert res.cancelled is True
    assert res.error is None
    assert ev.is_set()
    # Critical F-1 invariant: cancelled pair MUST be omitted, NEVER marked same or error!
    assert res.rows == (), f"cancelled unverified pair must be omitted, got {res.rows}"
    assert res.counts["same"] == 0
    assert res.counts["error"] == 0
    assert res.bytes_read < 2 * size
    _assert_counts_reconcile(res)


def test_r_cmpf_010_progress_triggered_cancel_omits_remaining_pairs(
    tmp_path: Path,
) -> None:
    """R-CMPF-010 (F-1): Triggering cancel_event from on_progress omits remaining unverified pairs."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    total_files = 12
    payload = b"P" * 100_000
    for i in range(total_files):
        _write_bytes(left / f"pair_{i:02d}.bin", payload)
        _write_bytes(right / f"pair_{i:02d}.bin", payload)

    ev = threading.Event()

    def on_progress(snap: Any) -> None:
        if snap.phase == "verify" and snap.verified_pairs >= 1:
            ev.set()

    res = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=1, progress_interval_s=0.0),
        cancel_event=ev,
        on_progress=on_progress,
    )
    assert res.cancelled is True
    assert res.error is None
    assert len(res.rows) < total_files
    assert all(r.status == "same" for r in res.rows)
    _assert_counts_reconcile(res)

    # F-16: Also exercise multi-worker (max_workers=4) progress-triggered cancellation with no thread leak.
    left_mw = tmp_path / "left_mw"
    right_mw = tmp_path / "right_mw"
    mw_total = 32
    mw_payload = b"M" * 150_000
    for i in range(mw_total):
        _write_bytes(left_mw / f"mw_{i:02d}.bin", mw_payload)
        _write_bytes(right_mw / f"mw_{i:02d}.bin", mw_payload)
    ev_mw = threading.Event()
    threads_before = set(threading.enumerate())

    def on_progress_mw(snap: Any) -> None:
        if snap.phase == "verify" and snap.verified_pairs >= 1:
            ev_mw.set()

    res_mw = cf.compare_folders(
        left_mw,
        right_mw,
        cf.FolderCompareOptions(mode="content", max_workers=4, progress_interval_s=0.0),
        cancel_event=ev_mw,
        on_progress=on_progress_mw,
    )
    assert res_mw.cancelled is True
    assert res_mw.error is None
    assert len(res_mw.rows) < mw_total
    assert all(r.status == "same" for r in res_mw.rows)
    _assert_counts_reconcile(res_mw)
    assert set(threading.enumerate()) - threads_before == set()


# ---------------------------------------------------------------------------
# R-CMPF-011: Serialized progress callbacks and aggregate efficiency telemetry
# ---------------------------------------------------------------------------


def test_r_cmpf_011_progress_callbacks_orchestrator_thread_monotonic_and_done(
    tmp_path: Path,
) -> None:
    """R-CMPF-011 (T-303, F-8): Serialized orchestrator-thread monotonic progress ending with phase='done'."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    t0 = 1_700_000_000.0

    # 2 size-diff pairs (Tier 0 skipped).
    for i in range(2):
        _write_bytes(left / f"sz_{i}.bin", b"A" * 100, mtime=t0)
        _write_bytes(right / f"sz_{i}.bin", b"A" * 200, mtime=t0)
    # 1 zero-byte pair (Tier 0 skipped).
    _write_bytes(left / "empty.txt", b"", mtime=t0)
    _write_bytes(right / "empty.txt", b"", mtime=t0 + 100.0)
    # 2 fast-mtime-match pairs (Tier 0 skipped).
    for i in range(2):
        _write_bytes(left / f"fast_{i}.bin", b"F" * 1000, mtime=t0)
        _write_bytes(right / f"fast_{i}.bin", b"F" * 1000, mtime=t0 + 0.5)
    # 4 pairs requiring Tier 1/2 byte verification (mtime delta > 2.0s).
    for i in range(4):
        _write_bytes(left / f"ver_{i}.bin", b"V" * 20_000, mtime=t0)
        _write_bytes(
            right / f"ver_{i}.bin",
            (b"V" * 20_000) if i % 2 == 0 else (b"X" + b"V" * 19_999),
            mtime=t0 + 20.0,
        )
    # 1 one-sided entry (not a pair).
    _write_bytes(left / "only_l.txt", b"solo", mtime=t0)

    main_tid = threading.get_ident()
    events: list[tuple[int, Any]] = []

    def cb(snap: Any) -> None:
        events.append((threading.get_ident(), snap))

    res = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="fast", max_workers=4, progress_interval_s=0.0),
        on_progress=cb,
    )
    assert res.error is None
    assert len(events) >= 2

    # Every callback MUST execute strictly on the orchestrator thread.
    for tid, snap in events:
        assert tid == main_tid, f"progress callback ran on worker thread {tid} != {main_tid}"
        assert isinstance(snap, cf.FolderCompareProgress)
        assert snap.phase in {"walk", "verify", "done"}
        assert 0 <= snap.zero_byte_skipped <= snap.verified_pairs <= snap.total_pairs

    # Monotonic non-decreasing progression.
    snaps = [s for _, s in events]
    for prev, cur in zip(snaps, snaps[1:]):
        assert cur.discovered_entries >= prev.discovered_entries
        assert cur.verified_pairs >= prev.verified_pairs
        assert cur.bytes_read >= prev.bytes_read
        assert cur.zero_byte_skipped >= prev.zero_byte_skipped

    # Final snapshot MUST be "done" matching result totals.
    last = snaps[-1]
    assert last.phase == "done"
    assert last.total_pairs == 9
    assert last.verified_pairs == 9
    assert last.zero_byte_skipped == 5 == res.zero_byte_skipped
    assert last.bytes_read == res.bytes_read > 0
    _assert_counts_reconcile(res)


def test_r_cmpf_011_progress_callback_exception_isolated_no_thread_leak(
    tmp_path: Path,
) -> None:
    """R-CMPF-011 (F-8): Raising on_progress never aborts comparison or leaks worker threads."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    for i in range(8):
        _write_bytes(left / f"f{i}.bin", b"D" * 10_000)
        _write_bytes(right / f"f{i}.bin", b"D" * 10_000)

    before_tids = {t.ident for t in threading.enumerate() if t.is_alive()}
    calls = {"n": 0}

    def exploding_cb(_snap: Any) -> None:
        calls["n"] += 1
        raise RuntimeError("progress ui failure")

    res = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=4, progress_interval_s=0.0),
        on_progress=exploding_cb,
    )
    assert calls["n"] >= 1
    assert res.error is None
    assert res.cancelled is False
    assert len(res.rows) == 8
    assert res.counts["same"] == 8

    leaked = [t for t in threading.enumerate() if t.is_alive() and t.ident not in before_tids]
    assert leaked == [], f"worker threads leaked after callback exception: {leaked}"


def test_r_cmpf_011_counts_reconciliation_and_telemetry_exact(tmp_path: Path) -> None:
    """R-CMPF-011: Exact 10-key counts reconciliation, zero_byte_skipped, and elapsed_s >= 0."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    t0 = 1_700_000_000.0

    _write_bytes(left / "same_0b.txt", b"", mtime=t0)
    _write_bytes(right / "same_0b.txt", b"", mtime=t0 + 50.0)
    _write_bytes(left / "same_fast.txt", b"123456", mtime=t0)
    _write_bytes(right / "same_fast.txt", b"123456", mtime=t0)
    _write_bytes(left / "same_read.txt", b"abcdef", mtime=t0)
    _write_bytes(right / "same_read.txt", b"abcdef", mtime=t0 + 25.0)
    _write_bytes(left / "diff_sz.txt", b"short", mtime=t0)
    _write_bytes(right / "diff_sz.txt", b"much-longer", mtime=t0)
    _write_bytes(left / "diff_cnt.txt", b"hello1", mtime=t0)
    _write_bytes(right / "diff_cnt.txt", b"hello2", mtime=t0 + 25.0)
    _write_bytes(left / "mismatch", b"file", mtime=t0)
    _write_bytes(right / "mismatch" / "pruned.txt", b"x", mtime=t0)
    _write_bytes(left / "only_l.txt", b"l", mtime=t0)
    _write_bytes(right / "only_r.txt", b"r", mtime=t0)

    has_link = False
    try:
        os.symlink(str(left / "only_l.txt"), str(left / "sym_l"))
        has_link = True
    except (OSError, NotImplementedError):
        pass

    has_fifo = False
    if hasattr(os, "mkfifo"):
        os.mkfifo(str(left / "pipe.fifo"))
        has_fifo = True

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="fast"))
    assert res.error is None
    _assert_counts_reconcile(res)
    assert res.counts["same"] == 3
    assert res.counts["diff_size"] == 1
    assert res.counts["diff_content"] == 1
    assert res.counts["type_mismatch"] == 1
    assert res.counts["diff"] == 3
    assert res.counts["left_only"] == 1
    assert res.counts["right_only"] == 1
    assert res.counts["link"] == (1 if has_link else 0)
    assert res.counts["error"] == (1 if has_fifo else 0)
    # 3 Tier-0 skipped pairs: same_0b, same_fast, diff_sz.
    assert res.zero_byte_skipped == 3
    assert math.isfinite(res.elapsed_s) and res.elapsed_s >= 0.0


# ---------------------------------------------------------------------------
# R-CMPF-012: Case-sensitivity pairing, collision determinism & "/" joining
# ---------------------------------------------------------------------------


def test_r_cmpf_012_case_insensitive_pairing_uses_left_display_casing(
    tmp_path: Path,
) -> None:
    """R-CMPF-012 (F-5): case_sensitive=False pairs case-folded paths using left-side display casing."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "SubDir" / "Report.TXT", b"left-v1")
    _write_bytes(right / "subdir" / "report.txt", b"rigt-v2")

    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="content", case_sensitive=False)
    )
    assert res.error is None
    assert len(res.rows) == 1
    row = res.rows[0]
    assert row.rel_path == "SubDir/Report.TXT"
    assert row.status == "diff_content"
    assert row.left_path is not None and row.right_path is not None


@pytest.mark.skipif(os.name == "nt", reason="requires case-sensitive filesystem for colliding siblings")
def test_r_cmpf_012_same_side_collision_keeps_lexicographically_smallest_and_emits_error(
    tmp_path: Path,
) -> None:
    """R-CMPF-012 (T-307, F-5): Same-side collisions keep smallest exact path, emit error, skip colliding dir."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    # "Readme.md" < "readme.md" lexicographically; "Mod" < "mod" lexicographically.
    _write_bytes(left / "Readme.md", b"canonical-doc")
    _write_bytes(left / "readme.md", b"colliding-doc")
    _write_bytes(left / "Mod" / "inside.py", b"kept-dir-child")
    _write_bytes(left / "mod" / "should_not_descend.py", b"must-be-skipped")
    _write_bytes(right / "README.MD", b"canonical-doc")
    _write_bytes(right / "MOD" / "inside.py", b"kept-dir-child")

    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="content", case_sensitive=False)
    )
    assert res.error is None

    readme_kept = [r for r in res.rows if r.rel_path == "Readme.md"]
    assert len(readme_kept) == 1
    assert readme_kept[0].status == "same"

    readme_err = [r for r in res.rows if r.rel_path == "readme.md"]
    assert len(readme_err) == 1
    assert readme_err[0].status == "error"
    assert readme_err[0].phase == "error"
    assert readme_err[0].left_path is not None and readme_err[0].right_path is None
    _assert_no_terminal_controls(readme_err[0].error)

    mod_kept = [r for r in res.rows if r.rel_path == "Mod/inside.py"]
    assert len(mod_kept) == 1
    assert mod_kept[0].status == "same"

    mod_err = [r for r in res.rows if r.rel_path == "mod"]
    assert len(mod_err) == 1
    assert mod_err[0].status == "error"
    assert not any("should_not_descend.py" in r.rel_path for r in res.rows)


def test_r_cmpf_012_same_side_collision_independent_of_scandir_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-012 (F-5): Even when scandir yields 'readme.md' before 'Readme.md', 'Readme.md' wins."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    def _fstat(ino: int) -> Any:
        return SimpleNamespace(
            st_mode=stat.S_IFREG | 0o644,
            st_size=10,
            st_mtime=1000.0,
            st_dev=1,
            st_ino=ino,
            st_file_attributes=0,
        )

    left_norm = os.path.normpath(str(left))
    orig_scandir = os.scandir

    def reverse_scandir(path: Any = ".") -> Any:
        if os.path.normpath(_strip_win_long_prefix(os.fspath(path))) == left_norm:
            return _FakeScandirCM(
                [
                    _FakeDirEntry("readme.md", str(left / "readme.md"), is_file=True, stat_result=_fstat(1)),
                    _FakeDirEntry("Readme.md", str(left / "Readme.md"), is_file=True, stat_result=_fstat(2)),
                ]
            )
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", reverse_scandir)
    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(mode="size_only", case_sensitive=False)
    )
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["Readme.md"].status == "left_only"
    assert by_rel["readme.md"].status == "error"
    _assert_no_terminal_controls(by_rel["readme.md"].error)


def test_r_cmpf_012_case_sensitive_keeps_distinct_and_preserves_literal_filename_chars(
    tmp_path: Path,
) -> None:
    """R-CMPF-012 (F-9): case_sensitive=True separates Alpha.txt vs alpha.txt; literal filename chars preserved."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "Alpha.txt", b"upper")
    _write_bytes(right / "alpha.txt", b"lower")
    if os.name != "nt":
        _write_bytes(left / "sub" / "a\\b.txt", b"literal-backslash")

    res = cf.compare_folders(
        left, right, cf.FolderCompareOptions(case_sensitive=True)
    )
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["Alpha.txt"].status == "left_only"
    assert by_rel["alpha.txt"].status == "right_only"
    if os.name != "nt":
        assert "sub/a\\b.txt" in by_rel
        assert "sub/a/b.txt" not in by_rel


# ---------------------------------------------------------------------------
# R-CMPF-013: Deterministic row filtering and substring query projection
# ---------------------------------------------------------------------------


def test_r_cmpf_013_all_seven_canonical_kinds_and_diff_group_complete(
    tmp_path: Path,
) -> None:
    """R-CMPF-013 (F-8): filter_compare_rows handles all 7 VALID_FILTER_KINDS accurately."""
    from folio import compare_folder as cf

    assert cf.VALID_FILTER_KINDS == frozenset(
        {"all", "diff", "left_only", "right_only", "same", "link", "error"}
    )
    assert cf.DIFF_STATUSES == frozenset({"diff_size", "diff_content", "type_mismatch"})

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "same.txt", b"same")
    _write_bytes(right / "same.txt", b"same")
    _write_bytes(left / "diff_sz.txt", b"1")
    _write_bytes(right / "diff_sz.txt", b"123")
    _write_bytes(left / "diff_cnt.txt", b"aaa")
    _write_bytes(right / "diff_cnt.txt", b"bbb")
    _write_bytes(left / "mismatch", b"file")
    _write_bytes(right / "mismatch" / "child.txt", b"x")
    _write_bytes(left / "only_l.txt", b"l")
    _write_bytes(right / "only_r.txt", b"r")

    rows = list(
        cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content")).rows
    )
    # Ensure link and error rows exist even on platforms without symlink/mkfifo.
    if not any(r.status == "link" for r in rows):
        rows.append(
            cf.FolderCompareRow(
                rel_path="sym_item",
                status="link",
                phase="link",
                left_path=str(left / "sym_item"),
                right_path=None,
                left_size=None,
                right_size=None,
                left_mtime=None,
                right_mtime=None,
                left_kind="link",
                right_kind=None,
                is_link=True,
            )
        )
    if not any(r.status == "error" for r in rows):
        rows.append(
            cf.FolderCompareRow(
                rel_path="err_item",
                status="error",
                phase="error",
                left_path=str(left / "err_item"),
                right_path=None,
                left_size=None,
                right_size=None,
                left_mtime=None,
                right_mtime=None,
                error="denied",
            )
        )

    assert cf.filter_compare_rows(rows, kind="all") == tuple(rows)
    diff_rows = cf.filter_compare_rows(rows, kind="diff")
    assert {r.status for r in diff_rows} == {"diff_size", "diff_content", "type_mismatch"}
    assert [r.rel_path for r in cf.filter_compare_rows(rows, kind="left_only")] == ["only_l.txt"]
    assert [r.rel_path for r in cf.filter_compare_rows(rows, kind="right_only")] == ["only_r.txt"]
    assert [r.rel_path for r in cf.filter_compare_rows(rows, kind="same")] == ["same.txt"]
    assert [r.rel_path for r in cf.filter_compare_rows(rows, kind="link")] == ["sym_item"]
    assert [r.rel_path for r in cf.filter_compare_rows(rows, kind="error")] == ["err_item"]


def test_r_cmpf_013_unrecognized_kind_returns_empty_tuple() -> None:
    """R-CMPF-013 (T-310, F-8): Unrecognized filter kind returns empty tuple ()."""
    from folio import compare_folder as cf

    sample = (
        cf.FolderCompareRow(
            rel_path="a.txt",
            status="diff_size",
            phase="size-0B",
            left_path="/l/a.txt",
            right_path="/r/a.txt",
            left_size=1,
            right_size=2,
            left_mtime=1.0,
            right_mtime=1.0,
        ),
    )
    for bad_kind in ("bogus", "", "DIFF", "diff_size", "unknown"):
        assert cf.filter_compare_rows(sample, kind=bad_kind) == ()


def test_r_cmpf_013_case_insensitive_query_combined_filter_and_non_mutation() -> None:
    """R-CMPF-013 (T-310): Combined kind+query filtering preserves input order without mutating input."""
    from folio import compare_folder as cf

    def _row(rel: str, status: str) -> Any:
        return cf.FolderCompareRow(
            rel_path=rel,
            status=status,
            phase="meta-0B",
            left_path=f"/l/{rel}",
            right_path=f"/r/{rel}",
            left_size=1,
            right_size=1,
            left_mtime=1.0,
            right_mtime=1.0,
        )

    # Deliberately unsorted input list to verify original order is preserved and list is not mutated.
    source_list = [
        _row("fw/Ctrl_Second.c", "diff_content"),
        _row("fw/ctrl_same.c", "same"),
        _row("other/readme.md", "diff_size"),
        _row("fw/CTRL_First.c", "type_mismatch"),
        _row("fw/ctrl_size.bin", "diff_size"),
    ]
    snapshot_before = list(source_list)

    combined = cf.filter_compare_rows(source_list, kind="diff", query="  ctrl  ")
    assert isinstance(combined, tuple)
    assert [r.rel_path for r in combined] == [
        "fw/Ctrl_Second.c",
        "fw/CTRL_First.c",
        "fw/ctrl_size.bin",
    ]

    query_only = cf.filter_compare_rows(source_list, kind="all", query="README")
    assert [r.rel_path for r in query_only] == ["other/readme.md"]

    whitespace_query = cf.filter_compare_rows(source_list, kind="all", query="   ")
    assert whitespace_query == tuple(source_list)

    assert source_list == snapshot_before


# ---------------------------------------------------------------------------
# R-CMPF-014: Binary hint classification during byte verification
# ---------------------------------------------------------------------------


def test_r_cmpf_014_nul_byte_sets_binary_hint_in_tier1_and_tier2_without_extra_reads(
    tmp_path: Path,
) -> None:
    """R-CMPF-014 (T-302): NUL byte in sampled head sets is_binary_hint=True in Tier 1 & 2 with 0 extra reads."""
    from folio import compare_folder as cf

    edge = cf.DEFAULT_EDGE_BYTES

    # Tier 1 head diff with NUL only on right side (20 KB).
    l1, r1 = tmp_path / "l1", tmp_path / "r1"
    size1 = 20_000
    _write_bytes(l1 / "fw" / "app.bin", b"A" * size1)
    _write_bytes(r1 / "fw" / "app.bin", b"A" * 10 + b"\x00" + b"A" * (size1 - 11))

    res1 = cf.compare_folders(l1, r1, cf.FolderCompareOptions(mode="content"))
    assert res1.error is None
    assert res1.rows[0].status == "diff_content"
    assert res1.rows[0].phase == "edge-4K"
    assert res1.rows[0].is_binary_hint is True
    assert res1.bytes_read == 2 * edge  # Zero extra disk reads beyond head probe.

    # Tier 1 identical binary file (20 KB) -> exact 2 * size1 bytes read.
    l2, r2 = tmp_path / "l2", tmp_path / "r2"
    bin_payload = b"\x7fELF\x00" + (b"X" * (size1 - 5))
    _write_bytes(l2 / "elf.bin", bin_payload)
    _write_bytes(r2 / "elf.bin", bin_payload)

    res2 = cf.compare_folders(l2, r2, cf.FolderCompareOptions(mode="content"))
    assert res2.error is None
    assert res2.rows[0].status == "same"
    assert res2.rows[0].is_binary_hint is True
    assert res2.bytes_read == 2 * size1

    # Tier 2 small binary file (128 B <= 2 * edge_bytes).
    l3, r3 = tmp_path / "l3", tmp_path / "r3"
    small_bin = b"\x00\x01\x02\x03" * 32
    _write_bytes(l3 / "tiny.bin", small_bin)
    _write_bytes(r3 / "tiny.bin", small_bin)

    res3 = cf.compare_folders(l3, r3, cf.FolderCompareOptions(mode="content"))
    assert res3.error is None
    assert res3.rows[0].status == "same"
    assert res3.rows[0].phase == "chunk-64K"
    assert res3.rows[0].is_binary_hint is True
    assert res3.bytes_read == 2 * len(small_bin)


def test_r_cmpf_014_clean_utf8_text_sets_binary_hint_false(tmp_path: Path) -> None:
    """R-CMPF-014: Clean UTF-8 text files in Tier 1 and Tier 2 set is_binary_hint=False."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    large_txt = ("linea de prueba con acentos: arbol, cafe\n".encode("utf-8")) * 600
    small_txt = "hola mundo\n".encode("utf-8") * 10
    _write_bytes(left / "large.txt", large_txt)
    _write_bytes(right / "large.txt", large_txt)
    _write_bytes(left / "small.txt", small_txt)
    _write_bytes(right / "small.txt", small_txt)

    res = cf.compare_folders(left, right, cf.FolderCompareOptions(mode="content"))
    assert res.error is None
    by_rel = {r.rel_path: r for r in res.rows}
    assert by_rel["large.txt"].is_binary_hint is False
    assert by_rel["small.txt"].is_binary_hint is False


# ---------------------------------------------------------------------------
# R-CMPF-015: Remote-share single-worker concurrency cap
# ---------------------------------------------------------------------------


def test_r_cmpf_015_is_remote_fn_true_and_raising_fail_closed_to_single_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-015 (T-309, F-4): is_remote_fn=True or raising fails closed to effective_workers=1."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    for i in range(4):
        _write_bytes(left / f"f{i}.txt", b"same" * 50)
        _write_bytes(right / f"f{i}.txt", b"same" * 50)

    pool_max_workers: list[int | None] = []
    orig_pool = concurrent.futures.ThreadPoolExecutor

    class _SpyPool(orig_pool):  # type: ignore[misc]
        def __init__(self, max_workers: int | None = None, *args: Any, **kwargs: Any) -> None:
            pool_max_workers.append(max_workers)
            super().__init__(max_workers=max_workers, *args, **kwargs)

    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", _SpyPool)
    if hasattr(cf, "ThreadPoolExecutor"):
        monkeypatch.setattr(cf, "ThreadPoolExecutor", _SpyPool)

    # 1. Left remote only.
    res_l = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=4),
        is_remote_fn=lambda p: str(left) in str(p),
    )
    assert res_l.error is None
    assert res_l.effective_workers == 1
    assert len(res_l.rows) == 4

    # 2. Right remote only.
    res_r = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=4),
        is_remote_fn=lambda p: str(right) in str(p),
    )
    assert res_r.error is None
    assert res_r.effective_workers == 1

    # 3. Failing remote probe -> fail closed to 1 worker without crashing.
    def failing_probe(_p: Any) -> bool:
        raise RuntimeError("remote probe failed")

    res_fail = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(mode="content", max_workers=4),
        is_remote_fn=failing_probe,
    )
    assert res_fail.error is None
    assert res_fail.effective_workers == 1
    assert len(res_fail.rows) == 4

    # No multi-worker pool was ever spawned during any remote/fail-closed run.
    assert all(w is not None and w <= 1 for w in pool_max_workers), (
        f"remote run spawned multi-worker pool: {pool_max_workers}"
    )


def test_r_cmpf_015_unc_device_unc_and_padded_unc_classified_remote_single_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-015 (T-306, F-4): UNC, extended UNC, device-UNC, and padded-UNC classify remote and cap workers."""
    from folio import compare_folder as cf

    local_right = tmp_path / "local_right"
    local_right.mkdir()

    fake_dir_stat = SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o755,
        st_size=0,
        st_mtime=1000.0,
        st_dev=9,
        st_ino=99,
        st_file_attributes=0,
    )
    orig_stat = os.stat
    orig_scandir = os.scandir

    def fake_stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(path, (str, os.PathLike)):
            s = os.fspath(path)
            if "srv" in s.lower() and "share" in s.lower():
                return fake_dir_stat
        return orig_stat(path, *args, **kwargs)

    def fake_scandir(path: Any = ".") -> Any:
        if isinstance(path, (str, os.PathLike)):
            s = os.fspath(path)
            if "srv" in s.lower() and "share" in s.lower():
                return _FakeScandirCM([])
        return orig_scandir(path)

    monkeypatch.setattr(os, "stat", fake_stat)
    monkeypatch.setattr(os, "scandir", fake_scandir)

    unc_paths = (
        r"\\srv\share",
        r"\\?\UNC\srv\share",
        r"\\.\UNC\srv\share",
        r"\\.\unc\srv\share\sub",
        r"  \\srv\share",
        r" \\.\UNC\srv\share",
    )
    for unc in unc_paths:
        resolved, is_remote, err = cf._validate_root_dir(unc)
        assert err is None, f"unexpected error for {unc!r}: {err}"
        assert resolved is not None
        assert is_remote is True, f"expected remote=True for {unc!r}"

    res = cf.compare_folders(
        r"\\.\UNC\srv\share",
        local_right,
        cf.FolderCompareOptions(max_workers=4),
    )
    assert res.error is None
    assert res.effective_workers == 1


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc/mounts check")
def test_r_cmpf_015_linux_proc_mounts_and_symlinked_remote_ancestor_single_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-015 (F-4): Mocked Linux /proc/mounts remote fs and symlinked remote ancestor cap workers to 1."""
    from folio import compare_folder as cf

    smb_dir = tmp_path / "mnt_smb"
    nfs_dir = tmp_path / "mnt_nfs"
    nfs_sub = nfs_dir / "project"
    sib_dir = tmp_path / "mnt_smb_local"
    local_r = tmp_path / "local_right"
    for d in (smb_dir, nfs_sub, sib_dir, local_r):
        d.mkdir(parents=True)
        _write_bytes(d / "item.txt", b"data")

    sym_to_nfs = tmp_path / "sym_nfs_root"
    os.symlink(str(nfs_sub), str(sym_to_nfs))

    smb_real = os.path.realpath(str(smb_dir)).replace(" ", "\\040")
    nfs_real = os.path.realpath(str(nfs_dir)).replace(" ", "\\040")
    fake_mounts = "\n".join(
        [
            "/dev/sda1 / ext4 rw,relatime 0 0",
            f"//fileserver/share {smb_real} cifs rw,relatime 0 0",
            f"10.0.0.5:/export {nfs_real} nfs4 rw,relatime 0 0",
        ]
    ) + "\n"

    orig_open = builtins.open
    orig_io_open = io.open
    orig_path_open = pathlib.Path.open

    def fake_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in _PROC_MOUNTS_PATHS:
            return io.StringIO(fake_mounts)
        return orig_open(file, *args, **kwargs)

    def fake_io_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in _PROC_MOUNTS_PATHS:
            return io.StringIO(fake_mounts)
        return orig_io_open(file, *args, **kwargs)

    def fake_path_open(self: pathlib.Path, *args: Any, **kwargs: Any) -> Any:
        if os.fspath(self) in _PROC_MOUNTS_PATHS:
            return io.StringIO(fake_mounts)
        return orig_path_open(self, *args, **kwargs)

    try:
        with monkeypatch.context() as mp:
            mp.setattr(builtins, "open", fake_open)
            mp.setattr(io, "open", fake_io_open)
            mp.setattr(pathlib.Path, "open", fake_path_open)
            importlib.reload(cf)

            res_smb = cf.compare_folders(
                smb_dir, local_r, cf.FolderCompareOptions(mode="content", max_workers=4)
            )
            assert res_smb.error is None
            assert res_smb.effective_workers == 1

            res_sym = cf.compare_folders(
                sym_to_nfs, local_r, cf.FolderCompareOptions(mode="content", max_workers=4)
            )
            assert res_sym.error is None
            assert res_sym.effective_workers == 1

            # F-11: symlink followed by '..' must resolve the symlink BEFORE collapsing '..'.
            res_dotdot = cf.compare_folders(
                str(sym_to_nfs) + "/..",
                local_r,
                cf.FolderCompareOptions(mode="content", max_workers=4),
            )
            assert res_dotdot.error is None
            assert res_dotdot.effective_workers == 1

            # Prefix sibling mnt_smb_local is NOT under mnt_smb -> stays multi-worker.
            res_sib = cf.compare_folders(
                sib_dir, local_r, cf.FolderCompareOptions(mode="content", max_workers=4)
            )
            assert res_sib.error is None
            assert res_sib.effective_workers == 4
    finally:
        importlib.reload(cf)


def test_r_cmpf_015_local_roots_honor_max_workers_and_cap_at_max_workers_cap(
    tmp_path: Path,
) -> None:
    """R-CMPF-015 (F-3): Local roots preserve max_workers=4 and clamp excessive max_workers to MAX_WORKERS_CAP."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "a.txt", b"hello")
    _write_bytes(right / "a.txt", b"hello")

    res_4 = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(max_workers=4),
        is_remote_fn=lambda _p: False,
    )
    assert res_4.error is None
    assert res_4.effective_workers == 4

    res_cap = cf.compare_folders(
        left,
        right,
        cf.FolderCompareOptions(max_workers=100),
        is_remote_fn=lambda _p: False,
    )
    assert res_cap.error is None
    assert res_cap.effective_workers == cf.MAX_WORKERS_CAP == 32


# ---------------------------------------------------------------------------
# R-CMPF-016: Invalid compare option bounds rejection
# ---------------------------------------------------------------------------


def test_r_cmpf_016_invalid_mode_returns_structured_error_zero_io(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-016 (T-304, T-311, F-3): Unknown compare mode returns structured error with 0 scans."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "a.txt", b"x")
    _write_bytes(right / "a.txt", b"x")

    scans: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p=".": scans.append(str(p)))

    for bad_mode in ("bogus", "", "FAST", "deep"):
        opts = cf.FolderCompareOptions(mode=bad_mode)
        assert cf._validate_options(opts) is not None
        res = cf.compare_folders(left, right, opts)
        assert res.error is not None and len(res.error.strip()) > 0
        assert res.rows == ()
        assert res.bytes_read == 0
        assert res.counts["all"] == 0
    assert scans == []


def test_r_cmpf_016_invalid_chunk_and_edge_bytes_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-016 (T-311, F-3): Non-positive, oversized, or bool chunk_bytes/edge_bytes return structured error."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    scans: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p=".": scans.append(str(p)))

    bad_opts = [
        cf.FolderCompareOptions(chunk_bytes=0),
        cf.FolderCompareOptions(chunk_bytes=-1),
        cf.FolderCompareOptions(chunk_bytes=cf.MAX_CHUNK_BYTES + 1),
        cf.FolderCompareOptions(chunk_bytes=True),  # type: ignore[arg-type]
        cf.FolderCompareOptions(chunk_bytes=False),  # type: ignore[arg-type]
        cf.FolderCompareOptions(edge_bytes=-1),
        cf.FolderCompareOptions(edge_bytes=cf.MAX_EDGE_BYTES + 1),
        cf.FolderCompareOptions(edge_bytes=True),  # type: ignore[arg-type]
        cf.FolderCompareOptions(edge_bytes=False),  # type: ignore[arg-type]
    ]
    for opts in bad_opts:
        assert cf._validate_options(opts) is not None, f"expected invalid: {opts}"
        res = cf.compare_folders(left, right, opts)
        assert res.error is not None and len(res.error.strip()) > 0
        assert res.rows == ()
        assert res.bytes_read == 0
    assert scans == []


def test_r_cmpf_016_invalid_depth_entries_and_workers_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R-CMPF-016 (T-311, F-3): Invalid max_depth, max_entries, or max_workers return structured error."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()

    scans: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p=".": scans.append(str(p)))

    bad_opts = [
        cf.FolderCompareOptions(max_depth=-1),
        cf.FolderCompareOptions(max_depth=True),  # type: ignore[arg-type]
        cf.FolderCompareOptions(max_depth=False),  # type: ignore[arg-type]
        cf.FolderCompareOptions(max_entries=0),
        cf.FolderCompareOptions(max_entries=-5),
        cf.FolderCompareOptions(max_entries=True),  # type: ignore[arg-type]
        cf.FolderCompareOptions(max_workers=0),
        cf.FolderCompareOptions(max_workers=-2),
        cf.FolderCompareOptions(max_workers=True),  # type: ignore[arg-type]
    ]
    for opts in bad_opts:
        assert cf._validate_options(opts) is not None, f"expected invalid: {opts}"
        res = cf.compare_folders(left, right, opts)
        assert res.error is not None and len(res.error.strip()) > 0
        assert res.rows == ()
        assert res.bytes_read == 0
    assert scans == []


def test_r_cmpf_016_negative_and_non_finite_tolerances_rejected_and_valid_boundaries_accepted(
    tmp_path: Path,
) -> None:
    """R-CMPF-016 (T-311, F-3): Negative/NaN/Inf time tolerances rejected; valid boundary options accepted."""
    from folio import compare_folder as cf

    left = tmp_path / "left"
    right = tmp_path / "right"
    _write_bytes(left / "ok.txt", b"ok")
    _write_bytes(right / "ok.txt", b"ok")

    bad_opts = [
        cf.FolderCompareOptions(mtime_tolerance_s=-0.1),
        cf.FolderCompareOptions(mtime_tolerance_s=float("nan")),
        cf.FolderCompareOptions(mtime_tolerance_s=float("inf")),
        cf.FolderCompareOptions(mtime_tolerance_s=float("-inf")),
        cf.FolderCompareOptions(progress_interval_s=-1.0),
        cf.FolderCompareOptions(progress_interval_s=float("nan")),
        cf.FolderCompareOptions(progress_interval_s=float("inf")),
        cf.FolderCompareOptions(progress_interval_s=float("-inf")),
    ]
    for opts in bad_opts:
        assert cf._validate_options(opts) is not None, f"expected invalid: {opts}"
        res = cf.compare_folders(left, right, opts)
        assert res.error is not None and len(res.error.strip()) > 0
        assert res.rows == ()
        assert res.bytes_read == 0

    # Valid extreme boundary options MUST pass validation and succeed.
    boundary_opts = cf.FolderCompareOptions(
        mode="content",
        edge_bytes=0,
        chunk_bytes=1,
        mtime_tolerance_s=0.0,
        max_depth=0,
        max_entries=1,
        max_workers=1,
        progress_interval_s=0.0,
    )
    assert cf._validate_options(boundary_opts) is None
    res_ok = cf.compare_folders(left, right, boundary_opts)
    assert res_ok.error is None
    assert len(res_ok.rows) == 1
    assert res_ok.rows[0].status == "same"
