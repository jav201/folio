"""Independent core test suite for v2.1 inc-1 (local filesystem watch core).

Covers R-WATCH-001 through R-WATCH-005 against the frozen interfaces in
.dev-flow-v2.1/inc-1/interfaces.md.

Imports of folio.fs_watch are kept inside test bodies so pytest collects
cleanly before src/folio/fs_watch.py exists on base.
"""
from __future__ import annotations

import builtins
import dataclasses
import errno
import importlib
import io
import os
import pathlib
import stat
import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from folio.fs_safe import PathHealthCache
from folio.models import norm_key


_PROC_MOUNTS_PATHS = frozenset({"/proc/mounts", "/proc/self/mounts"})
_FILE_ATTRIBUTE_REPARSE_POINT = 0x0400


class _FakeDirEntry:
    """Minimal os.DirEntry stand-in enforcing follow_symlinks=False."""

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
        return SimpleNamespace(st_mode=mode, st_file_attributes=0)


class _FakeJunctionEntry(_FakeDirEntry):
    """DirEntry stand-in exposing Python 3.12+ is_junction()."""

    def __init__(self, name: str, path: str, *, junction: bool = True) -> None:
        super().__init__(name, path, is_dir=True, is_file=False, is_symlink=False)
        self._junction = junction

    def is_junction(self) -> bool:
        return self._junction


class _CountingScandir:
    """Fake os.scandir iterator counting yielded items and tracking close."""

    def __init__(
        self,
        entries: list[Any],
        *,
        on_yield: Callable[[int], None] | None = None,
    ) -> None:
        self._entries = list(entries)
        self._idx = 0
        self._on_yield = on_yield
        self.yielded_count = 0
        self.closed = False

    def __enter__(self) -> _CountingScandir:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    def __iter__(self) -> _CountingScandir:
        return self

    def __next__(self) -> Any:
        if self._idx >= len(self._entries):
            raise StopIteration
        item = self._entries[self._idx]
        self._idx += 1
        self.yielded_count += 1
        if self._on_yield is not None:
            self._on_yield(self.yielded_count)
        return item

    def close(self) -> None:
        self.closed = True


def _install_zero_io_spy(
    monkeypatch: pytest.MonkeyPatch,
    *,
    allow_proc_mounts: bool = True,
) -> dict[str, list[str]]:
    """Patch os.scandir, os.stat, and os.lstat to record and fail unexpected I/O."""
    calls: dict[str, list[str]] = {"scandir": [], "stat": [], "lstat": []}
    real_stat = os.stat
    real_lstat = os.lstat

    def spy_scandir(path: Any = ".") -> Any:
        calls["scandir"].append(str(path))
        raise AssertionError(f"Unexpected os.scandir({path!r})")

    def spy_stat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(path, (str, os.PathLike)):
            pstr = os.fspath(path)
            if allow_proc_mounts and pstr in _PROC_MOUNTS_PATHS:
                return real_stat(path, *args, **kwargs)
            # Never trip pytest's own internal cache/reporting paths on failure teardown (F-19)
            if ".pytest_cache" in pstr or "pytest-of-" in pstr or "/_pytest/" in pstr:
                return real_stat(path, *args, **kwargs)
        calls["stat"].append(str(path))
        raise AssertionError(f"Unexpected os.stat({path!r})")

    def spy_lstat(path: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(path, (str, os.PathLike)):
            pstr = os.fspath(path)
            if allow_proc_mounts and pstr in _PROC_MOUNTS_PATHS:
                return real_lstat(path, *args, **kwargs)
            if ".pytest_cache" in pstr or "pytest-of-" in pstr or "/_pytest/" in pstr:
                return real_lstat(path, *args, **kwargs)
        calls["lstat"].append(str(path))
        raise AssertionError(f"Unexpected os.lstat({path!r})")

    monkeypatch.setattr(os, "scandir", spy_scandir)
    monkeypatch.setattr(os, "stat", spy_stat)
    monkeypatch.setattr(os, "lstat", spy_lstat)
    return calls


# ---------------------------------------------------------------------------
# R-WATCH-001: Local directory snapshot capture
# ---------------------------------------------------------------------------


def test_r_watch_001_captures_mtime_count_and_sorted_direct_entries(tmp_path: Path) -> None:
    """T-202: Captures mtime_ns, entry_count, and exact sorted direct (name, kind)."""
    from folio import fs_watch

    assert fs_watch.DEFAULT_WATCH_POLL_SECONDS == 1.5
    assert fs_watch.DEFAULT_WATCH_MAX_ENTRIES == 2000
    assert fs_watch.MAX_WATCHED_DIRS == 16
    assert fs_watch.MAX_WATCH_SNAPSHOT_CACHE == fs_watch.MAX_WATCHED_DIRS * 2

    work = tmp_path / "workspace"
    work.mkdir()
    sub = work / "sub"
    sub.mkdir()
    # Nested grandchild must NOT appear in direct child entries.
    (sub / "nested_grandchild.txt").write_text("nested", encoding="utf-8")
    (work / "b_dir").mkdir()
    a_file = work / "a.txt"
    a_file.write_text("hello", encoding="utf-8")
    os.symlink(a_file, work / "lnk")

    expected_mtime = int(os.lstat(work).st_mtime_ns)
    expected_entries = tuple(
        sorted([("sub", "d"), ("b_dir", "d"), ("a.txt", "f"), ("lnk", "l")])
    )

    snap_str = fs_watch.capture_dir_snapshot(str(work))
    assert snap_str.path == str(work)
    assert snap_str.exists is True
    assert snap_str.mtime_ns == expected_mtime
    assert snap_str.entry_count == len(expected_entries)
    assert snap_str.entries == expected_entries
    assert snap_str.truncated is False
    assert all(name != "nested_grandchild.txt" for name, _ in snap_str.entries)

    # Path object input produces equivalent snapshot.
    snap_path = fs_watch.capture_dir_snapshot(work)
    assert snap_path == snap_str

    # Snapshot dataclass is frozen and uses slots per interfaces.md.
    assert hasattr(fs_watch.DirectoryWatchSnapshot, "__slots__")
    with pytest.raises(dataclasses.FrozenInstanceError):
        snap_str.entry_count = 999  # type: ignore[misc]

    # Empty local directory baseline.
    empty = tmp_path / "empty_dir"
    empty.mkdir()
    empty_snap = fs_watch.capture_dir_snapshot(str(empty))
    assert empty_snap.path == str(empty)
    assert empty_snap.exists is True
    assert empty_snap.mtime_ns == int(os.lstat(empty).st_mtime_ns)
    assert empty_snap.entry_count == 0
    assert empty_snap.entries == ()
    assert empty_snap.truncated is False


def test_r_watch_001_entries_sorted_regardless_of_scandir_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unsorted os.scandir yield order still produces deterministically sorted entries."""
    from folio import fs_watch

    work = tmp_path / "unsorted"
    work.mkdir()
    raw_specs = [
        ("z_dir", "d"),
        ("m_link", "l"),
        ("a_file.txt", "f"),
        ("b_dir", "d"),
    ]
    fake_entries = [
        _FakeDirEntry(
            name,
            str(work / name),
            is_dir=(kind == "d"),
            is_file=(kind == "f"),
            is_symlink=(kind == "l"),
        )
        for name, kind in raw_specs
    ]
    tracker = _CountingScandir(fake_entries)
    monkeypatch.setattr(os, "scandir", lambda _p: tracker)

    snap = fs_watch.capture_dir_snapshot(str(work))
    assert snap.exists is True
    assert snap.mtime_ns == int(os.lstat(work).st_mtime_ns)
    assert snap.entry_count == len(raw_specs)
    assert snap.entries == tuple(sorted(raw_specs))
    assert snap.truncated is False
    assert tracker.closed is True


def test_r_watch_001_symlinks_and_broken_symlinks_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Symlinks to dirs/files and broken symlinks classify as 'l' without following."""
    from folio import fs_watch

    external_dir = tmp_path / "external_target_dir"
    external_dir.mkdir()
    (external_dir / "secret.txt").write_text("do not traverse", encoding="utf-8")
    external_file = tmp_path / "external_target_file.txt"
    external_file.write_text("target", encoding="utf-8")

    work = tmp_path / "links_dir"
    work.mkdir()
    os.symlink(external_dir, work / "dir_link")
    os.symlink(external_file, work / "file_link")
    os.symlink(tmp_path / "does_not_exist_target", work / "broken_link")

    snap = fs_watch.capture_dir_snapshot(str(work))
    expected_entries = tuple(
        sorted([("dir_link", "l"), ("file_link", "l"), ("broken_link", "l")])
    )
    assert snap.exists is True
    assert snap.mtime_ns == int(os.lstat(work).st_mtime_ns)
    assert snap.entry_count == len(expected_entries)
    assert snap.entries == expected_entries
    assert snap.truncated is False

    # Calling capture_dir_snapshot directly on a symlink-to-directory must NOT follow it.
    scandir_calls: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p: scandir_calls.append(str(p)))
    link_snap = fs_watch.capture_dir_snapshot(str(work / "dir_link"))
    assert link_snap.exists is False
    assert link_snap.mtime_ns is None
    assert link_snap.entry_count == 0
    assert link_snap.entries == ()
    assert link_snap.truncated is False
    assert scandir_calls == []


def test_r_watch_001_ntfs_junction_and_reparse_point_not_followed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-6: NTFS junctions (is_junction or FILE_ATTRIBUTE_REPARSE_POINT) are never followed."""
    from folio import fs_watch

    work = tmp_path / "ntfs_sim"
    work.mkdir()

    junc_method_entry = _FakeJunctionEntry("junc_method", str(work / "junc_method"), junction=True)
    reparse_path = str(work / "junc_reparse")
    reparse_stat = SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o755,
        st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT,
    )
    reparse_entry = _FakeDirEntry(
        "junc_reparse",
        reparse_path,
        is_dir=True,
        is_file=False,
        is_symlink=False,
        stat_result=reparse_stat,
    )
    normal_dir_entry = _FakeDirEntry(
        "real_sub", str(work / "real_sub"), is_dir=True, is_file=False, is_symlink=False
    )

    real_lstat = os.lstat

    def fake_lstat(p: Any, *args: Any, **kwargs: Any) -> Any:
        if str(p) == reparse_path:
            return reparse_stat
        return real_lstat(p, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fake_lstat)
    monkeypatch.setattr(
        os,
        "scandir",
        lambda _p: _CountingScandir([junc_method_entry, reparse_entry, normal_dir_entry]),
    )

    snap = fs_watch.capture_dir_snapshot(str(work))
    expected_entries = tuple(
        sorted([("junc_method", "l"), ("junc_reparse", "l"), ("real_sub", "d")])
    )
    assert snap.exists is True
    assert snap.entry_count == len(expected_entries)
    assert snap.entries == expected_entries

    # Target directory itself carrying FILE_ATTRIBUTE_REPARSE_POINT returns empty snapshot with 0 scans.
    target_junc = tmp_path / "target_junction"
    target_junc.mkdir()
    target_junc_str = str(target_junc)
    scandir_calls: list[str] = []

    target_junc_norm = os.path.normcase(os.path.normpath(target_junc_str))

    def fake_lstat_target(p: Any, *args: Any, **kwargs: Any) -> Any:
        raw_p = str(p)
        if raw_p.startswith("\\\\?\\"):
            raw_p = raw_p[4:]
        if os.path.normcase(os.path.normpath(raw_p)) == target_junc_norm:
            return SimpleNamespace(
                st_mode=stat.S_IFDIR | 0o755,
                st_mtime_ns=123456789,
                st_file_attributes=_FILE_ATTRIBUTE_REPARSE_POINT,
            )
        return real_lstat(p, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fake_lstat_target)
    monkeypatch.setattr(os, "scandir", lambda p: scandir_calls.append(str(p)))

    junc_snap = fs_watch.capture_dir_snapshot(target_junc_str)
    assert junc_snap.exists is False
    assert junc_snap.mtime_ns is None
    assert junc_snap.entry_count == 0
    assert junc_snap.entries == ()
    assert junc_snap.truncated is False
    assert scandir_calls == []


# ---------------------------------------------------------------------------
# R-WATCH-002: Hostile, missing, and inaccessible path rejection in watcher
# ---------------------------------------------------------------------------


def test_r_watch_002_empty_and_whitespace_paths_return_empty_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-201: Empty and whitespace-only paths return False and empty snapshot with 0 I/O."""
    from folio import fs_watch

    calls = _install_zero_io_spy(monkeypatch)
    for bad in ("", "   ", "\t\n "):
        assert fs_watch.is_watchable_local_dir(bad) is False
        snap = fs_watch.capture_dir_snapshot(bad)
        assert snap == fs_watch.DirectoryWatchSnapshot(
            path="",
            exists=False,
            mtime_ns=None,
            entry_count=0,
            entries=(),
            truncated=False,
        )
    assert calls == {"scandir": [], "stat": [], "lstat": []}


def test_r_watch_002_nul_character_path_returns_empty_snapshot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-201: NUL-containing paths return False and empty snapshot without ValueError."""
    from folio import fs_watch

    calls = _install_zero_io_spy(monkeypatch)
    for bad in ("/tmp\x00x", "bad\x00dir", "\x00"):
        assert fs_watch.is_watchable_local_dir(bad) is False
        snap = fs_watch.capture_dir_snapshot(bad)
        assert snap == fs_watch.DirectoryWatchSnapshot(
            path="",
            exists=False,
            mtime_ns=None,
            entry_count=0,
            entries=(),
            truncated=False,
        )
    assert calls == {"scandir": [], "stat": [], "lstat": []}


def test_r_watch_002_missing_path_returns_empty_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-202: Missing local path returns empty snapshot without FileNotFoundError or scandir."""
    from folio import fs_watch

    missing = tmp_path / "does_not_exist_dir"
    scandir_calls: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p: scandir_calls.append(str(p)))

    snap = fs_watch.capture_dir_snapshot(str(missing))
    assert snap.exists is False
    assert snap.mtime_ns is None
    assert snap.entry_count == 0
    assert snap.entries == ()
    assert snap.truncated is False
    assert scandir_calls == []


def test_r_watch_002_regular_file_non_dir_returns_empty_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regular file path returns empty snapshot without NotADirectoryError or scandir."""
    from folio import fs_watch

    plain_file = tmp_path / "plain.txt"
    plain_file.write_text("not a directory", encoding="utf-8")

    scandir_calls: list[str] = []
    monkeypatch.setattr(os, "scandir", lambda p: scandir_calls.append(str(p)))

    snap = fs_watch.capture_dir_snapshot(str(plain_file))
    assert snap.exists is False
    assert snap.mtime_ns is None
    assert snap.entry_count == 0
    assert snap.entries == ()
    assert snap.truncated is False
    assert scandir_calls == []


def test_r_watch_002_permission_and_os_errors_return_empty_and_update_health_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-6 & negative control: scandir/lstat PermissionError and OSError never propagate and write health_cache."""
    from folio import fs_watch

    denied_dir = tmp_path / "denied_dir"
    denied_dir.mkdir()
    offline_dir = tmp_path / "offline_dir"
    offline_dir.mkdir()
    lstat_err_dir = tmp_path / "lstat_err_dir"
    lstat_err_dir.mkdir()

    cache = PathHealthCache(ttl_seconds=60.0)

    def raise_permission(_p: Any) -> Any:
        raise PermissionError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(os, "scandir", raise_permission)
    snap_denied = fs_watch.capture_dir_snapshot(str(denied_dir), health_cache=cache)
    assert snap_denied.exists is False
    assert snap_denied.mtime_ns is None
    assert snap_denied.entry_count == 0
    assert snap_denied.entries == ()
    assert snap_denied.truncated is False
    assert cache.get(str(denied_dir)) == "denied"
    assert fs_watch.is_watchable_local_dir(str(denied_dir), health_cache=cache) is False

    def raise_io_error(_p: Any) -> Any:
        raise OSError(errno.EIO, "Input/output error")

    monkeypatch.setattr(os, "scandir", raise_io_error)
    snap_offline = fs_watch.capture_dir_snapshot(str(offline_dir), health_cache=cache)
    assert snap_offline.exists is False
    assert snap_offline.mtime_ns is None
    assert snap_offline.entry_count == 0
    assert snap_offline.entries == ()
    assert snap_offline.truncated is False
    assert cache.get(str(offline_dir)) == "offline"
    assert fs_watch.is_watchable_local_dir(str(offline_dir), health_cache=cache) is False

    # Also verify os.lstat raising PermissionError / OSError returns empty snapshot safely.
    real_lstat = os.lstat

    for exc in (PermissionError(errno.EACCES, "denied"), OSError(errno.EIO, "io")):
        def raise_lstat(p: Any, *args: Any, _exc: Exception = exc, **kwargs: Any) -> Any:
            if str(p) == str(lstat_err_dir):
                raise _exc
            return real_lstat(p, *args, **kwargs)

        monkeypatch.setattr(os, "lstat", raise_lstat)
        snap_lstat = fs_watch.capture_dir_snapshot(str(lstat_err_dir))
        assert snap_lstat.exists is False
        assert snap_lstat.mtime_ns is None
        assert snap_lstat.entry_count == 0
        assert snap_lstat.entries == ()
        assert snap_lstat.truncated is False


def test_r_watch_002_per_child_os_error_falls_back_without_aborting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-6: Per-child PermissionError/OSError falls back to kind 'o' without aborting snapshot."""
    from folio import fs_watch

    work = tmp_path / "partial_child_err"
    work.mkdir()
    entries = [
        _FakeDirEntry("good_file.txt", str(work / "good_file.txt"), is_file=True),
        _FakeDirEntry(
            "vanished_child",
            str(work / "vanished_child"),
            error=FileNotFoundError(errno.ENOENT, "vanished"),
        ),
        _FakeDirEntry(
            "locked_child",
            str(work / "locked_child"),
            error=PermissionError(errno.EACCES, "denied"),
        ),
        _FakeDirEntry("good_dir", str(work / "good_dir"), is_dir=True),
    ]
    tracker = _CountingScandir(entries)
    monkeypatch.setattr(os, "scandir", lambda _p: tracker)

    snap = fs_watch.capture_dir_snapshot(str(work))
    expected_entries = tuple(
        sorted(
            [
                ("good_dir", "d"),
                ("good_file.txt", "f"),
                ("locked_child", "o"),
                ("vanished_child", "o"),
            ]
        )
    )
    assert snap.exists is True
    assert snap.mtime_ns == int(os.lstat(work).st_mtime_ns)
    assert snap.entry_count == len(expected_entries)
    assert snap.entries == expected_entries
    assert snap.truncated is False
    assert tracker.closed is True


# ---------------------------------------------------------------------------
# R-WATCH-003: Remote and network share exclusion from background polling
# ---------------------------------------------------------------------------


def test_r_watch_003_unc_and_device_unc_excluded_with_zero_scans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T-201 & F-6: UNC, device-UNC, and leading-whitespace UNC paths excluded with 0 I/O."""
    from folio import fs_watch

    calls = _install_zero_io_spy(monkeypatch)
    remote_paths = (
        r"\\srv\share",
        r"\\srv\share\nested",
        r"\\?\UNC\srv\share",
        r"\\.\UNC\srv\share",
        r"\\.\unc\srv\share\proj",
        r"  \\srv\share",
        r" \\.\UNC\srv\share",
        "//srv/share",
    )
    for remote in remote_paths:
        assert fs_watch.is_watchable_local_dir(remote) is False, f"expected remote: {remote!r}"
        snap = fs_watch.capture_dir_snapshot(remote)
        assert snap == fs_watch.DirectoryWatchSnapshot(
            path=remote,
            exists=False,
            mtime_ns=None,
            entry_count=0,
            entries=(),
            truncated=False,
        )

    assert calls == {"scandir": [], "stat": [], "lstat": []}


def test_r_watch_003_custom_is_remote_fn_excluded_with_zero_scans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Custom is_remote_fn=True excludes even existing local dirs with 0 I/O."""
    from folio import fs_watch

    local_dir = tmp_path / "treated_remote"
    local_dir.mkdir()
    (local_dir / "item.txt").write_text("hi", encoding="utf-8")

    # Control: is_remote_fn=False allows normal snapshot.
    control_snap = fs_watch.capture_dir_snapshot(
        str(local_dir), is_remote_fn=lambda _p: False
    )
    assert control_snap.exists is True
    assert control_snap.entries == (("item.txt", "f"),)

    # Now arm zero-I/O spy and verify is_remote_fn=True never touches the filesystem.
    calls = _install_zero_io_spy(monkeypatch)
    assert fs_watch.is_watchable_local_dir(str(local_dir), is_remote_fn=lambda _p: True) is False
    snap = fs_watch.capture_dir_snapshot(str(local_dir), is_remote_fn=lambda _p: True)
    assert snap == fs_watch.DirectoryWatchSnapshot(
        path=str(local_dir),
        exists=False,
        mtime_ns=None,
        entry_count=0,
        entries=(),
        truncated=False,
    )
    many = fs_watch.capture_many_snapshots([str(local_dir)], is_remote_fn=lambda _p: True)
    assert many == {}
    assert calls == {"scandir": [], "stat": [], "lstat": []}


def test_r_watch_003_health_cache_denied_and_offline_excluded_with_zero_scans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-201: Paths cached as denied or offline in PathHealthCache excluded with 0 I/O."""
    from folio import fs_watch

    denied_dir = tmp_path / "cached_denied"
    denied_dir.mkdir()
    offline_dir = tmp_path / "cached_offline"
    offline_dir.mkdir()
    ok_dir = tmp_path / "cached_ok"
    ok_dir.mkdir()
    (ok_dir / "ok.txt").write_text("ok", encoding="utf-8")

    cache = PathHealthCache(ttl_seconds=60.0)
    cache.set(str(denied_dir), "denied")
    cache.set(str(offline_dir), "offline")
    cache.set(str(ok_dir), "ok")

    # Control: cached "ok" dir is watchable and snapshotted normally.
    assert fs_watch.is_watchable_local_dir(str(ok_dir), health_cache=cache) is True
    ok_snap = fs_watch.capture_dir_snapshot(str(ok_dir), health_cache=cache)
    assert ok_snap.exists is True
    assert ok_snap.entries == (("ok.txt", "f"),)

    # Zero-I/O check for denied and offline cached dirs.
    calls = _install_zero_io_spy(monkeypatch)
    for unhealthy in (str(denied_dir), str(offline_dir)):
        assert fs_watch.is_watchable_local_dir(unhealthy, health_cache=cache) is False
        snap = fs_watch.capture_dir_snapshot(unhealthy, health_cache=cache)
        assert snap == fs_watch.DirectoryWatchSnapshot(
            path=unhealthy,
            exists=False,
            mtime_ns=None,
            entry_count=0,
            entries=(),
            truncated=False,
        )
    many = fs_watch.capture_many_snapshots(
        [str(denied_dir), str(offline_dir)], health_cache=cache
    )
    assert many == {}
    assert calls == {"scandir": [], "stat": [], "lstat": []}


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux /proc/mounts check")
def test_r_watch_003_posix_remote_mounts_excluded_with_zero_scans(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-6: Synthetic /proc/mounts remote fs types exclude mounts and descendants with 0 target I/O."""
    from folio import fs_watch

    fake_mounts = "\n".join(
        [
            "/dev/sda1 / ext4 rw,relatime 0 0",
            "tmpfs /tmp tmpfs rw,nosuid,nodev 0 0",
            "//fileserver/share /mnt/corp_smb cifs rw,relatime 0 0",
            "10.0.0.5:/export /mnt/lab_nfs nfs4 rw,relatime 0 0",
            "user@remote:/data /mnt/dev_ssh fuse.sshfs rw,nosuid,nodev 0 0",
            "gvfsd-fuse /run/user/1000/gvfs fuse.gvfsd-fuse rw,nosuid,nodev 0 0",
            "plan9 /mnt/vm_9p 9p rw 0 0",
            "systemd-1 /mnt/auto_dir autofs rw 0 0",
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

            # Reload fs_watch so any module-level /proc/mounts cache reads fake_mounts.
            importlib.reload(fs_watch)

            # Install zero-I/O spy AFTER reload so import stat calls are not counted.
            calls = _install_zero_io_spy(mp, allow_proc_mounts=True)

            remote_cases = (
                "/mnt/corp_smb",
                "/mnt/corp_smb/sub/project",
                "/mnt/lab_nfs/data",
                "/mnt/dev_ssh/repo",
                "/run/user/1000/gvfs/smb-share:server=nas",
                "/mnt/vm_9p/workspace",
                "/mnt/auto_dir/sub",
            )
            for p in remote_cases:
                assert fs_watch.is_watchable_local_dir(p) is False, f"expected remote mount: {p}"
                snap = fs_watch.capture_dir_snapshot(p)
                assert snap == fs_watch.DirectoryWatchSnapshot(
                    path=p,
                    exists=False,
                    mtime_ns=None,
                    entry_count=0,
                    entries=(),
                    truncated=False,
                )

            # Boundary control: prefix-sibling directory and local /tmp path remain watchable.
            assert fs_watch.is_watchable_local_dir("/mnt/corp_smb_local") is True
            assert fs_watch.is_watchable_local_dir("/tmp/local_watch_dir") is True
            assert calls == {"scandir": [], "stat": [], "lstat": []}
    finally:
        # Restore unpatched module cache state for subsequent tests.
        importlib.reload(fs_watch)


# ---------------------------------------------------------------------------
# R-WATCH-004: Bounded entry cap on large local directories
# ---------------------------------------------------------------------------


def test_r_watch_004_over_cap_dir_truncates_and_retains_mtime(tmp_path: Path) -> None:
    """T-202: Directory exceeding max_entries truncates at cap, retains mtime_ns, handles boundaries."""
    from folio import fs_watch

    big = tmp_path / "many_files"
    big.mkdir()
    for i in range(12):
        (big / f"f{i:02d}.txt").write_text(str(i), encoding="utf-8")
    expected_mtime = int(os.lstat(big).st_mtime_ns)

    snap_over = fs_watch.capture_dir_snapshot(str(big), max_entries=5)
    assert snap_over.exists is True
    assert snap_over.truncated is True
    assert snap_over.entry_count == 5
    assert len(snap_over.entries) == 5
    assert snap_over.entries == tuple(sorted(snap_over.entries))
    assert snap_over.mtime_ns == expected_mtime

    # Exact boundary: 5 files with max_entries=5 is NOT truncated.
    exact = tmp_path / "exact_five"
    exact.mkdir()
    for i in range(5):
        (exact / f"e{i}.txt").write_text(str(i), encoding="utf-8")
    snap_exact = fs_watch.capture_dir_snapshot(str(exact), max_entries=5)
    assert snap_exact.exists is True
    assert snap_exact.truncated is False
    assert snap_exact.entry_count == 5
    assert len(snap_exact.entries) == 5
    assert snap_exact.mtime_ns == int(os.lstat(exact).st_mtime_ns)

    # Non-positive max_entries clamps to cap = max(1, int(max_entries)) == 1.
    snap_clamped = fs_watch.capture_dir_snapshot(str(exact), max_entries=0)
    assert snap_clamped.exists is True
    assert snap_clamped.truncated is True
    assert snap_clamped.entry_count == 1
    assert len(snap_clamped.entries) == 1
    assert snap_clamped.mtime_ns == int(os.lstat(exact).st_mtime_ns)


def test_r_watch_004_iterator_stops_early_at_cap_and_closes_handle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Negative control: os.scandir iterator stops immediately past cap instead of draining and slicing."""
    from folio import fs_watch

    big = tmp_path / "huge_virtual"
    big.mkdir()
    expected_mtime = int(os.lstat(big).st_mtime_ns)

    total_synthetic = 500
    cap = 5
    fake_entries = [
        _FakeDirEntry(f"entry_{i:04d}.txt", str(big / f"entry_{i:04d}.txt"), is_file=True)
        for i in range(total_synthetic)
    ]
    tracker = _CountingScandir(fake_entries)
    monkeypatch.setattr(os, "scandir", lambda _p: tracker)

    snap = fs_watch.capture_dir_snapshot(str(big), max_entries=cap)
    assert snap.exists is True
    assert snap.truncated is True
    assert snap.entry_count == cap
    assert len(snap.entries) == cap
    assert snap.mtime_ns == expected_mtime
    assert tracker.closed is True
    # Must stop after observing at most one extra entry beyond cap (never draining all 500).
    assert tracker.yielded_count <= cap + 1
    assert tracker.yielded_count < total_synthetic


# ---------------------------------------------------------------------------
# R-WATCH-005: Directory change detection comparison & multi-dir snapshots
# ---------------------------------------------------------------------------


def test_r_watch_005_added_and_removed_child_detected(tmp_path: Path) -> None:
    """T-204 & negative control: Creating a subfolder or removing a child reports the watched dir."""
    from folio import fs_watch

    watched = tmp_path / "watched_add_rem"
    watched.mkdir()
    seed = watched / "seed.txt"
    seed.write_text("seed", encoding="utf-8")

    prev = fs_watch.capture_many_snapshots([str(watched)])

    # Added subfolder (direct killer for negative control).
    (watched / "new_subfolder").mkdir()
    after_add = fs_watch.capture_many_snapshots([str(watched)])
    assert fs_watch.detect_changed_dirs(prev, after_add) == (str(watched),)

    # Removed file.
    seed.unlink()
    after_rem = fs_watch.capture_many_snapshots([str(watched)])
    assert fs_watch.detect_changed_dirs(after_add, after_rem) == (str(watched),)


def test_r_watch_005_renamed_child_detected_even_with_equal_mtime(tmp_path: Path) -> None:
    """T-204: Renaming a child is detected on disk and even when mtime_ns and entry_count match."""
    from folio import fs_watch

    watched = tmp_path / "watched_rename"
    watched.mkdir()
    old_file = watched / "old_name.txt"
    old_file.write_text("payload", encoding="utf-8")

    prev = fs_watch.capture_many_snapshots([str(watched)])
    old_file.rename(watched / "new_name.txt")
    curr = fs_watch.capture_many_snapshots([str(watched)])
    assert fs_watch.detect_changed_dirs(prev, curr) == (str(watched),)

    # Equal mtime_ns & entry_count check proves entry names themselves trigger detection.
    key = norm_key(str(watched))
    snap_before = fs_watch.DirectoryWatchSnapshot(
        path=str(watched),
        exists=True,
        mtime_ns=1_700_000_000_000_000_000,
        entry_count=1,
        entries=(("old_name.txt", "f"),),
        truncated=False,
    )
    snap_after = fs_watch.DirectoryWatchSnapshot(
        path=str(watched),
        exists=True,
        mtime_ns=1_700_000_000_000_000_000,
        entry_count=1,
        entries=(("new_name.txt", "f"),),
        truncated=False,
    )
    assert fs_watch.detect_changed_dirs({key: snap_before}, {key: snap_after}) == (str(watched),)


def test_r_watch_005_kind_changed_child_detected_even_with_equal_mtime(tmp_path: Path) -> None:
    """T-204: Child changing kind ('f' -> 'd') is detected on disk and with equal mtime_ns."""
    from folio import fs_watch

    watched = tmp_path / "watched_kind"
    watched.mkdir()
    item = watched / "item"
    item.write_text("was a file", encoding="utf-8")

    prev = fs_watch.capture_many_snapshots([str(watched)])
    item.unlink()
    item.mkdir()
    curr = fs_watch.capture_many_snapshots([str(watched)])
    assert fs_watch.detect_changed_dirs(prev, curr) == (str(watched),)

    # Equal mtime_ns, name, and entry_count check proves kind alone triggers detection.
    key = norm_key(str(watched))
    snap_file = fs_watch.DirectoryWatchSnapshot(
        path=str(watched),
        exists=True,
        mtime_ns=1_700_000_000_000_000_000,
        entry_count=1,
        entries=(("item", "f"),),
        truncated=False,
    )
    snap_dir = fs_watch.DirectoryWatchSnapshot(
        path=str(watched),
        exists=True,
        mtime_ns=1_700_000_000_000_000_000,
        entry_count=1,
        entries=(("item", "d"),),
        truncated=False,
    )
    assert fs_watch.detect_changed_dirs({key: snap_file}, {key: snap_dir}) == (str(watched),)


def test_r_watch_005_existence_mtime_and_truncation_changes_detected(tmp_path: Path) -> None:
    """Existence flip, mtime_ns-only change, and truncated flip are detected and sorted."""
    from folio import fs_watch

    ephemeral = tmp_path / "ephemeral"
    ephemeral.mkdir()
    key_eph = norm_key(str(ephemeral))

    # Existence flip True -> False -> True on real filesystem.
    prev = fs_watch.capture_many_snapshots([str(ephemeral)])
    assert prev[key_eph].exists is True

    ephemeral.rmdir()
    gone = fs_watch.capture_many_snapshots([str(ephemeral)])
    assert gone[key_eph].exists is False
    assert fs_watch.detect_changed_dirs(prev, gone) == (gone[key_eph].path,)

    ephemeral.mkdir()
    back = fs_watch.capture_many_snapshots([str(ephemeral)])
    assert back[key_eph].exists is True
    assert fs_watch.detect_changed_dirs(gone, back) == (str(ephemeral),)

    # mtime_ns-only change, truncated flip, and deterministic sorted multi-dir output.
    path_z = str(tmp_path / "z_dir")
    path_a = str(tmp_path / "a_dir")
    path_m = str(tmp_path / "m_dir")
    key_z, key_a, key_m = norm_key(path_z), norm_key(path_a), norm_key(path_m)

    prev_map = {
        key_z: fs_watch.DirectoryWatchSnapshot(
            path=path_z, exists=True, mtime_ns=100, entry_count=1, entries=(("x", "f"),), truncated=False
        ),
        key_m: fs_watch.DirectoryWatchSnapshot(
            path=path_m, exists=True, mtime_ns=200, entry_count=1, entries=(("y", "f"),), truncated=False
        ),
        key_a: fs_watch.DirectoryWatchSnapshot(
            path=path_a, exists=True, mtime_ns=300, entry_count=1, entries=(("z", "f"),), truncated=False
        ),
    }
    curr_map = {
        key_z: fs_watch.DirectoryWatchSnapshot(
            path=path_z, exists=True, mtime_ns=101, entry_count=1, entries=(("x", "f"),), truncated=False
        ),
        key_m: fs_watch.DirectoryWatchSnapshot(
            path=path_m, exists=True, mtime_ns=200, entry_count=1, entries=(("y", "f"),), truncated=False
        ),
        key_a: fs_watch.DirectoryWatchSnapshot(
            path=path_a, exists=True, mtime_ns=300, entry_count=1, entries=(("z", "f"),), truncated=True
        ),
    }
    assert fs_watch.detect_changed_dirs(prev_map, curr_map) == tuple(sorted([path_a, path_z]))


def test_r_watch_005_identical_path_spelling_and_newly_navigated_return_empty(
    tmp_path: Path,
) -> None:
    """T-204 & F-6: Unchanged, path-spelling-only differences, and unseeded/dropped dirs return ()."""
    from folio import fs_watch

    watched = tmp_path / "stable"
    watched.mkdir()
    (watched / "stay.txt").write_text("unchanged", encoding="utf-8")

    snap1 = fs_watch.capture_many_snapshots([str(watched)])
    snap2 = fs_watch.capture_many_snapshots([str(watched)])
    assert fs_watch.detect_changed_dirs(snap1, snap2) == ()

    # F-6: Same norm_key with different path spelling (/tmp/a vs /tmp/a/) produces NO false diff.
    path_plain = str(watched)
    path_slash = str(watched) + os.sep
    key = norm_key(path_plain)
    s_plain = fs_watch.DirectoryWatchSnapshot(
        path=path_plain,
        exists=True,
        mtime_ns=500,
        entry_count=1,
        entries=(("stay.txt", "f"),),
        truncated=False,
    )
    s_slash = fs_watch.DirectoryWatchSnapshot(
        path=path_slash,
        exists=True,
        mtime_ns=500,
        entry_count=1,
        entries=(("stay.txt", "f"),),
        truncated=False,
    )
    assert fs_watch.detect_changed_dirs({key: s_plain}, {key: s_slash}) == ()

    # When a real change occurs alongside a spelling difference, current[key].path is returned.
    s_slash_changed = fs_watch.DirectoryWatchSnapshot(
        path=path_slash,
        exists=True,
        mtime_ns=501,
        entry_count=1,
        entries=(("stay.txt", "f"),),
        truncated=False,
    )
    assert fs_watch.detect_changed_dirs({key: s_plain}, {key: s_slash_changed}) == (path_slash,)

    # Newly navigated dir (only in current) and dropped dir (only in previous) return ().
    new_dir = tmp_path / "newly_navigated"
    new_dir.mkdir()
    old_dir = tmp_path / "dropped_dir"
    old_dir.mkdir()
    prev_only = fs_watch.capture_many_snapshots([str(old_dir)])
    curr_only = fs_watch.capture_many_snapshots([str(new_dir)])
    assert fs_watch.detect_changed_dirs(prev_only, curr_only) == ()


def test_r_watch_005_capture_many_dedup_max_dirs_and_cancel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """T-203 & F-6: capture_many_snapshots dedups, skips bad/remote paths, enforces max_dirs and cancel_event."""
    from folio import fs_watch, models

    dirs = []
    for i in range(4):
        d = tmp_path / f"dir_{i}"
        d.mkdir()
        (d / f"file_{i}.txt").write_text(str(i), encoding="utf-8")
        dirs.append(d)

    real_scandir = os.scandir
    scanned: list[str] = []

    def tracking_scandir(p: Any = ".") -> Any:
        scanned.append(str(p))
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", tracking_scandir)

    # Dedup repeated and trailing-slash forms + skip invalid and remote UNC paths.
    dedup_res = fs_watch.capture_many_snapshots(
        [
            str(dirs[0]),
            str(dirs[0]) + os.sep,
            str(dirs[0]),
            "",
            "   ",
            r"\\srv\share",
            r"\\.\UNC\srv\share",
            str(dirs[1]),
        ]
    )
    assert set(dedup_res.keys()) == {norm_key(str(dirs[0])), norm_key(str(dirs[1]))}
    assert len(scanned) == 2

    # max_dirs cap limits scanned directories in priority order.
    scanned.clear()
    capped = fs_watch.capture_many_snapshots([str(d) for d in dirs], max_dirs=2)
    assert set(capped.keys()) == {norm_key(str(dirs[0])), norm_key(str(dirs[1]))}
    assert len(scanned) == 2

    # max_dirs <= 0 clamps to 1.
    scanned.clear()
    clamped = fs_watch.capture_many_snapshots([str(d) for d in dirs], max_dirs=0)
    assert set(clamped.keys()) == {norm_key(str(dirs[0]))}
    assert len(scanned) == 1

    # Pre-set cancel_event performs 0 scans and returns {}.
    scanned.clear()
    pre_cancel = threading.Event()
    pre_cancel.set()
    assert fs_watch.capture_many_snapshots([str(d) for d in dirs], cancel_event=pre_cancel) == {}
    assert scanned == []

    # Mid-loop cancel_event stops scanning remaining directories early.
    scanned.clear()
    mid_cancel = threading.Event()

    def cancel_after_first(p: Any = ".") -> Any:
        scanned.append(str(p))
        mid_cancel.set()
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", cancel_after_first)
    partial = fs_watch.capture_many_snapshots([str(d) for d in dirs], cancel_event=mid_cancel)
    assert set(partial.keys()) == {norm_key(str(dirs[0]))}
    assert len(scanned) == 1

    # F-6: Guarded norm_key skips a path whose norm_key raises ValueError without aborting siblings.
    monkeypatch.setattr(os, "scandir", real_scandir)
    real_norm_key = models.norm_key
    sentinel_bad = str(tmp_path / "bad_norm_key_sentinel")

    def flaky_norm_key(p: str) -> str:
        if p == sentinel_bad:
            raise ValueError("simulated norm_key error")
        return real_norm_key(p)

    monkeypatch.setattr(models, "norm_key", flaky_norm_key)
    if hasattr(fs_watch, "norm_key"):
        monkeypatch.setattr(fs_watch, "norm_key", flaky_norm_key)

    res = fs_watch.capture_many_snapshots([sentinel_bad, str(dirs[0])])
    assert set(res.keys()) == {real_norm_key(str(dirs[0]))}
    assert res[real_norm_key(str(dirs[0]))].exists is True



# ---------------------------------------------------------------------------
# E5 Regression Tests — F-14 (POSIX child lstat) and F-16 (symlink ancestor)
# ---------------------------------------------------------------------------


def test_r_watch_003_posix_child_dir_skips_lstat_on_real_direntry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-14: On POSIX, real os.DirEntry child directories must not invoke de.stat()."""
    if os.name == "nt":
        pytest.skip("POSIX-only DirEntry.stat avoidance check")
    from folio import fs_watch

    parent = tmp_path / "mnt_parent"
    child_local = parent / "local_dir"
    child_remote = parent / "corp_smb"
    child_local.mkdir(parents=True)
    child_remote.mkdir(parents=True)

    # Patch _is_reparse_point to fail if called for real POSIX DirEntry children.
    reparse_calls: list[object] = []
    real_reparse = fs_watch._is_reparse_point

    def spy_reparse(st_obj: object) -> bool:
        reparse_calls.append(st_obj)
        return real_reparse(st_obj)

    monkeypatch.setattr(fs_watch, "_is_reparse_point", spy_reparse)
    snap = fs_watch.capture_dir_snapshot(str(parent))
    assert snap.exists is True
    assert snap.entries == (("corp_smb", "d"), ("local_dir", "d"))
    # Only the target directory itself (1 call) should be checked for reparse point; 0 for POSIX child entries.
    assert len(reparse_calls) == 1, f"Expected 1 target reparse check (0 child stat calls), got {len(reparse_calls)}"


def test_r_watch_003_symlink_ancestor_to_linux_remote_mount_excluded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-16: Symlink ancestor resolving into a Linux remote mount is excluded before scanning."""
    if not sys.platform.startswith("linux"):
        pytest.skip("Linux /proc/mounts symlink-ancestor check")
    from folio import fs_watch

    remote_mount = tmp_path / "mnt_corp_smb"
    remote_sub = remote_mount / "sub"
    remote_sub.mkdir(parents=True)
    (remote_sub / "secret.txt").write_text("remote", encoding="utf-8")

    local_link = tmp_path / "local_link_to_smb"
    os.symlink(str(remote_mount), str(local_link))
    via_link = local_link / "sub"

    mounts_file = tmp_path / "fake_proc_mounts"
    mounts_file.write_text(f"//corp/share {remote_mount} cifs rw 0 0\n", encoding="utf-8")
    monkeypatch.setattr(fs_watch, "_PROC_MOUNTS_PATH", str(mounts_file))
    fs_watch._clear_linux_remote_mounts_cache()

    scandir_calls: list[str] = []
    real_scandir = os.scandir

    def spy_scandir(path: Any = ".") -> Any:
        scandir_calls.append(str(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", spy_scandir)
    snap = fs_watch.capture_dir_snapshot(str(via_link))
    assert snap.exists is False
    assert snap.entries == ()
    assert scandir_calls == [], f"Must not scan through symlink ancestor to remote mount; scanned {scandir_calls}"
