"""Headless lazy 1-level folder/file explorer and cancellable BFS Root Finder engine."""
from __future__ import annotations

import ctypes
import os
import re
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from folio.fs_safe import (
    AccessState,
    PathHealthCache,
    _classify_access_error,
    is_network_path,
    is_valid_path_input,
    probe_dir_access,
    safe_is_dir,
    to_native_path,
)
from folio.models import SORT_MODES, classify_suffix, norm_key
from folio.search import matches_extensions, validate_regex

DEFAULT_MAX_FIND_HITS = 500
DEFAULT_MAX_DEPTH = 8
DEFAULT_MAX_DIRS = 15_000
DEFAULT_MAX_SECONDS = 4.0
DEFAULT_EMIT_INTERVAL_S = 0.12

DEEP_MAX_DEPTH = 24
DEEP_MAX_DIRS = 100_000
DEEP_MAX_SECONDS = 20.0

DEFAULT_FIND_BATCH_DIRS = 40
DEFAULT_FIND_BATCH_HITS = 12

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".next",
    ".nuxt",
    ".cache",
    ".gradle",
    ".cargo",
    ".npm",
    ".pnpm-store",
    "cmakefiles",
    "site-packages",
    "dist-packages",
    "$recycle.bin",
    "system volume information",
    "winsxs",
    "msocache",
    "config.msi",
})

_POSIX_VIRTUAL_ROOTS: frozenset[str] = frozenset({"/proc", "/sys", "/dev", "/run"})

_WIN_SYSTEM_HIDDEN_CF: frozenset[str] = frozenset({
    "$recycle.bin",
    "system volume information",
})

_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4

EXPLORER_FOLDER_SORTS: tuple[str, ...] = ("name_asc", "name_desc", "modified_desc", "pinned_first")
EXPLORER_FILE_SORTS: tuple[str, ...] = ("name_asc", "name_desc", "modified_desc", "size_desc", "type_asc")
EXPLORER_FIND_SORTS: tuple[str, ...] = ("rank", "name_asc", "size_desc")

EXPLORER_SORT_LABELS: dict[str, str] = {
    "name_asc": "A-Z",
    "name_desc": "Z-A",
    "modified_desc": "REC↓",
    "pinned_first": "★PIN",
    "size_desc": "SIZE↓",
    "type_asc": "TYPE",
    "rank": "RANK",
}

EXPLORER_SORT_LONG_LABELS: dict[str, str] = {
    "name_asc": "NAME A-Z",
    "name_desc": "NAME Z-A",
    "modified_desc": "RECENT ↓",
    "pinned_first": "PINNED ★ FIRST",
    "size_desc": "SIZE ↓",
    "type_asc": "TYPE A-Z",
    "rank": "RELEVANCE",
}


@dataclass(frozen=True, slots=True)
class AnchorRoot:
    """Top-level jump anchor (home folder, Windows drive letter, or POSIX root/mount)."""

    label: str
    path: str
    kind: str  # "home" | "drive" | "root" | "mount"
    is_remote: bool = False


@dataclass(frozen=True, slots=True)
class FolderItem:
    """Direct child directory returned by lazy 1-level directory listing."""

    name: str
    path: str
    modified: float | None = None
    is_link: bool = False
    is_hidden: bool = False
    access: AccessState = "ok"


@dataclass(frozen=True, slots=True)
class FileItem:
    """Direct child file returned by lazy 1-level directory listing."""

    name: str
    path: str
    size: int | None
    modified: float | None
    ext: str
    is_link: bool = False
    is_hidden: bool = False


@dataclass(frozen=True, slots=True)
class DirListing:
    """Lazy 1-level split listing of a single directory's subfolders and files."""

    path: str
    folders: tuple[FolderItem, ...]
    files: tuple[FileItem, ...]
    error: str = ""


@dataclass(frozen=True, slots=True)
class FindHit:
    """Single folder or file match emitted by the cancellable Root Finder."""

    path: str
    rel_path: str
    name: str
    is_dir: bool
    size: int | None
    folder_path: str
    match_rank: int = 1  # 0 = all tokens matched in basename; 1 = matched across relative path


@dataclass(frozen=True, slots=True)
class FindUpdate:
    """Incremental progress snapshot emitted during a background Root Finder run."""

    generation: int
    root: str
    query: str
    hits: tuple[FindHit, ...]
    dirs_scanned: int
    skipped_errors: int
    truncated: bool = False
    seq: int = 0
    skipped_mounts: int = 0
    stop_reason: str = ""


@dataclass(frozen=True, slots=True)
class FindFinished:
    """Final result event emitted when a Root Finder run finishes, caps out, or cancels."""

    generation: int
    root: str
    query: str
    hits: tuple[FindHit, ...]
    dirs_scanned: int
    skipped_errors: int
    truncated: bool = False
    cancelled: bool = False
    seq: int = 0
    skipped_mounts: int = 0
    stop_reason: str = ""


FindEvent = FindUpdate | FindFinished


def parent_directory(path: str | Path) -> str | None:
    """Return the parent directory path, or None if already at a filesystem root."""
    if not is_valid_path_input(path):
        return None
    try:
        resolved = os.path.abspath(str(path))
        parent = os.path.dirname(resolved)
        if not parent or norm_key(parent) == norm_key(resolved):
            return None
        return parent
    except (OSError, ValueError):
        return None


def _windows_logical_drives_mask() -> int:
    """Query active Windows drive letters via kernel32 bitmask without touching unmounted media."""
    try:
        kernel32 = getattr(ctypes, "windll", None)
        if kernel32 is None:
            return 0
        return int(kernel32.kernel32.GetLogicalDrives())
    except Exception:
        return 0


def list_system_anchors(
    *,
    platform_name: str | None = None,
    home: Path | None = None,
    drive_mask: int | None = None,
    posix_mount_roots: Sequence[Path] | None = None,
    drive_type_fn: Callable[[str], int] | None = None,
) -> tuple[AnchorRoot, ...]:
    """Return top-level jump anchors (~, drives on Windows; ~, /, mounts on POSIX)."""
    plat = platform_name or os.name
    anchors: list[AnchorRoot] = []
    seen: set[str] = set()

    def _add(label: str, raw_path: str, kind: str, *, is_remote: bool = False) -> None:
        key = raw_path.casefold() if plat == "nt" else raw_path
        if key not in seen:
            seen.add(key)
            anchors.append(AnchorRoot(label=label, path=raw_path, kind=kind, is_remote=is_remote))

    home_dir: Path | None = home
    if home_dir is None:
        try:
            home_dir = Path.home()
        except (RuntimeError, OSError):
            home_dir = None
    if home_dir is not None:
        _add("~", str(home_dir), "home", is_remote=False)

    if plat == "nt":
        mask = drive_mask if drive_mask is not None else _windows_logical_drives_mask()
        for idx in range(26):
            if mask & (1 << idx):
                letter = chr(65 + idx)
                drive_root = f"{letter}:\\"
                remote = is_network_path(
                    drive_root,
                    platform_name="nt",
                    drive_type_fn=drive_type_fn,
                )
                _add(f"{letter}:", drive_root, "drive", is_remote=remote)
        return tuple(anchors)

    _add("/", "/", "root", is_remote=False)
    mount_bases = posix_mount_roots if posix_mount_roots is not None else (Path("/mnt"), Path("/Volumes"))
    for base in mount_bases:
        try:
            if not base.is_dir():
                continue
            with os.scandir(base) as it:
                has_entry = any(True for _ in it)
        except (OSError, RuntimeError, ValueError):
            continue
        if has_entry:
            lbl = "Vol" if base.name == "Volumes" else base.name
            _add(lbl, str(base), "mount", is_remote=False)
    return tuple(anchors)


def _is_hidden_entry(name: str, st: os.stat_result | None) -> bool:
    """Detect dotfiles, Windows system folders, and Windows HIDDEN/SYSTEM attributes."""
    if name.startswith(".") or name.casefold() in _WIN_SYSTEM_HIDDEN_CF:
        return True
    if st is not None:
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & (_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_SYSTEM):
            return True
    return False


def _sort_folders(
    folders: list[FolderItem],
    sort_mode: str,
    pinned_keys: frozenset[str] = frozenset(),
) -> list[FolderItem]:
    mode = sort_mode if sort_mode in EXPLORER_FOLDER_SORTS else "name_asc"
    if mode == "name_desc":
        return sorted(folders, key=lambda d: d.name.casefold(), reverse=True)
    if mode == "modified_desc":
        return sorted(folders, key=lambda d: (-(d.modified if d.modified is not None else -1.0), d.name.casefold()))
    if mode == "pinned_first":
        return sorted(folders, key=lambda d: (0 if norm_key(d.path) in pinned_keys else 1, d.name.casefold()))
    return sorted(folders, key=lambda d: d.name.casefold())


def _sort_files(files: list[FileItem], sort_mode: str) -> list[FileItem]:
    mode = sort_mode if sort_mode in EXPLORER_FILE_SORTS else "name_asc"
    if mode == "name_desc":
        return sorted(files, key=lambda f: f.name.casefold(), reverse=True)
    if mode == "size_desc":
        return sorted(files, key=lambda f: (-(f.size if f.size is not None else -1), f.name.casefold()))
    if mode == "modified_desc":
        return sorted(files, key=lambda f: (-(f.modified if f.modified is not None else -1.0), f.name.casefold()))
    if mode == "type_asc":
        return sorted(files, key=lambda f: (f.ext.casefold(), f.name.casefold()))
    return sorted(files, key=lambda f: f.name.casefold())


def sort_find_hits(hits: Sequence[FindHit], sort_mode: str = "rank") -> tuple[FindHit, ...]:
    """Re-order Root Finder hits by relevance (`rank`), `name_asc`, or `size_desc`."""
    mode = sort_mode if sort_mode in EXPLORER_FIND_SORTS else "rank"
    if mode == "name_asc":
        return tuple(sorted(hits, key=lambda h: (0 if h.is_dir else 1, h.name.casefold(), h.rel_path.casefold())))
    if mode == "size_desc":
        return tuple(
            sorted(
                hits,
                key=lambda h: (1 if h.is_dir else 0, -(h.size if h.size is not None else -1), h.rel_path.casefold()),
            )
        )
    return _rank_hits(list(hits))


def list_directory_split(
    path: str | Path,
    *,
    show_hidden: bool = False,
    sort_mode: str = "name_asc",
    folder_sort: str | None = None,
    file_sort: str | None = None,
    pinned_keys: frozenset[str] = frozenset(),
    probe_access: bool = False,
    health_cache: PathHealthCache | None = None,
) -> DirListing:
    """Lazily read 1 directory level via os.scandir and split into folders vs files.

    Never recurses into children and never follows symlinks or NTFS junctions during
    classification, keeping navigation instantaneous even on huge drives or cyclic links.
    Scans via ``to_native_path`` while keeping returned item paths free of extended-length
    prefixes.
    """
    if not is_valid_path_input(path):
        return DirListing(path="", folders=(), files=(), error="Invalid path")
    try:
        target = os.path.abspath(str(path))
    except (OSError, ValueError) as exc:
        return DirListing(path="", folders=(), files=(), error=str(exc) or "Invalid path")

    scan_target = to_native_path(target)
    if not scan_target:
        return DirListing(path="", folders=(), files=(), error="Invalid path")

    folders: list[FolderItem] = []
    files: list[FileItem] = []

    try:
        with os.scandir(scan_target) as it:
            for entry in it:
                try:
                    is_junction_fn = getattr(entry, "is_junction", None)
                    is_junction = bool(is_junction_fn()) if callable(is_junction_fn) else False
                    is_link = entry.is_symlink() or is_junction
                    is_dir = entry.is_dir(follow_symlinks=False)
                except (OSError, RuntimeError, ValueError):
                    continue
                try:
                    st: os.stat_result | None = entry.stat(follow_symlinks=False)
                except (OSError, RuntimeError, ValueError):
                    st = None

                is_hidden = _is_hidden_entry(entry.name, st)
                if is_hidden and not show_hidden:
                    continue

                child_path = os.path.join(target, entry.name)
                if is_dir and not is_link:
                    if probe_access:
                        if health_cache is not None:
                            access: AccessState = health_cache.get_or_probe(child_path)
                        else:
                            access = probe_dir_access(child_path)
                    elif health_cache is not None:
                        cached = health_cache.get(child_path)
                        access = cached if cached is not None else "ok"
                    else:
                        access = "ok"
                    folders.append(
                        FolderItem(
                            name=entry.name,
                            path=child_path,
                            modified=float(st.st_mtime) if st is not None else None,
                            is_link=False,
                            is_hidden=is_hidden,
                            access=access,
                        )
                    )
                else:
                    ext, _bucket = classify_suffix(entry.name, is_dir=False, is_link=is_link)
                    files.append(
                        FileItem(
                            name=entry.name,
                            path=child_path,
                            size=int(st.st_size) if (st is not None and not is_link) else None,
                            modified=float(st.st_mtime) if st is not None else None,
                            ext=ext,
                            is_link=is_link,
                            is_hidden=is_hidden,
                        )
                    )
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return DirListing(path=target, folders=(), files=(), error=str(exc))

    eff_folder_sort = folder_sort if folder_sort is not None else (sort_mode if sort_mode in EXPLORER_FOLDER_SORTS else "name_asc")
    eff_file_sort = file_sort if file_sort is not None else sort_mode
    sorted_folders = _sort_folders(folders, eff_folder_sort, pinned_keys)
    sorted_files = _sort_files(files, eff_file_sort)
    return DirListing(
        path=target,
        folders=tuple(sorted_folders),
        files=tuple(sorted_files),
        error="",
    )


def probe_folder_access_map(
    paths: Sequence[str | Path],
    *,
    health_cache: PathHealthCache | None = None,
    cancel_event: threading.Event | None = None,
    probe_fn: Callable[[str], AccessState] | None = None,
) -> dict[str, AccessState]:
    """Probe folder readability for valid paths until cancelled, returning norm_key -> access."""
    access_map: dict[str, AccessState] = {}
    for raw_path in paths:
        if cancel_event is not None and cancel_event.is_set():
            break
        if not is_valid_path_input(raw_path):
            continue
        path_str = str(raw_path)
        try:
            key = norm_key(path_str)
        except (OSError, ValueError):
            continue
        if key in access_map:
            continue
        if health_cache is not None:
            state = health_cache.get_or_probe(path_str, probe_fn=probe_fn)
        elif probe_fn is not None:
            try:
                state = probe_fn(path_str)
            except (PermissionError, OSError, RuntimeError, ValueError) as exc:
                state = _classify_access_error(exc)
        else:
            state = probe_dir_access(path_str)
        access_map[key] = state
    return access_map


def _rank_hits(hits: list[FindHit]) -> tuple[FindHit, ...]:
    """Order hits: basename matches first, folders ahead of files on ties, then shallowest path."""
    return tuple(
        sorted(
            hits,
            key=lambda h: (h.match_rank, 0 if h.is_dir else 1, h.rel_path.count("/"), h.rel_path.casefold()),
        )
    )


def find_under_root(
    root: str | Path,
    query: str,
    generation: int,
    *,
    scope: str = "all",
    show_hidden: bool = False,
    max_hits: int = DEFAULT_MAX_FIND_HITS,
    max_depth: int = DEFAULT_MAX_DEPTH,
    max_dirs: int = DEFAULT_MAX_DIRS,
    max_seconds: float = DEFAULT_MAX_SECONDS,
    stay_on_filesystem: bool = True,
    emit_interval_s: float = DEFAULT_EMIT_INTERVAL_S,
    batch_dirs: int = DEFAULT_FIND_BATCH_DIRS,
    batch_hits: int = DEFAULT_FIND_BATCH_HITS,
    cancel_event: threading.Event | None = None,
    on_update: Callable[[FindEvent], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
    dev_for_path: Callable[[str], int | None] | None = None,
    extensions: tuple[str, ...] = (),
    regex: bool = False,
    compiled_regex: re.Pattern[str] | None = None,
    regex_error: str = "",
) -> FindFinished:
    """Breadth-first, cancellable folder/file finder anchored at `root`.

    Efficiency rules applied:
    - Same-filesystem boundary (`stay_on_filesystem=True`) prevents descending into slow
      remote FUSE mounts (e.g. Google Drive / rclone) or POSIX virtual mounts (`/proc`, `/sys`).
    - Explicit `max_depth`, `max_dirs`, `max_seconds`, and `max_hits` safety budgets with
      honest `stop_reason` reporting (`hit_cap`, `dir_cap`, `time_cap`, `depth_cap`).
    - Zero per-file `os.path.relpath()` / `abspath()` / full-directory sorting in hot loop;
      pre-computes remaining query tokens once per directory and requires basename participation
      so ancestor folder matches do not spam unrelated descendant files.
    - Time-throttled `FindUpdate` emits (`emit_interval_s`) with immediate first-hit flush so
      the UI stays responsive (`<=8 updates/s`) without choking keyboard cancellation.
    """
    del batch_dirs, batch_hits  # Legacy count knobs superseded by time-throttled emits.
    clean_scope = "folders" if scope == "folders" else "all"
    norm_exts = tuple(
        sorted({e if e.startswith(".") else f".{e}" for e in (x.strip().lower() for x in extensions) if e})
    )
    active_regex: re.Pattern[str] | None = compiled_regex if regex else None
    active_regex_err = regex_error if regex else ""
    if regex and active_regex is None and not active_regex_err and query.strip():
        active_regex, active_regex_err = validate_regex(query.strip())
    tokens = () if regex else tuple(tok for tok in query.casefold().split() if tok)
    seq = 0
    valid_root = is_valid_path_input(root)
    root_abs = ""
    if valid_root:
        try:
            root_abs = os.path.abspath(str(root))
        except (OSError, ValueError):
            valid_root = False
            root_abs = ""

    def _finish(
        hits: list[FindHit],
        dirs_scanned: int,
        skipped_errors: int,
        skipped_mounts: int,
        *,
        stop_reason: str = "",
        cancelled: bool = False,
    ) -> FindFinished:
        nonlocal seq
        seq += 1
        ev = FindFinished(
            generation=generation,
            root=root_abs,
            query=query.strip(),
            hits=_rank_hits(hits),
            dirs_scanned=dirs_scanned,
            skipped_errors=skipped_errors,
            truncated=bool(stop_reason),
            cancelled=cancelled,
            seq=seq,
            skipped_mounts=skipped_mounts,
            stop_reason=stop_reason,
        )
        if on_update is not None:
            on_update(ev)
        return ev

    if not valid_root:
        return _finish([], 0, 1, 0)

    if regex and active_regex_err:
        return _finish([], 0, 0, 0, stop_reason="invalid_regex")

    has_pattern = (active_regex is not None) if regex else bool(tokens)
    if (not has_pattern and not norm_exts) or max_hits <= 0:
        return _finish([], 0, 0, 0)

    if not safe_is_dir(root_abs):
        return _finish([], 0, 1, 0)

    def _get_dev(target_path: str, entry: os.DirEntry[str] | None = None) -> int | None:
        if dev_for_path is not None:
            return dev_for_path(target_path)
        try:
            if entry is not None:
                st = entry.stat(follow_symlinks=False)
            else:
                native_target = to_native_path(target_path)
                if not native_target:
                    return None
                st = os.stat(native_target)
            return int(st.st_dev)
        except (PermissionError, OSError, RuntimeError, ValueError):
            return None

    root_dev: int | None = _get_dev(root_abs) if stay_on_filesystem else None
    t_start = clock()
    last_emit_t = t_start
    first_hit_emitted = False

    # Queue tuples: (abs_dir_path, rel_path_posix, rel_path_casefold, depth)
    queue: deque[tuple[str, str, str, int]] = deque([(root_abs, "", "", 0)])
    hits: list[FindHit] = []
    dirs_scanned = 0
    skipped_errors = 0
    skipped_mounts = 0
    stop_reason = ""
    hit_depth_cap = False
    is_posix = os.name != "nt"

    def _maybe_emit(*, force: bool = False) -> None:
        nonlocal last_emit_t, seq, first_hit_emitted
        if on_update is None:
            return
        now = clock()
        if not force and (now - last_emit_t) < emit_interval_s:
            return
        last_emit_t = now
        if hits:
            first_hit_emitted = True
        seq += 1
        on_update(
            FindUpdate(
                generation=generation,
                root=root_abs,
                query=query.strip(),
                hits=_rank_hits(hits),
                dirs_scanned=dirs_scanned,
                skipped_errors=skipped_errors,
                truncated=False,
                seq=seq,
                skipped_mounts=skipped_mounts,
                stop_reason="",
            )
        )

    while queue:
        if cancel_event is not None and cancel_event.is_set():
            return _finish(hits, dirs_scanned, skipped_errors, skipped_mounts, stop_reason=stop_reason, cancelled=True)

        if max_dirs > 0 and dirs_scanned >= max_dirs:
            stop_reason = "dir_cap"
            break

        if max_seconds > 0 and (dirs_scanned & 31) == 0 and (clock() - t_start) >= max_seconds:
            stop_reason = "time_cap"
            break

        cur_dir, cur_rel, cur_rel_cf, depth = queue.popleft()
        dirs_scanned += 1

        # Pre-compute which query tokens are NOT already satisfied by ancestor directory segments.
        remaining_tokens = tuple(tok for tok in tokens if tok not in cur_rel_cf)
        child_dirs_batch: list[tuple[str, str, str, int]] = []

        scan_dir = to_native_path(cur_dir)
        if not scan_dir:
            skipped_errors += 1
            continue

        try:
            with os.scandir(scan_dir) as it:
                for entry in it:
                    if cancel_event is not None and cancel_event.is_set():
                        return _finish(
                            hits,
                            dirs_scanned,
                            skipped_errors,
                            skipped_mounts,
                            stop_reason=stop_reason,
                            cancelled=True,
                        )

                    name = entry.name
                    name_cf = name.casefold()
                    if not show_hidden:
                        if name.startswith(".") or name_cf in _WIN_SYSTEM_HIDDEN_CF:
                            continue

                    child_path = os.path.join(cur_dir, name)

                    try:
                        is_dir = entry.is_dir(follow_symlinks=False)
                    except (OSError, RuntimeError, ValueError):
                        skipped_errors += 1
                        continue

                    real_dir = False
                    if is_dir:
                        try:
                            is_junction_fn = getattr(entry, "is_junction", None)
                            is_junction = bool(is_junction_fn()) if callable(is_junction_fn) else False
                            is_link = entry.is_symlink() or is_junction
                        except (OSError, RuntimeError, ValueError):
                            skipped_errors += 1
                            continue
                        if not is_link:
                            if not show_hidden and (name_cf in DEFAULT_IGNORED_DIRS or name_cf.endswith(".git")):
                                continue
                            real_dir = True
                            # Decide whether to descend into this subdirectory (BFS).
                            if is_posix and child_path in _POSIX_VIRTUAL_ROOTS:
                                skipped_mounts += 1
                            elif stay_on_filesystem and root_dev:
                                child_dev = _get_dev(child_path, entry)
                                # On Windows, DirEntry.stat().st_dev is 0 (not populated by WIN32_FIND_DATA);
                                # only treat non-zero differing device IDs as cross-filesystem mounts.
                                if child_dev and child_dev != root_dev:
                                    skipped_mounts += 1
                                elif max_depth <= 0 or (depth + 1) < max_depth:
                                    c_rel = f"{cur_rel}/{name}" if cur_rel else name
                                    c_cf = f"{cur_rel_cf}/{name_cf}" if cur_rel_cf else name_cf
                                    child_dirs_batch.append((child_path, c_rel, c_cf, depth + 1))
                                else:
                                    hit_depth_cap = True
                            elif max_depth <= 0 or (depth + 1) < max_depth:
                                c_rel = f"{cur_rel}/{name}" if cur_rel else name
                                c_cf = f"{cur_rel_cf}/{name_cf}" if cur_rel_cf else name_cf
                                child_dirs_batch.append((child_path, c_rel, c_cf, depth + 1))
                            else:
                                hit_depth_cap = True

                    if clean_scope == "folders" and not real_dir:
                        continue

                    if norm_exts:
                        if real_dir or not matches_extensions(name, norm_exts):
                            continue

                    rel_norm = f"{cur_rel}/{name}" if cur_rel else name

                    if regex and active_regex is not None:
                        if active_regex.search(name) is not None:
                            rank = 0
                        else:
                            m_rel = active_regex.search(rel_norm)
                            basename_start = len(rel_norm) - len(name)
                            if m_rel is None or m_rel.end() <= basename_start:
                                continue
                            rank = 1
                    elif tokens:
                        # Basename participation + remaining-token check (eliminates descendant spam & hot-loop concat).
                        if remaining_tokens:
                            if not all(tok in name_cf for tok in remaining_tokens):
                                continue
                        elif not any(tok in name_cf for tok in tokens):
                            continue
                        rank = 0 if all(tok in name_cf for tok in tokens) else 1
                    else:
                        rank = 0

                    size_val: int | None = None
                    if not real_dir:
                        try:
                            if not entry.is_symlink():
                                size_val = int(entry.stat(follow_symlinks=False).st_size)
                        except (OSError, RuntimeError, ValueError):
                            size_val = None

                    hits.append(
                        FindHit(
                            path=child_path,
                            rel_path=rel_norm,
                            name=name,
                            is_dir=real_dir,
                            size=size_val,
                            folder_path=child_path if real_dir else cur_dir,
                            match_rank=rank,
                        )
                    )

                    if not first_hit_emitted:
                        _maybe_emit(force=True)

                    if len(hits) >= max_hits:
                        stop_reason = "hit_cap"
                        break
        except (PermissionError, OSError, RuntimeError, ValueError):
            skipped_errors += 1
            continue

        if stop_reason:
            break

        if child_dirs_batch:
            if len(child_dirs_batch) > 1:
                child_dirs_batch.sort(key=lambda item: item[2])
            queue.extend(child_dirs_batch)

        _maybe_emit(force=False)

    if not stop_reason and hit_depth_cap:
        stop_reason = "depth_cap"

    return _finish(
        hits,
        dirs_scanned,
        skipped_errors,
        skipped_mounts,
        stop_reason=stop_reason,
        cancelled=False,
    )
