"""Read-only background filesystem metadata scanner with suffix profiles and branch priority."""
from __future__ import annotations

import os
import threading
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from folio.fs_safe import (
    is_denied_error,
    is_link_reparse_stat,
    is_safe_traversable_dir_stat,
    safe_stat,
    strip_local_extended_prefix,
)
from folio.models import Entry, classify_suffix, norm_key, recompute_folder_rollups


@dataclass(frozen=True, slots=True)
class EntryMetadata:
    path: str
    name: str
    is_dir: bool
    size: int | None
    modified: float | None
    created: float | None
    error: str | None = None
    is_link: bool = False


@dataclass(frozen=True, slots=True)
class DirectoryMetadata:
    path: str
    entries: tuple[EntryMetadata, ...]
    direct_files: int
    direct_bytes: int
    direct_buckets: tuple[tuple[str, int], ...]
    discovered_directories: int
    scanned_directories: int
    issues: int
    scanned_at: float
    error: str | None = None
    error_state: str = "fresh"


@dataclass(frozen=True, slots=True)
class ScanFinished:
    path: str
    discovered_directories: int
    scanned_directories: int
    issues: int
    finished_at: float
    cancelled: bool


@dataclass(frozen=True, slots=True)
class ScanUpdate:
    generation: int
    event: DirectoryMetadata | ScanFinished


def native_path(path: str, *, is_windows: bool | None = None) -> str:
    """Apply Windows extended-length prefix (`\\\\?\\`) when running on Windows."""
    win = (os.name == "nt") if is_windows is None else is_windows
    if not win:
        return path
    if path.startswith("\\\\?\\"):
        return path
    if path.startswith("\\\\"):
        return "\\\\?\\UNC\\" + path.lstrip("\\")
    import ntpath

    absolute = ntpath.abspath(path) if os.name != "nt" else os.path.abspath(path)
    return "\\\\?\\" + absolute


class _Cancelled(Exception):
    pass


class MetadataScanner:
    """Breadth-first, symlink-safe directory scanner that never opens file contents."""

    def __init__(
        self,
        root: Path | str,
        generation: int,
        on_update: Callable[[ScanUpdate], None],
        directory_pause: float = 0.0,
    ) -> None:
        self.root = Path(root)
        self.generation = generation
        self.on_update = on_update
        self.directory_pause = directory_pause
        self._cancelled = threading.Event()
        self._priority_lock = threading.Lock()
        self._priority = os.path.normcase(str(self.root))
        self._pending: list[str] = []

    def cancel(self) -> None:
        self._cancelled.set()

    def prioritize(self, path: str) -> None:
        with self._priority_lock:
            self._priority = os.path.normcase(path)

    def _take_next(self) -> str:
        with self._priority_lock:
            priority = self._priority
            for index, candidate in enumerate(self._pending):
                normalized = os.path.normcase(candidate)
                if normalized == priority or normalized.startswith(priority + os.sep):
                    return self._pending.pop(index)
            return self._pending.pop(0)

    def _open_scandir(self, path: str):
        """Open os.scandir via native_path, retrying once without extended prefix on non-denied OSError."""
        native = native_path(path)
        try:
            return os.scandir(native)
        except OSError as exc:
            if is_denied_error(exc):
                raise
            plain = strip_local_extended_prefix(native)
            if not plain:
                raise
            return os.scandir(plain)

    def _read_directory(
        self,
        path: str,
        discovered: int,
        scanned: int,
        issues: int,
    ) -> tuple[DirectoryMetadata, list[str]]:
        entries: list[EntryMetadata] = []
        child_dirs: list[str] = []
        direct_files = 0
        direct_bytes = 0
        entry_issues = 0
        buckets: Counter[str] = Counter()

        try:
            with self._open_scandir(path) as iterator:
                for index, item in enumerate(iterator):
                    if index % 32 == 0 and self._cancelled.is_set():
                        raise _Cancelled
                    entry_path = os.path.join(path, item.name)
                    error: str | None = None
                    meta = None
                    is_link = False
                    is_dir = False
                    try:
                        is_link = bool(item.is_symlink())
                        if not is_link:
                            is_junction_fn = getattr(item, "is_junction", None)
                            if callable(is_junction_fn) and is_junction_fn():
                                is_link = True
                        is_dir = (not is_link) and bool(item.is_dir(follow_symlinks=False))
                    except OSError as exc:
                        if is_denied_error(exc):
                            error = f"Access denied: {exc}"
                        else:
                            error = f"Metadata unavailable: {exc}"
                        is_dir = False

                    if error is None:
                        try:
                            meta = item.stat(follow_symlinks=False)
                        except OSError as exc:
                            if is_denied_error(exc):
                                error = f"Access denied: {exc}"
                                is_dir = False
                            else:
                                meta = safe_stat(entry_path, follow_symlinks=False)
                                if meta is None:
                                    error = f"Metadata unavailable: {exc}"
                                    is_dir = False

                    if meta is not None:
                        reparse_link = is_link_reparse_stat(meta)
                        is_link = is_link or reparse_link
                        if is_dir:
                            if getattr(meta, "st_mode", None) is not None:
                                is_dir = (not is_link) and is_safe_traversable_dir_stat(meta)
                            else:
                                is_dir = not is_link
                    elif error is None:
                        error = "Metadata unavailable"
                        is_dir = False

                    if error:
                        entry_issues += 1

                    st_size = getattr(meta, "st_size", None) if meta is not None else None
                    st_mtime = getattr(meta, "st_mtime", None) if meta is not None else None
                    st_ctime = getattr(meta, "st_ctime", None) if meta is not None else None

                    if is_dir:
                        child_dirs.append(entry_path)
                    else:
                        direct_files += 1
                        if st_size is not None:
                            direct_bytes += st_size
                        _, bucket = classify_suffix(item.name, is_dir=False, is_link=is_link)
                        buckets[bucket] += 1

                    entries.append(
                        EntryMetadata(
                            path=entry_path,
                            name=item.name,
                            is_dir=is_dir,
                            size=(0 if is_dir else st_size),
                            modified=st_mtime,
                            created=st_ctime,
                            error=error,
                            is_link=is_link,
                        )
                    )
        except _Cancelled:
            raise
        except OSError as exc:
            state = "denied" if is_denied_error(exc) else "offline"
            return (
                DirectoryMetadata(
                    path, (), 0, 0, (), discovered, scanned + 1, issues + 1, time.time(), str(exc), state,
                ),
                [],
            )

        result = DirectoryMetadata(
            path=path,
            entries=tuple(entries),
            direct_files=direct_files,
            direct_bytes=direct_bytes,
            direct_buckets=tuple(sorted(buckets.items())),
            discovered_directories=discovered + len(child_dirs),
            scanned_directories=scanned + 1,
            issues=issues + entry_issues,
            scanned_at=time.time(),
        )
        return result, child_dirs

    def scan(self) -> None:
        self._pending = [str(self.root)]
        discovered = 1
        scanned = 0
        issues = 0
        cancelled = False
        try:
            while self._pending:
                if self._cancelled.is_set():
                    cancelled = True
                    break
                path = self._take_next()
                try:
                    result, child_dirs = self._read_directory(path, discovered, scanned, issues)
                except _Cancelled:
                    cancelled = True
                    break
                discovered = result.discovered_directories
                scanned = result.scanned_directories
                issues = result.issues
                self._pending.extend(child_dirs)
                self.on_update(ScanUpdate(self.generation, result))
                if self.directory_pause and self._cancelled.wait(self.directory_pause):
                    cancelled = True
                    break
        except Exception as exc:  # pragma: no cover - defensive guard
            issues += 1
            self.on_update(
                ScanUpdate(
                    self.generation,
                    DirectoryMetadata(
                        str(self.root), (), 0, 0, (), max(1, discovered), scanned, issues,
                        time.time(), f"Scanner stopped safely: {exc}", "offline",
                    ),
                )
            )
        cancelled = cancelled or self._cancelled.is_set()
        self.on_update(
            ScanUpdate(
                self.generation,
                ScanFinished(str(self.root), max(1, discovered), scanned, issues, time.time(), cancelled),
            )
        )


def apply_directory_update(
    root: Entry,
    nodes_by_key: dict[str, Entry],
    parents_by_key: dict[str, str | None],
    event: DirectoryMetadata,
    generation: int,
    scanned_label: str,
) -> Entry | None:
    """Apply one `DirectoryMetadata` snapshot into the in-memory `Entry` tree and roll up totals."""
    key = norm_key(event.path)
    node = root if key == norm_key(root.path) else nodes_by_key.get(key)
    if node is None:
        return None

    node.scan_generation = generation
    node.scanned_at = scanned_label
    node.issue = event.error or ""
    if event.error:
        node.state = event.error_state
    else:
        old_children = {norm_key(c.path): c for c in node.children}
        new_children: list[Entry] = []
        for meta in event.entries:
            ckey = norm_key(meta.path)
            existing = old_children.get(ckey)
            label, _ = classify_suffix(meta.name, is_dir=meta.is_dir, is_link=meta.is_link)
            if meta.is_dir:
                child = (
                    existing
                    if existing is not None and existing.kind == "folder"
                    else Entry(uid=ckey, name=meta.name, kind="folder", path=meta.path, state="partial")
                )
                child.name = meta.name
                child.path = meta.path
                child.filetype = label
                child.modified = meta.modified
                child.created = meta.created
                child.issue = ""
                if child.scan_generation != generation:
                    child.state = "stale" if child.has_complete else "partial"
            else:
                child = Entry(
                    uid=ckey,
                    name=meta.name,
                    kind="file",
                    path=meta.path,
                    files=1,
                    size=meta.size,
                    modified=meta.modified,
                    created=meta.created,
                    filetype=label,
                    state="denied" if meta.error else "fresh",
                    issue=meta.error or "",
                    is_link=meta.is_link,
                    scanned_at=scanned_label,
                    scan_generation=generation,
                    has_complete=not bool(meta.error),
                )
            new_children.append(child)
            nodes_by_key[ckey] = child
            parents_by_key[ckey] = node.uid

        kept = {norm_key(c.path) for c in new_children}
        for stale_key in old_children.keys() - kept:
            _drop_subtree(old_children[stale_key], nodes_by_key, parents_by_key)

        node.children = new_children
        node.direct_files = event.direct_files
        node.direct_bytes = event.direct_bytes
        node.direct_buckets = dict(event.direct_buckets)
        node.state = "partial"

    recompute_folder_rollups(node, generation)
    parent_uid = parents_by_key.get(node.uid)
    while parent_uid is not None:
        parent = nodes_by_key.get(parent_uid)
        if parent is None:
            break
        recompute_folder_rollups(parent, generation)
        parent_uid = parents_by_key.get(parent.uid)
    return node


def finalize_scan_tree(nodes_by_key: dict[str, Entry], generation: int) -> None:
    """Mark scanned folders complete and propagate final bottom-up rollups."""
    for node in nodes_by_key.values():
        if node.kind == "folder" and node.scan_generation == generation and not node.issue:
            node.has_complete = True
    for node in reversed(list(nodes_by_key.values())):
        recompute_folder_rollups(node, generation)


def _drop_subtree(
    node: Entry,
    nodes_by_key: dict[str, Entry],
    parents_by_key: dict[str, str | None],
) -> None:
    for child in node.children:
        _drop_subtree(child, nodes_by_key, parents_by_key)
    nodes_by_key.pop(node.uid, None)
    parents_by_key.pop(node.uid, None)
