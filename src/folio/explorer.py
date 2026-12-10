"""Headless lazy 1-level folder/file explorer and cancellable BFS Root Finder engine."""
from __future__ import annotations

import ctypes
import os
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from folio.models import SORT_MODES, classify_suffix, norm_key

DEFAULT_MAX_FIND_HITS = 500
DEFAULT_FIND_BATCH_DIRS = 40
DEFAULT_FIND_BATCH_HITS = 12

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset({
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "$recycle.bin",
    "system volume information",
})

_WIN_SYSTEM_HIDDEN_CF: frozenset[str] = frozenset({
    "$recycle.bin",
    "system volume information",
})

_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4


@dataclass(frozen=True, slots=True)
class AnchorRoot:
    """Top-level jump anchor (home folder, Windows drive letter, or POSIX root/mount)."""

    label: str
    path: str
    kind: str  # "home" | "drive" | "root" | "mount"


@dataclass(frozen=True, slots=True)
class FolderItem:
    """Direct child directory returned by lazy 1-level directory listing."""

    name: str
    path: str
    is_link: bool = False
    is_hidden: bool = False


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


FindEvent = FindUpdate | FindFinished


def parent_directory(path: str | Path) -> str | None:
    """Return the parent directory path, or None if already at a filesystem root."""
    resolved = os.path.abspath(str(path))
    parent = os.path.dirname(resolved)
    if not parent or norm_key(parent) == norm_key(resolved):
        return None
    return parent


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
) -> tuple[AnchorRoot, ...]:
    """Return top-level jump anchors (~, drives on Windows; ~, /, mounts on POSIX)."""
    plat = platform_name or os.name
    anchors: list[AnchorRoot] = []
    seen: set[str] = set()

    def _add(label: str, raw_path: str, kind: str) -> None:
        key = raw_path.casefold() if plat == "nt" else raw_path
        if key not in seen:
            seen.add(key)
            anchors.append(AnchorRoot(label=label, path=raw_path, kind=kind))

    home_dir = home if home is not None else Path.home()
    _add("~", str(home_dir), "home")

    if plat == "nt":
        mask = drive_mask if drive_mask is not None else _windows_logical_drives_mask()
        for idx in range(26):
            if mask & (1 << idx):
                letter = chr(65 + idx)
                _add(f"{letter}:", f"{letter}:\\", "drive")
        return tuple(anchors)

    _add("/", "/", "root")
    mount_bases = posix_mount_roots if posix_mount_roots is not None else (Path("/mnt"), Path("/Volumes"))
    for base in mount_bases:
        try:
            if not base.is_dir():
                continue
            with os.scandir(base) as it:
                has_entry = any(True for _ in it)
        except OSError:
            continue
        if has_entry:
            lbl = "Vol" if base.name == "Volumes" else base.name
            _add(lbl, str(base), "mount")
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


def _sort_files(files: list[FileItem], sort_mode: str) -> list[FileItem]:
    mode = sort_mode if sort_mode in SORT_MODES else "name_asc"
    if mode == "name_desc":
        return sorted(files, key=lambda f: f.name.casefold(), reverse=True)
    if mode == "size_desc":
        return sorted(files, key=lambda f: (-(f.size if f.size is not None else -1), f.name.casefold()))
    if mode == "modified_desc":
        return sorted(files, key=lambda f: (-(f.modified if f.modified is not None else -1.0), f.name.casefold()))
    return sorted(files, key=lambda f: f.name.casefold())


def list_directory_split(
    path: str | Path,
    *,
    show_hidden: bool = False,
    sort_mode: str = "name_asc",
) -> DirListing:
    """Lazily read 1 directory level via os.scandir and split into folders vs files.

    Never recurses into children and never follows symlinks during classification,
    keeping navigation instantaneous even on huge drives or broken/cyclic symlinks.
    """
    target = os.path.abspath(str(path))
    folders: list[FolderItem] = []
    files: list[FileItem] = []

    try:
        with os.scandir(target) as it:
            for entry in it:
                try:
                    is_link = entry.is_symlink()
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                try:
                    st: os.stat_result | None = entry.stat(follow_symlinks=False)
                except OSError:
                    st = None

                is_hidden = _is_hidden_entry(entry.name, st)
                if is_hidden and not show_hidden:
                    continue

                if is_dir and not is_link:
                    folders.append(
                        FolderItem(
                            name=entry.name,
                            path=entry.path,
                            is_link=False,
                            is_hidden=is_hidden,
                        )
                    )
                else:
                    ext, _bucket = classify_suffix(entry.name, is_dir=False, is_link=is_link)
                    files.append(
                        FileItem(
                            name=entry.name,
                            path=entry.path,
                            size=int(st.st_size) if (st is not None and not is_link) else None,
                            modified=float(st.st_mtime) if st is not None else None,
                            ext=ext,
                            is_link=is_link,
                            is_hidden=is_hidden,
                        )
                    )
    except OSError as exc:
        return DirListing(path=target, folders=(), files=(), error=str(exc))

    folders.sort(key=lambda d: d.name.casefold(), reverse=(sort_mode == "name_desc"))
    sorted_files = _sort_files(files, sort_mode)
    return DirListing(
        path=target,
        folders=tuple(folders),
        files=tuple(sorted_files),
        error="",
    )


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
    batch_dirs: int = DEFAULT_FIND_BATCH_DIRS,
    batch_hits: int = DEFAULT_FIND_BATCH_HITS,
    cancel_event: threading.Event | None = None,
    on_update: Callable[[FindEvent], None] | None = None,
) -> FindFinished:
    """Breadth-first, cancellable folder/file finder anchored at `root`.

    - `scope`: `"all"` (folders + files) or `"folders"` (folders only).
    - Skips hidden entries and `DEFAULT_IGNORED_DIRS` unless `show_hidden=True`.
    - Never follows directory symlinks (immune to symlink cycles).
    - Emits batched `FindUpdate` snapshots and a final `FindFinished` via `on_update`.
    """
    root_abs = os.path.abspath(str(root))
    clean_scope = "folders" if scope == "folders" else "all"
    tokens = [tok for tok in query.casefold().split() if tok]

    def _finish(
        hits: list[FindHit],
        dirs_scanned: int,
        skipped_errors: int,
        *,
        truncated: bool = False,
        cancelled: bool = False,
    ) -> FindFinished:
        ev = FindFinished(
            generation=generation,
            root=root_abs,
            query=query.strip(),
            hits=_rank_hits(hits),
            dirs_scanned=dirs_scanned,
            skipped_errors=skipped_errors,
            truncated=truncated,
            cancelled=cancelled,
        )
        if on_update is not None:
            on_update(ev)
        return ev

    if not tokens or max_hits <= 0:
        return _finish([], 0, 0)

    if not os.path.isdir(root_abs):
        return _finish([], 0, 1)

    queue: deque[str] = deque([root_abs])
    seen_dirs: set[str] = {norm_key(root_abs)}
    hits: list[FindHit] = []
    dirs_scanned = 0
    skipped_errors = 0
    truncated = False
    dirs_since_emit = 0
    hits_since_emit = 0

    while queue:
        if cancel_event is not None and cancel_event.is_set():
            return _finish(hits, dirs_scanned, skipped_errors, truncated=truncated, cancelled=True)

        cur_dir = queue.popleft()
        dirs_scanned += 1
        dirs_since_emit += 1

        try:
            with os.scandir(cur_dir) as it:
                entries = list(it)
        except OSError:
            skipped_errors += 1
            continue

        entries.sort(key=lambda e: e.name.casefold())

        for entry in entries:
            if cancel_event is not None and cancel_event.is_set():
                return _finish(hits, dirs_scanned, skipped_errors, truncated=truncated, cancelled=True)

            try:
                is_link = entry.is_symlink()
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                skipped_errors += 1
                continue

            name_cf = entry.name.casefold()
            if not show_hidden:
                if entry.name.startswith(".") or name_cf in _WIN_SYSTEM_HIDDEN_CF:
                    continue
                if is_dir and name_cf in DEFAULT_IGNORED_DIRS:
                    continue

            if is_dir and not is_link:
                dkey = norm_key(entry.path)
                if dkey not in seen_dirs:
                    seen_dirs.add(dkey)
                    queue.append(entry.path)

            if clean_scope == "folders" and not (is_dir and not is_link):
                continue

            rel_raw = os.path.relpath(entry.path, root_abs)
            rel_norm = rel_raw.replace("\\", "/")
            rel_cf = rel_norm.casefold()
            if not all(tok in rel_cf for tok in tokens):
                continue

            size_val: int | None = None
            if not is_dir and not is_link:
                try:
                    size_val = int(entry.stat(follow_symlinks=False).st_size)
                except OSError:
                    size_val = None

            rank = 0 if all(tok in name_cf for tok in tokens) else 1
            hits.append(
                FindHit(
                    path=entry.path,
                    rel_path=rel_norm,
                    name=entry.name,
                    is_dir=(is_dir and not is_link),
                    size=size_val,
                    folder_path=entry.path if (is_dir and not is_link) else cur_dir,
                    match_rank=rank,
                )
            )
            hits_since_emit += 1

            if len(hits) >= max_hits:
                truncated = True
                break

        if truncated:
            break

        if on_update is not None and (dirs_since_emit >= batch_dirs or hits_since_emit >= batch_hits):
            on_update(
                FindUpdate(
                    generation=generation,
                    root=root_abs,
                    query=query.strip(),
                    hits=_rank_hits(hits),
                    dirs_scanned=dirs_scanned,
                    skipped_errors=skipped_errors,
                    truncated=False,
                )
            )
            dirs_since_emit = 0
            hits_since_emit = 0

    return _finish(hits, dirs_scanned, skipped_errors, truncated=truncated, cancelled=False)
