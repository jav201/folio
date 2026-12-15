"""Pure-stdlib local directory snapshot and change detection for background watching.

This module intentionally has zero UI/Textual/Rich imports so background threads
and unit tests can snapshot local directories safely without touching remote
network shares or following symbolic links / NTFS junctions.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
from typing import Callable, Mapping, Sequence

from folio.fs_safe import (
    FILE_ATTRIBUTE_REPARSE_POINT,
    PathHealthCache,
    _classify_access_error,
    is_denied_error,
    is_link_reparse_stat,
    is_network_path,
    is_valid_path_input,
    safe_stat,
    strip_local_extended_prefix,
    to_native_path,
)
from folio.models import norm_key

DEFAULT_WATCH_POLL_SECONDS: float = 1.5
DEFAULT_WATCH_MAX_ENTRIES: int = 2000
MAX_WATCHED_DIRS: int = 16
MAX_WATCH_SNAPSHOT_CACHE: int = MAX_WATCHED_DIRS * 2

_FILE_ATTRIBUTE_REPARSE_POINT: int = FILE_ATTRIBUTE_REPARSE_POINT

_LINUX_REMOTE_FS_TYPES: frozenset[str] = frozenset(
    {
        "cifs",
        "smb3",
        "smbfs",
        "nfs",
        "nfs4",
        "sshfs",
        "fuse.sshfs",
        "fuse.gvfsd-fuse",
        "davfs",
        "afpfs",
        "autofs",
        "9p",
    }
)

_OCTAL_ESCAPE_RE = re.compile(r"\\([0-7]{3})")

_REAL_OPEN = open
_PROC_MOUNTS_PATH: str = "/proc/mounts"
_PROC_MOUNTS_CACHE_TTL: float = 5.0
_mounts_cache_lock = threading.Lock()
_mounts_cache_mounts: tuple[str, ...] = ()
_mounts_cache_ts: float = -1.0

__all__ = [
    "DEFAULT_WATCH_POLL_SECONDS",
    "DEFAULT_WATCH_MAX_ENTRIES",
    "MAX_WATCHED_DIRS",
    "MAX_WATCH_SNAPSHOT_CACHE",
    "DirectoryWatchSnapshot",
    "is_watchable_local_dir",
    "capture_dir_snapshot",
    "capture_many_snapshots",
    "detect_changed_dirs",
]


@dataclass(frozen=True, slots=True)
class DirectoryWatchSnapshot:
    """Immutable bounded snapshot of a single watched directory's direct children."""

    path: str
    exists: bool
    mtime_ns: int | None
    entry_count: int
    entries: tuple[tuple[str, str], ...]  # sorted (name, kind) where kind in {"d", "f", "l", "o"}
    truncated: bool = False


def _empty_snapshot(path: str = "") -> DirectoryWatchSnapshot:
    return DirectoryWatchSnapshot(
        path=path,
        exists=False,
        mtime_ns=None,
        entry_count=0,
        entries=(),
        truncated=False,
    )


def _is_reparse_point(st: object) -> bool:
    return is_link_reparse_stat(st)


def _is_device_or_padded_unc(raw: str) -> bool:
    """Reject Windows device-UNC (\\\\.\\UNC\\...) and leading-whitespace UNC paths."""
    lstripped = raw.lstrip()
    norm_slash = lstripped.replace("/", "\\")
    lower = norm_slash.lower()
    if lower.startswith(("\\\\.\\unc\\", "\\\\?\\unc\\")) or lower in {"\\\\.\\unc", "\\\\?\\unc"}:
        return True
    if raw != lstripped and norm_slash.startswith("\\\\"):
        return True
    return False


def _clear_linux_remote_mounts_cache() -> None:
    """Clear the cached Linux remote mount table."""
    global _mounts_cache_mounts, _mounts_cache_ts
    with _mounts_cache_lock:
        _mounts_cache_mounts = ()
        _mounts_cache_ts = -1.0


def _unescape_proc_mount_path(raw_mount: str) -> str:
    """Decode octal escape sequences (such as \\040 for space) from /proc/mounts."""
    return _OCTAL_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 8)), raw_mount)


def _read_linux_remote_mounts(mounts_path: str | Path | None = None) -> tuple[str, ...]:
    """Read Linux remote mount points from /proc/mounts without touching mount targets."""
    global _mounts_cache_mounts, _mounts_cache_ts
    target_path = _PROC_MOUNTS_PATH if mounts_path is None else str(mounts_path)
    use_cache = (
        mounts_path is None
        and target_path == "/proc/mounts"
        and open is _REAL_OPEN
    )
    if use_cache:
        now = time.monotonic()
        with _mounts_cache_lock:
            if _mounts_cache_ts >= 0.0 and (now - _mounts_cache_ts) < _PROC_MOUNTS_CACHE_TTL:
                return _mounts_cache_mounts

    try:
        with open(target_path, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.readlines()
    except OSError:
        return ()

    mounts: list[str] = []
    seen: set[str] = set()
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        parts = stripped.split()
        if len(parts) < 3:
            continue
        fs_type = parts[2].lower()
        if fs_type not in _LINUX_REMOTE_FS_TYPES:
            continue
        mount_point = _unescape_proc_mount_path(parts[1])
        if not mount_point:
            continue
        norm_mount = os.path.normpath(mount_point)
        if norm_mount not in seen:
            seen.add(norm_mount)
            mounts.append(norm_mount)

    result = tuple(mounts)
    if use_cache:
        with _mounts_cache_lock:
            _mounts_cache_mounts = result
            _mounts_cache_ts = time.monotonic()
    return result


def _path_under_mounts(candidate: str, remote_mounts: Sequence[str]) -> bool:
    for mount in remote_mounts:
        try:
            if os.path.commonpath((candidate, mount)) == mount:
                return True
        except ValueError:
            continue
    return False


def _is_linux_remote_mount(raw: str) -> bool:
    """Return True if raw lies at or under a Linux remote mount point (path-boundary safe)."""
    remote_mounts = _read_linux_remote_mounts()
    if not remote_mounts:
        return False
    try:
        candidate = os.path.normpath(raw) if os.path.isabs(raw) else os.path.normpath(os.path.abspath(raw))
    except (OSError, ValueError):
        return True
    return _path_under_mounts(candidate, remote_mounts)


def _resolves_through_linux_remote_mount(raw: str, *, max_hops: int = 40) -> bool:
    """Walk ancestor components step-by-step on Linux, stopping before touching any remote mount (F-16)."""
    remote_mounts = _read_linux_remote_mounts()
    if not remote_mounts:
        return False
    try:
        candidate = os.path.normpath(raw) if os.path.isabs(raw) else os.path.normpath(os.path.abspath(raw))
    except (OSError, ValueError):
        return True
    if _path_under_mounts(candidate, remote_mounts):
        return True

    parts = [p for p in candidate.split(os.sep) if p]
    hops = 0
    while True:
        cur = os.sep
        restarted = False
        for idx, comp in enumerate(parts):
            nxt = (os.sep + comp) if cur == os.sep else (cur + os.sep + comp)
            if _path_under_mounts(nxt, remote_mounts):
                return True
            try:
                st = os.lstat(nxt)
            except OSError:
                return False
            if stat.S_ISLNK(st.st_mode):
                hops += 1
                if hops > max_hops:
                    return True
                try:
                    target = os.readlink(nxt)
                except OSError:
                    return False
                resolved = os.path.normpath(target if os.path.isabs(target) else os.path.join(cur, target))
                if _path_under_mounts(resolved, remote_mounts):
                    return True
                rem = parts[idx + 1 :]
                parts = [p for p in resolved.split(os.sep) if p] + rem
                restarted = True
                break
            cur = nxt
        if not restarted:
            return False


def is_watchable_local_dir(
    path: str | Path,
    *,
    health_cache: PathHealthCache | None = None,
    is_remote_fn: Callable[[str | Path], bool] | None = None,
) -> bool:
    """Return True only when path is a valid, local, non-unhealthy watch candidate.

    Performs zero filesystem I/O against the target path. Never raises.
    """
    try:
        if not is_valid_path_input(path):
            return False
        raw = str(path)

        if health_cache is not None:
            try:
                cached = health_cache.get(raw)
            except Exception:
                cached = None
            if cached in {"denied", "offline"}:
                return False

        if _is_device_or_padded_unc(raw):
            return False

        remote_checker = is_remote_fn if is_remote_fn is not None else is_network_path
        try:
            if bool(remote_checker(path)):
                return False
        except Exception:
            return False

        if is_remote_fn is None and sys.platform.startswith("linux"):
            if _is_linux_remote_mount(raw):
                return False

        return True
    except Exception:
        return False


def _classify_dir_entry(de: os.DirEntry[str]) -> str:
    """Classify one direct child entry without following symlinks or NTFS junctions."""
    try:
        if de.is_symlink():
            return "l"
        is_junction_fn = getattr(de, "is_junction", None)
        if callable(is_junction_fn) and is_junction_fn():
            return "l"
        if de.is_dir(follow_symlinks=False):
            # On real POSIX os.DirEntry objects, skip de.stat() to avoid lstat() crossing
            # into mounted remote filesystem children under local parents such as /mnt (F-14).
            if os.name == "nt" or not isinstance(de, os.DirEntry):
                stat_fn = getattr(de, "stat", None)
                if callable(stat_fn):
                    try:
                        child_st = stat_fn(follow_symlinks=False)
                    except (PermissionError, OSError, ValueError):
                        child_st = None
                    if child_st is not None and _is_reparse_point(child_st):
                        return "l"
            return "d"
        if de.is_file(follow_symlinks=False):
            return "f"
        return "o"
    except (PermissionError, OSError, ValueError):
        return "o"


def capture_dir_snapshot(
    path: str | Path,
    *,
    max_entries: int = DEFAULT_WATCH_MAX_ENTRIES,
    health_cache: PathHealthCache | None = None,
    is_remote_fn: Callable[[str | Path], bool] | None = None,
) -> DirectoryWatchSnapshot:
    """Capture a bounded, non-symlink-following snapshot of a local directory.

    Returns an empty snapshot without raising on invalid, remote, unhealthy,
    missing, non-directory, reparse-point, or unreadable paths.
    """
    try:
        if not is_valid_path_input(path):
            return _empty_snapshot("")
        raw = str(path)

        if not is_watchable_local_dir(path, health_cache=health_cache, is_remote_fn=is_remote_fn):
            return _empty_snapshot(raw)

        if is_remote_fn is None and sys.platform.startswith("linux"):
            if _resolves_through_linux_remote_mount(raw):
                return _empty_snapshot(raw)

        st = safe_stat(raw, follow_symlinks=False)
        if st is None:
            return _empty_snapshot(raw)
        if not stat.S_ISDIR(st.st_mode):
            return _empty_snapshot(raw)
        if _is_reparse_point(st):
            return _empty_snapshot(raw)

        native = to_native_path(raw)
        if not native:
            return _empty_snapshot(raw)

        try:
            cap = max(1, int(max_entries))
        except (TypeError, ValueError):
            cap = DEFAULT_WATCH_MAX_ENTRIES

        collected: list[tuple[str, str]] = []
        truncated = False
        try:
            try:
                scandir_cm = os.scandir(native)
            except OSError as exc:
                if is_denied_error(exc):
                    raise
                plain = strip_local_extended_prefix(native)
                if not plain:
                    raise
                scandir_cm = os.scandir(plain)
            with scandir_cm as it:
                for de in it:
                    if len(collected) >= cap:
                        truncated = True
                        break
                    collected.append((de.name, _classify_dir_entry(de)))
        except (PermissionError, OSError, RuntimeError, ValueError) as exc:
            if health_cache is not None and isinstance(exc, (PermissionError, OSError)):
                try:
                    health_cache.set(raw, _classify_access_error(exc))
                except Exception:
                    pass
            return _empty_snapshot(raw)

        collected.sort()
        return DirectoryWatchSnapshot(
            path=raw,
            exists=True,
            mtime_ns=int(st.st_mtime_ns),
            entry_count=len(collected),
            entries=tuple(collected),
            truncated=truncated,
        )
    except Exception:
        return _empty_snapshot(str(path) if is_valid_path_input(path) else "")


def capture_many_snapshots(
    paths: Sequence[str | Path],
    *,
    max_entries: int = DEFAULT_WATCH_MAX_ENTRIES,
    max_dirs: int = MAX_WATCHED_DIRS,
    health_cache: PathHealthCache | None = None,
    is_remote_fn: Callable[[str | Path], bool] | None = None,
    cancel_event: threading.Event | None = None,
) -> dict[str, DirectoryWatchSnapshot]:
    """Capture bounded snapshots for up to ``max_dirs`` unique watchable directories."""
    try:
        cap_dirs = max(1, int(max_dirs))
    except (TypeError, ValueError):
        cap_dirs = MAX_WATCHED_DIRS

    snapshots: dict[str, DirectoryWatchSnapshot] = {}
    seen: set[str] = set()

    for item in paths:
        if cancel_event is not None and cancel_event.is_set():
            break
        if len(snapshots) >= cap_dirs:
            break
        if not is_valid_path_input(item):
            continue
        raw = str(item)
        try:
            key = norm_key(raw)
        except (OSError, ValueError):
            continue
        if key in seen:
            continue
        seen.add(key)
        if not is_watchable_local_dir(item, health_cache=health_cache, is_remote_fn=is_remote_fn):
            continue
        if cancel_event is not None and cancel_event.is_set():
            break
        snapshots[key] = capture_dir_snapshot(
            item,
            max_entries=max_entries,
            health_cache=health_cache,
            is_remote_fn=is_remote_fn,
        )

    return snapshots


def _snapshot_signature(
    snap: DirectoryWatchSnapshot,
) -> tuple[bool, int | None, int, tuple[tuple[str, str], ...], bool]:
    return (
        snap.exists,
        snap.mtime_ns,
        snap.entry_count,
        snap.entries,
        snap.truncated,
    )


def detect_changed_dirs(
    previous: Mapping[str, DirectoryWatchSnapshot],
    current: Mapping[str, DirectoryWatchSnapshot],
) -> tuple[str, ...]:
    """Return deterministically sorted paths for overlapping keys whose snapshot changed."""
    changed: list[str] = []
    for key, cur_snap in current.items():
        prev_snap = previous.get(key)
        if prev_snap is None:
            continue
        if _snapshot_signature(prev_snap) != _snapshot_signature(cur_snap):
            changed.append(cur_snap.path)
    return tuple(sorted(changed))
