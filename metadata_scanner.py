"""Read-only filesystem metadata enumeration; file contents are never opened."""

from __future__ import annotations

import os
import stat
import threading
import time
from dataclasses import dataclass
from pathlib import Path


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


def _native_path(path: str) -> str:
    if os.name != "nt":
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith("\\\\?\\"):
        return absolute
    if absolute.startswith("\\\\"):
        return "\\\\?\\UNC\\" + absolute.lstrip("\\")
    return "\\\\?\\" + absolute


class _Cancelled(Exception):
    pass


class MetadataScanner:
    def __init__(self, root: Path, generation: int, on_update, directory_pause: float = 0.0) -> None:
        self.root = Path(root)
        self.generation = generation
        self.on_update = on_update
        self.directory_pause = directory_pause
        self._cancelled = threading.Event()
        self._priority_lock = threading.Lock()
        self._priority = os.path.normcase(str(root))
        self._pending: list[str] = []

    def cancel(self) -> None:
        self._cancelled.set()

    def prioritize(self, path: str) -> None:
        with self._priority_lock:
            self._priority = os.path.normcase(path)

    def _take_next(self) -> str:
        with self._priority_lock:
            priority = self._priority
            for index, path in enumerate(self._pending):
                normalized = os.path.normcase(path)
                if normalized == priority or normalized.startswith(priority + os.sep):
                    return self._pending.pop(index)
            return self._pending.pop(0)

    def _read_directory(self, path: str, discovered: int, scanned: int, issues: int) -> tuple[DirectoryMetadata, list[str]]:
        entries: list[EntryMetadata] = []
        child_directories: list[str] = []
        direct_files = 0
        direct_bytes = 0
        entry_issues = 0
        try:
            with os.scandir(_native_path(path)) as iterator:
                for index, entry in enumerate(iterator):
                    if index % 32 == 0 and self._cancelled.is_set():
                        raise _Cancelled
                    entry_path = os.path.join(path, entry.name)
                    error = None
                    metadata = None
                    try:
                        is_link = entry.is_symlink()
                        is_dir = entry.is_dir(follow_symlinks=False) and not is_link
                        metadata = entry.stat(follow_symlinks=False)
                        reparse = bool(getattr(metadata, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
                        is_link = is_link or reparse
                        is_dir = is_dir and not reparse
                    except PermissionError as exc:
                        error = f"Access denied: {exc}"
                        is_dir = False
                        is_link = False
                    except OSError as exc:
                        error = f"Metadata unavailable: {exc}"
                        is_dir = False
                        is_link = False
                    if is_dir:
                        child_directories.append(entry_path)
                    else:
                        direct_files += 1
                        if metadata is not None:
                            direct_bytes += metadata.st_size
                        if error:
                            entry_issues += 1
                    entries.append(EntryMetadata(
                        entry_path,
                        entry.name,
                        is_dir,
                        metadata.st_size if metadata is not None and not is_dir else 0 if is_dir else None,
                        metadata.st_mtime if metadata is not None else None,
                        metadata.st_ctime if metadata is not None else None,
                        error,
                        is_link,
                    ))
        except _Cancelled:
            raise
        except PermissionError as exc:
            return DirectoryMetadata(path, (), 0, 0, discovered, scanned + 1, issues + 1, time.time(), str(exc), "denied"), []
        except OSError as exc:
            return DirectoryMetadata(path, (), 0, 0, discovered, scanned + 1, issues + 1, time.time(), str(exc), "offline"), []
        result = DirectoryMetadata(
            path,
            tuple(entries),
            direct_files,
            direct_bytes,
            discovered + len(child_directories),
            scanned + 1,
            issues + entry_issues,
            time.time(),
        )
        return result, child_directories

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
                    result, children = self._read_directory(path, discovered, scanned, issues)
                except _Cancelled:
                    cancelled = True
                    break
                discovered = result.discovered_directories
                scanned = result.scanned_directories
                issues = result.issues
                self._pending.extend(children)
                self.on_update(ScanUpdate(self.generation, result))
                if self.directory_pause and self._cancelled.wait(self.directory_pause):
                    cancelled = True
                    break
        except Exception as exc:
            issues += 1
            result = DirectoryMetadata(
                str(self.root), (), 0, 0, max(1, discovered), scanned, issues, time.time(),
                f"Scanner stopped safely: {exc}", "offline",
            )
            self.on_update(ScanUpdate(self.generation, result))
        cancelled = cancelled or self._cancelled.is_set()
        self.on_update(ScanUpdate(self.generation, ScanFinished(
            str(self.root), max(1, discovered), scanned, issues, time.time(), cancelled,
        )))
