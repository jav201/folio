"""Fast progressive pure-Python folder comparison engine.

Zero UI/Textual/Rich imports: pure stdlib + ``folio.fs_safe`` only.
Implements 3-tier progressive file comparison (Tier 0 zero-byte metadata triage,
Tier 1 bounded 4 KB head-and-tail edge probe, Tier 2 bounded 64 KB short-circuit
interior streaming) with descriptor-safe TOCTOU protection, symlink/reparse-point
and special-file isolation, remote-share concurrency capping, cooperative
cancellation, and orchestrator-serialized progress reporting.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
import errno
import fnmatch
import math
import os
from pathlib import Path
import re
import stat
import sys
import threading
import time
from typing import BinaryIO

from folio.fs_safe import (
    FILE_ATTRIBUTE_REPARSE_POINT,
    is_denied_error,
    is_link_reparse_stat,
    is_network_path,
    is_valid_path_input,
    strip_local_extended_prefix,
    to_native_path,
)

DEFAULT_EDGE_BYTES: int = 4096
MAX_EDGE_BYTES: int = 16 * 1024 * 1024
DEFAULT_CHUNK_BYTES: int = 65536
MAX_CHUNK_BYTES: int = 16 * 1024 * 1024
DEFAULT_MTIME_TOLERANCE_S: float = 2.0
DEFAULT_MAX_DEPTH: int = 64
DEFAULT_MAX_ENTRIES: int = 200_000
DEFAULT_MAX_WORKERS: int = 4
MAX_WORKERS_CAP: int = 32
DEFAULT_PROGRESS_INTERVAL_S: float = 0.05

VALID_COMPARE_MODES: frozenset[str] = frozenset({"fast", "content", "size_only"})
VALID_FILTER_KINDS: frozenset[str] = frozenset(
    {"all", "diff", "left_only", "right_only", "same", "link", "error"}
)
DIFF_STATUSES: frozenset[str] = frozenset({"diff_size", "diff_content", "type_mismatch"})

_FILE_ATTRIBUTE_REPARSE_POINT: int = FILE_ATTRIBUTE_REPARSE_POINT
_MAX_ERROR_LEN: int = 200
_PROC_MOUNTS_PATH: str = "/proc/mounts"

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

# 4-stage CWE-150 terminal escape / control sequence strippers (7-bit + safe 8-bit C1, F-10/F-15)
_ANSI_OSC_RE = re.compile(r"(?:\x1b\][^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)|\x9d[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c))")
_ANSI_DCS_RE = re.compile(r"(?:\x1bP[^\x1b\x9c]*(?:\x1b\\|\x9c|$)|\x90[^\x1b\x9c]*(?:\x1b\\|\x9c))")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[[0-?]*[ -/]*[@-~]|\x9b[0-9;?]+[@-~])")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_OR_TAB_RE = re.compile(r"[\t\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_WHITESPACE_RE = re.compile(r"\s+")

_SYMLINK_ERRNOS: frozenset[int] = frozenset(
    e for e in (errno.ELOOP, getattr(errno, "EMLINK", None)) if e is not None
)

__all__ = [
    "DEFAULT_EDGE_BYTES",
    "MAX_EDGE_BYTES",
    "DEFAULT_CHUNK_BYTES",
    "MAX_CHUNK_BYTES",
    "DEFAULT_MTIME_TOLERANCE_S",
    "DEFAULT_MAX_DEPTH",
    "DEFAULT_MAX_ENTRIES",
    "DEFAULT_MAX_WORKERS",
    "MAX_WORKERS_CAP",
    "DEFAULT_PROGRESS_INTERVAL_S",
    "VALID_COMPARE_MODES",
    "VALID_FILTER_KINDS",
    "DIFF_STATUSES",
    "FolderCompareOptions",
    "FolderCompareRow",
    "FolderCompareProgress",
    "FolderCompareResult",
    "compare_folders",
    "filter_compare_rows",
]


@dataclass(frozen=True, slots=True)
class FolderCompareOptions:
    """Immutable configuration contract for progressive folder comparison."""

    mode: str = "fast"
    edge_bytes: int = DEFAULT_EDGE_BYTES
    chunk_bytes: int = DEFAULT_CHUNK_BYTES
    mtime_tolerance_s: float = DEFAULT_MTIME_TOLERANCE_S
    follow_symlinks: bool = False
    case_sensitive: bool | None = None
    exclude_patterns: tuple[str, ...] = ()
    max_depth: int = DEFAULT_MAX_DEPTH
    max_entries: int = DEFAULT_MAX_ENTRIES
    max_workers: int = DEFAULT_MAX_WORKERS
    progress_interval_s: float = DEFAULT_PROGRESS_INTERVAL_S


@dataclass(frozen=True, slots=True)
class FolderCompareRow:
    """Immutable aligned comparison row for a single relative path."""

    rel_path: str
    status: str
    phase: str
    left_path: str | None
    right_path: str | None
    left_size: int | None
    right_size: int | None
    left_mtime: float | None
    right_mtime: float | None
    left_kind: str | None = None
    right_kind: str | None = None
    is_dir: bool = False
    is_link: bool = False
    is_binary_hint: bool = False
    error: str | None = None


@dataclass(frozen=True, slots=True)
class FolderCompareProgress:
    """Immutable monotonic progress snapshot delivered on the orchestrator thread."""

    phase: str
    discovered_entries: int
    verified_pairs: int
    total_pairs: int
    bytes_read: int
    zero_byte_skipped: int


@dataclass(frozen=True, slots=True)
class FolderCompareResult:
    """Immutable outcome of a folder comparison run."""

    left_root: str
    right_root: str
    mode: str
    rows: tuple[FolderCompareRow, ...]
    counts: dict[str, int]
    bytes_read: int
    zero_byte_skipped: int
    elapsed_s: float
    effective_workers: int
    truncated: bool = False
    cancelled: bool = False
    error: str | None = None


@dataclass(frozen=True, slots=True)
class _ScannedEntry:
    """Internal directory discovery metadata for one entry on one side."""

    rel_path: str
    abs_path: str
    kind: str  # "file" | "dir" | "link"
    is_dir: bool
    is_link: bool
    size: int | None
    mtime: float | None
    has_raw_children: bool = False


class _NonRegularFileError(OSError):
    """Internal signal when an opened descriptor is not a regular file."""


def _is_strict_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_finite_real(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_reparse_point(st: object) -> bool:
    return is_link_reparse_stat(st)


def _is_device_or_padded_unc(raw: str) -> bool:
    """Detect Windows device-UNC (\\\\.\\UNC\\..., \\\\?\\UNC\\...) and padded UNC paths."""
    lstripped = raw.lstrip()
    norm_slash = lstripped.replace("/", "\\")
    lower = norm_slash.lower()
    if lower.startswith(("\\\\.\\unc\\", "\\\\?\\unc\\")) or lower in {"\\\\.\\unc", "\\\\?\\unc"}:
        return True
    if raw != lstripped and norm_slash.startswith("\\\\"):
        return True
    return False


def _unescape_proc_mount_path(raw_mount: str) -> str:
    """Decode octal escape sequences (such as \\040 for space) from /proc/mounts."""
    return _OCTAL_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 8)), raw_mount)


def _read_linux_remote_mounts(mounts_path: str | Path | None = None) -> tuple[str, ...]:
    """Read Linux remote mount points from /proc/mounts without touching mount targets."""
    target_path = _PROC_MOUNTS_PATH if mounts_path is None else str(mounts_path)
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
    return tuple(mounts)


def _path_under_mounts(candidate: str, remote_mounts: Sequence[str]) -> bool:
    for mount in remote_mounts:
        try:
            if os.path.commonpath((candidate, mount)) == mount:
                return True
        except ValueError:
            continue
    return False


def _resolves_through_linux_remote_mount(raw: str, *, max_hops: int = 40) -> bool:
    """Walk POSIX components left-to-right, resolving symlinks before '..' and before touching remote mounts (F-11)."""
    remote_mounts = _read_linux_remote_mounts()
    if not remote_mounts:
        return False
    try:
        if os.path.isabs(raw):
            initial_path = raw
        else:
            initial_path = os.path.join(os.getcwd(), raw)
    except (OSError, ValueError):
        return True

    pending: list[str] = [p for p in initial_path.split(os.sep) if p]
    resolved_parts: list[str] = []
    hops = 0

    if _path_under_mounts(os.sep, remote_mounts):
        return True

    while pending:
        comp = pending.pop(0)
        if comp == ".":
            continue
        if comp == "..":
            if resolved_parts:
                resolved_parts.pop()
            cur_after_pop = os.sep + os.sep.join(resolved_parts)
            if _path_under_mounts(cur_after_pop, remote_mounts):
                return True
            continue

        nxt = os.sep + os.sep.join(resolved_parts + [comp])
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
            t_parts = [p for p in target.split(os.sep) if p]
            if target.startswith(os.sep):
                resolved_parts = []
            pending = t_parts + pending
            continue

        resolved_parts.append(comp)

    final_path = os.sep + os.sep.join(resolved_parts)
    return _path_under_mounts(final_path, remote_mounts)


def _sanitize_error_text(exc: BaseException | str) -> str:
    """Strip OSC/DCS/CSI/ESC escapes and C0/C1 control chars, collapse whitespace, cap at 200 chars."""
    raw = str(exc)
    if not raw and isinstance(exc, BaseException):
        raw = type(exc).__name__
    if not raw:
        return ""
    cleaned = _ANSI_OSC_RE.sub("", raw)
    cleaned = _ANSI_DCS_RE.sub("", cleaned)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_OR_TAB_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if not cleaned and isinstance(exc, BaseException):
        cleaned = type(exc).__name__
    return cleaned[:_MAX_ERROR_LEN]


def _validate_options(options: FolderCompareOptions) -> str | None:
    """Validate FolderCompareOptions bounds; return sanitized error string or None."""
    if not isinstance(options, FolderCompareOptions):
        return "Invalid options: expected FolderCompareOptions"
    if not isinstance(options.mode, str) or options.mode not in VALID_COMPARE_MODES:
        return _sanitize_error_text(
            f"Invalid compare mode: {options.mode!r}; expected one of {sorted(VALID_COMPARE_MODES)}"
        )
    if not _is_strict_int(options.chunk_bytes) or not (1 <= options.chunk_bytes <= MAX_CHUNK_BYTES):
        return _sanitize_error_text(
            f"Invalid chunk_bytes: {options.chunk_bytes!r}; expected integer in 1..{MAX_CHUNK_BYTES}"
        )
    if not _is_strict_int(options.edge_bytes) or not (0 <= options.edge_bytes <= MAX_EDGE_BYTES):
        return _sanitize_error_text(
            f"Invalid edge_bytes: {options.edge_bytes!r}; expected integer in 0..{MAX_EDGE_BYTES}"
        )
    if not _is_strict_int(options.max_depth) or options.max_depth < 0:
        return _sanitize_error_text(
            f"Invalid max_depth: {options.max_depth!r}; expected integer >= 0"
        )
    if not _is_strict_int(options.max_entries) or options.max_entries < 1:
        return _sanitize_error_text(
            f"Invalid max_entries: {options.max_entries!r}; expected integer >= 1"
        )
    if not _is_strict_int(options.max_workers) or options.max_workers < 1:
        return _sanitize_error_text(
            f"Invalid max_workers: {options.max_workers!r}; expected integer >= 1"
        )
    if not _is_finite_real(options.mtime_tolerance_s) or options.mtime_tolerance_s < 0.0:
        return _sanitize_error_text(
            f"Invalid mtime_tolerance_s: {options.mtime_tolerance_s!r}; expected finite float >= 0.0"
        )
    if not _is_finite_real(options.progress_interval_s) or options.progress_interval_s < 0.0:
        return _sanitize_error_text(
            f"Invalid progress_interval_s: {options.progress_interval_s!r}; expected finite float >= 0.0"
        )
    if not isinstance(options.follow_symlinks, bool):
        return "Invalid follow_symlinks: expected bool"
    if options.case_sensitive is not None and not isinstance(options.case_sensitive, bool):
        return "Invalid case_sensitive: expected bool or None"
    if not isinstance(options.exclude_patterns, (tuple, list)) or any(
        not isinstance(pat, str) for pat in options.exclude_patterns
    ):
        return "Invalid exclude_patterns: expected tuple of strings"
    return None


def _validate_root_dir(
    path: str | Path,
    *,
    is_remote_fn: Callable[[str | Path], bool] | None = None,
) -> tuple[str | None, bool, str | None]:
    """Validate comparison root directory and classify remote status fail-closed without raising."""
    if not is_valid_path_input(path):
        return (None, False, "Invalid root path: empty, whitespace-only, or contains NUL")

    raw = str(path)
    try:
        expanded = str(Path(raw).expanduser())
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return (None, False, _sanitize_error_text(exc) or "Failed to expand root path")

    if not is_valid_path_input(expanded):
        return (None, False, "Invalid expanded root path")

    is_remote = _is_device_or_padded_unc(raw) or _is_device_or_padded_unc(expanded)

    if is_remote_fn is not None:
        if not is_remote:
            try:
                if bool(is_remote_fn(path)):
                    is_remote = True
            except Exception:
                is_remote = True
        if not is_remote and expanded != raw:
            try:
                if bool(is_remote_fn(expanded)):
                    is_remote = True
            except Exception:
                is_remote = True
    else:
        if not is_remote:
            try:
                if is_network_path(raw) or (expanded != raw and is_network_path(expanded)):
                    is_remote = True
            except Exception:
                is_remote = True
        if not is_remote and sys.platform.startswith("linux"):
            if _resolves_through_linux_remote_mount(raw) or (
                expanded != raw and _resolves_through_linux_remote_mount(expanded)
            ):
                is_remote = True

    native = to_native_path(expanded)
    if not native:
        return (None, is_remote, "Invalid root path")

    try:
        st = os.stat(native)
    except (RuntimeError, ValueError) as exc:
        return (None, is_remote, _sanitize_error_text(exc))
    except OSError as exc:
        if is_denied_error(exc):
            return (None, is_remote, _sanitize_error_text(exc))
        plain = strip_local_extended_prefix(native)
        if not plain:
            return (None, is_remote, _sanitize_error_text(exc))
        try:
            st = os.stat(plain)
        except (PermissionError, OSError, RuntimeError, ValueError) as retry_exc:
            return (None, is_remote, _sanitize_error_text(retry_exc))

    if not stat.S_ISDIR(st.st_mode):
        return (None, is_remote, _sanitize_error_text(f"Root path is not a directory: {expanded}"))

    resolved_root = expanded
    if not is_remote and not os.path.isabs(expanded):
        try:
            resolved_root = os.path.abspath(expanded)
        except (OSError, ValueError):
            resolved_root = expanded
    return (resolved_root, is_remote, None)


def _dir_identity(st: os.stat_result, abs_path: str) -> tuple[int, int] | str:
    """Return inode identity (st_dev, st_ino) or canonical realpath fallback when st_ino == 0."""
    ino = getattr(st, "st_ino", 0)
    dev = getattr(st, "st_dev", 0)
    if ino:
        return (int(dev), int(ino))
    try:
        return os.path.realpath(to_native_path(abs_path))
    except (OSError, ValueError):
        return os.path.abspath(abs_path)


def _walk_tree_entries(
    root: str,
    side: str,
    options: FolderCompareOptions,
    *,
    cancel_event: threading.Event | None = None,
    on_discover: Callable[[int], None] | None = None,
) -> tuple[dict[str, _ScannedEntry], tuple[FolderCompareRow, ...], set[str], bool, bool]:
    """Iteratively walk one directory tree with os.scandir without opening file contents."""
    case_sensitive = (os.name != "nt") if options.case_sensitive is None else bool(options.case_sensitive)
    norm_patterns = tuple(
        (pat if case_sensitive else pat.casefold())
        for pat in options.exclude_patterns
        if pat
    )

    def _is_excluded(name: str, rel_path: str) -> bool:
        if not norm_patterns:
            return False
        cand_name = name if case_sensitive else name.casefold()
        cand_rel = rel_path if case_sensitive else rel_path.casefold()
        for pat in norm_patterns:
            if fnmatch.fnmatchcase(cand_name, pat) or fnmatch.fnmatchcase(cand_rel, pat):
                return True
        return False

    def _make_error_row(
        rel_path: str,
        abs_path: str,
        exc_or_msg: BaseException | str,
        *,
        is_dir: bool = False,
    ) -> FolderCompareRow:
        msg = _sanitize_error_text(exc_or_msg)
        kind = "dir" if is_dir else None
        if side == "left":
            return FolderCompareRow(
                rel_path=rel_path,
                status="error",
                phase="error",
                left_path=abs_path,
                right_path=None,
                left_size=None,
                right_size=None,
                left_mtime=None,
                right_mtime=None,
                left_kind=kind,
                right_kind=None,
                is_dir=is_dir,
                is_link=False,
                is_binary_hint=False,
                error=msg,
            )
        return FolderCompareRow(
            rel_path=rel_path,
            status="error",
            phase="error",
            left_path=None,
            right_path=abs_path,
            left_size=None,
            right_size=None,
            left_mtime=None,
            right_mtime=None,
            left_kind=None,
            right_kind=kind,
            is_dir=is_dir,
            is_link=False,
            is_binary_hint=False,
            error=msg,
        )

    entries_by_key: dict[str, _ScannedEntry] = {}
    error_rows: list[FolderCompareRow] = []
    errored_dir_keys: set[str] = set()
    total_counted = 0
    hit_max_entries = False
    hit_max_depth = False
    cancelled = False

    root_ancestors: frozenset[tuple[int, int] | str] = frozenset()
    if options.follow_symlinks:
        try:
            root_st = os.stat(to_native_path(root))
            root_ancestors = frozenset({_dir_identity(root_st, root)})
        except (PermissionError, OSError):
            try:
                root_ancestors = frozenset({os.path.realpath(to_native_path(root))})
            except (OSError, ValueError):
                root_ancestors = frozenset({os.path.abspath(root)})

    # Stack items: (cur_abs_dir, cur_rel_prefix, depth, dir_key, branch_ancestors) (F-14)
    stack: list[tuple[str, str, int, str | None, frozenset[tuple[int, int] | str]]] = [
        (root, "", 0, None, root_ancestors)
    ]

    while stack:
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True
            break

        cur_dir, cur_rel, depth, dir_key, branch_ancestors = stack.pop()
        raw_children: list[os.DirEntry[str]] = []
        try:
            native_dir = to_native_path(cur_dir)
            try:
                scandir_cm = os.scandir(native_dir)
            except OSError as exc:
                if is_denied_error(exc):
                    raise
                plain_dir = strip_local_extended_prefix(native_dir)
                if not plain_dir:
                    raise
                scandir_cm = os.scandir(plain_dir)
            with scandir_cm as it:
                for de in it:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
                    raw_children.append(de)
        except (PermissionError, OSError) as exc:
            if dir_key is not None:
                errored_dir_keys.add(dir_key)
            if total_counted >= options.max_entries:
                hit_max_entries = True
                break
            error_rows.append(_make_error_row(cur_rel, cur_dir, exc, is_dir=True))
            total_counted += 1
            if on_discover is not None:
                on_discover(total_counted)
            continue

        if cancelled:
            break

        # Mark directory non-empty whenever disk had raw children (even if excluded)
        if dir_key is not None and raw_children and dir_key in entries_by_key:
            prev_dir = entries_by_key[dir_key]
            entries_by_key[dir_key] = _ScannedEntry(
                rel_path=prev_dir.rel_path,
                abs_path=prev_dir.abs_path,
                kind=prev_dir.kind,
                is_dir=prev_dir.is_dir,
                is_link=prev_dir.is_link,
                size=prev_dir.size,
                mtime=prev_dir.mtime,
                has_raw_children=True,
            )

        # Deterministic lexicographical sort before key insertion (F-5)
        raw_children.sort(key=lambda d: d.name)

        subdirs_to_push: list[tuple[str, str, int, str, frozenset[tuple[int, int] | str]]] = []

        for de in raw_children:
            if cancel_event is not None and cancel_event.is_set():
                cancelled = True
                break

            name = de.name
            rel_path = f"{cur_rel}/{name}" if cur_rel else name

            if _is_excluded(name, rel_path):
                continue

            if total_counted >= options.max_entries:
                hit_max_entries = True
                break

            abs_path = os.path.join(cur_dir, name)

            try:
                is_link_entry = de.is_symlink()
                if not is_link_entry:
                    is_junction_fn = getattr(de, "is_junction", None)
                    if callable(is_junction_fn) and is_junction_fn():
                        is_link_entry = True
                lst: os.stat_result | None = None
                if not is_link_entry:
                    lst = de.stat(follow_symlinks=False)
                    if _is_reparse_point(lst):
                        is_link_entry = True
            except (PermissionError, OSError) as exc:
                error_rows.append(_make_error_row(rel_path, abs_path, exc))
                total_counted += 1
                if on_discover is not None:
                    on_discover(total_counted)
                continue

            should_descend = False
            dir_ident: tuple[int, int] | str | None = None

            if is_link_entry and not options.follow_symlinks:
                entry = _ScannedEntry(
                    rel_path=rel_path,
                    abs_path=abs_path,
                    kind="link",
                    is_dir=False,
                    is_link=True,
                    size=None,
                    mtime=None,
                )
            elif is_link_entry and options.follow_symlinks:
                try:
                    target_st = os.stat(to_native_path(abs_path))
                except (PermissionError, OSError) as exc:
                    error_rows.append(_make_error_row(rel_path, abs_path, exc))
                    total_counted += 1
                    if on_discover is not None:
                        on_discover(total_counted)
                    continue
                t_mode = target_st.st_mode
                if stat.S_ISDIR(t_mode):
                    ident = _dir_identity(target_st, abs_path)
                    if ident in branch_ancestors:
                        entry = _ScannedEntry(
                            rel_path=rel_path,
                            abs_path=abs_path,
                            kind="link",
                            is_dir=False,
                            is_link=True,
                            size=None,
                            mtime=None,
                        )
                    else:
                        entry = _ScannedEntry(
                            rel_path=rel_path,
                            abs_path=abs_path,
                            kind="dir",
                            is_dir=True,
                            is_link=False,
                            size=None,
                            mtime=float(target_st.st_mtime),
                        )
                        should_descend = True
                        dir_ident = ident
                elif stat.S_ISREG(t_mode):
                    entry = _ScannedEntry(
                        rel_path=rel_path,
                        abs_path=abs_path,
                        kind="file",
                        is_dir=False,
                        is_link=False,
                        size=int(target_st.st_size),
                        mtime=float(target_st.st_mtime),
                    )
                else:
                    error_rows.append(_make_error_row(rel_path, abs_path, "Unsupported special file"))
                    total_counted += 1
                    if on_discover is not None:
                        on_discover(total_counted)
                    continue
            else:
                assert lst is not None
                l_mode = lst.st_mode
                if stat.S_ISDIR(l_mode):
                    entry = _ScannedEntry(
                        rel_path=rel_path,
                        abs_path=abs_path,
                        kind="dir",
                        is_dir=True,
                        is_link=False,
                        size=None,
                        mtime=float(lst.st_mtime),
                    )
                    if options.follow_symlinks:
                        ident = _dir_identity(lst, abs_path)
                        if ident not in branch_ancestors:
                            should_descend = True
                            dir_ident = ident
                    else:
                        should_descend = True
                elif stat.S_ISREG(l_mode):
                    entry = _ScannedEntry(
                        rel_path=rel_path,
                        abs_path=abs_path,
                        kind="file",
                        is_dir=False,
                        is_link=False,
                        size=int(lst.st_size),
                        mtime=float(lst.st_mtime),
                    )
                else:
                    # FIFO, socket, block/char device, etc. (F-2)
                    error_rows.append(_make_error_row(rel_path, abs_path, "Unsupported special file"))
                    total_counted += 1
                    if on_discover is not None:
                        on_discover(total_counted)
                    continue

            key = rel_path if case_sensitive else rel_path.casefold()
            if key in entries_by_key:
                # Lexicographically smallest exact rel_path is already kept (F-5)
                error_rows.append(
                    _make_error_row(
                        rel_path,
                        abs_path,
                        "Case-insensitive path collision",
                        is_dir=entry.is_dir,
                    )
                )
                total_counted += 1
                if on_discover is not None:
                    on_discover(total_counted)
                continue

            entries_by_key[key] = entry
            total_counted += 1
            if on_discover is not None:
                on_discover(total_counted)

            if should_descend:
                if depth >= options.max_depth:
                    hit_max_depth = True
                else:
                    child_ancestors = (
                        branch_ancestors | {dir_ident}
                        if (options.follow_symlinks and dir_ident is not None)
                        else branch_ancestors
                    )
                    subdirs_to_push.append((abs_path, rel_path, depth + 1, key, child_ancestors))

        if cancelled or hit_max_entries:
            break

        for sub_item in reversed(subdirs_to_push):
            stack.append(sub_item)

    return (entries_by_key, tuple(error_rows), errored_dir_keys, hit_max_entries or hit_max_depth, cancelled)


def _open_regular_file(
    path: str,
    *,
    follow_symlinks: bool,
) -> tuple[BinaryIO, os.stat_result]:
    """Open a regular file safely with O_NOFOLLOW/O_NONBLOCK and fstat S_ISREG validation."""
    native = to_native_path(path)
    if not native:
        raise OSError(errno.EINVAL, "Invalid file path")

    open_target = native
    if os.name == "nt":
        if not follow_symlinks:
            try:
                lst = os.lstat(open_target)
            except OSError as exc:
                if is_denied_error(exc):
                    raise
                plain = strip_local_extended_prefix(open_target)
                if not plain:
                    raise
                lst = os.lstat(plain)
                open_target = plain
            if _is_reparse_point(lst) or stat.S_ISLNK(lst.st_mode):
                raise OSError(errno.ELOOP, "Symbolic link or reparse point")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    else:
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)
        if not follow_symlinks:
            flags |= getattr(os, "O_NOFOLLOW", 0)

    try:
        fd = os.open(open_target, flags)
    except OSError as exc:
        if (
            open_target != native
            or is_denied_error(exc)
            or getattr(exc, "errno", None) in _SYMLINK_ERRNOS
        ):
            raise
        plain = strip_local_extended_prefix(native)
        if not plain:
            raise
        fd = os.open(plain, flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise _NonRegularFileError("Unsupported special file")
        fh = os.fdopen(fd, "rb", buffering=0)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        raise
    return (fh, st)


def _read_exact(fh: BinaryIO, n: int) -> bytes:
    """Read up to n bytes from a raw unbuffered file descriptor without extra read-ahead."""
    if n <= 0:
        return b""
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        part = fh.read(remaining)
        if part is None:
            raise OSError(errno.EAGAIN, "Non-blocking read returned no data")
        if not part:
            break
        chunks.append(part)
        remaining -= len(part)
    if not chunks:
        return b""
    return chunks[0] if len(chunks) == 1 else b"".join(chunks)


def _triage_file_pair_tier0(
    rel_path: str,
    left: _ScannedEntry,
    right: _ScannedEntry,
    options: FolderCompareOptions,
) -> FolderCompareRow | None:
    """Single-source-of-truth Tier 0 zero-byte metadata triage (returns row or None if I/O needed)."""
    if (left.is_link or right.is_link) and not options.follow_symlinks:
        return FolderCompareRow(
            rel_path=rel_path,
            status="link",
            phase="link",
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=left.size,
            right_size=right.size,
            left_mtime=left.mtime,
            right_mtime=right.mtime,
            left_kind=left.kind,
            right_kind=right.kind,
            is_dir=False,
            is_link=True,
            is_binary_hint=False,
            error=None,
        )
    if left.size != right.size:
        return FolderCompareRow(
            rel_path=rel_path,
            status="diff_size",
            phase="size-0B",
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=left.size,
            right_size=right.size,
            left_mtime=left.mtime,
            right_mtime=right.mtime,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        )
    if left.size == 0:
        return FolderCompareRow(
            rel_path=rel_path,
            status="same",
            phase="meta-0B",
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=0,
            right_size=0,
            left_mtime=left.mtime,
            right_mtime=right.mtime,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        )
    if options.mode == "size_only":
        return FolderCompareRow(
            rel_path=rel_path,
            status="same",
            phase="meta-0B",
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=left.size,
            right_size=right.size,
            left_mtime=left.mtime,
            right_mtime=right.mtime,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        )
    if (
        options.mode == "fast"
        and left.mtime is not None
        and right.mtime is not None
        and abs(left.mtime - right.mtime) <= options.mtime_tolerance_s
    ):
        return FolderCompareRow(
            rel_path=rel_path,
            status="same",
            phase="meta-0B",
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=left.size,
            right_size=right.size,
            left_mtime=left.mtime,
            right_mtime=right.mtime,
            left_kind="file",
            right_kind="file",
            is_dir=False,
            is_link=False,
            is_binary_hint=False,
            error=None,
        )
    return None


def _compare_file_pair(
    rel_path: str,
    left: _ScannedEntry,
    right: _ScannedEntry,
    options: FolderCompareOptions,
    *,
    cancel_event: threading.Event | None = None,
) -> tuple[FolderCompareRow | None, int, bool]:
    """Execute 3-tier progressive comparison on a paired regular-file entry."""
    if cancel_event is not None and cancel_event.is_set():
        return (None, 0, False)

    tier0_row = _triage_file_pair_tier0(rel_path, left, right, options)
    if tier0_row is not None:
        return (tier0_row, 0, True)

    def _row(
        status: str,
        phase: str,
        *,
        left_size: int | None = left.size,
        right_size: int | None = right.size,
        left_mtime: float | None = left.mtime,
        right_mtime: float | None = right.mtime,
        left_kind: str | None = left.kind,
        right_kind: str | None = right.kind,
        is_link: bool = False,
        is_binary_hint: bool = False,
        error: str | None = None,
    ) -> FolderCompareRow:
        return FolderCompareRow(
            rel_path=rel_path,
            status=status,
            phase=phase,
            left_path=left.abs_path,
            right_path=right.abs_path,
            left_size=left_size,
            right_size=right_size,
            left_mtime=left_mtime,
            right_mtime=right_mtime,
            left_kind=left_kind,
            right_kind=right_kind,
            is_dir=False,
            is_link=is_link,
            is_binary_hint=is_binary_hint,
            error=error,
        )

    # Descriptor-safe open + Tier 1/2 progressive verification
    bytes_read = 0
    binary_hint = False
    sampled_binary = False
    left_fh: BinaryIO | None = None
    right_fh: BinaryIO | None = None
    opening_side = "left"

    try:
        opening_side = "left"
        left_fh, st_l = _open_regular_file(left.abs_path, follow_symlinks=options.follow_symlinks)
        opening_side = "right"
        right_fh, st_r = _open_regular_file(right.abs_path, follow_symlinks=options.follow_symlinks)
        opening_side = "both"

        live_l = int(st_l.st_size)
        live_r = int(st_r.st_size)
        live_mtime_l = float(st_l.st_mtime)
        live_mtime_r = float(st_r.st_mtime)

        if live_l != live_r:
            return (
                _row(
                    "diff_size",
                    "size-0B",
                    left_size=live_l,
                    right_size=live_r,
                    left_mtime=live_mtime_l,
                    right_mtime=live_mtime_r,
                ),
                0,
                False,
            )

        if live_l == 0:
            return (
                _row(
                    "same",
                    "meta-0B",
                    left_size=0,
                    right_size=0,
                    left_mtime=live_mtime_l,
                    right_mtime=live_mtime_r,
                ),
                0,
                False,
            )

        live_size = live_l
        edge = options.edge_bytes

        def _refresh_sizes() -> tuple[int, int]:
            assert left_fh is not None and right_fh is not None
            cur_l = int(os.fstat(left_fh.fileno()).st_size)
            cur_r = int(os.fstat(right_fh.fileno()).st_size)
            return (cur_l, cur_r)

        # Tier 1: bounded head-and-tail edge probe
        if edge > 0 and live_size > 2 * edge:
            if cancel_event is not None and cancel_event.is_set():
                return (None, bytes_read, False)

            head_l = _read_exact(left_fh, edge)
            head_r = _read_exact(right_fh, edge)
            bytes_read += len(head_l) + len(head_r)
            sampled_binary = True
            if b"\x00" in head_l or b"\x00" in head_r:
                binary_hint = True

            if len(head_l) != edge or len(head_r) != edge:
                cur_l, cur_r = _refresh_sizes()
                return (
                    _row(
                        "diff_size",
                        "size-0B",
                        left_size=cur_l,
                        right_size=cur_r,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            if head_l != head_r:
                return (
                    _row(
                        "diff_content",
                        "edge-4K",
                        left_size=live_size,
                        right_size=live_size,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            if cancel_event is not None and cancel_event.is_set():
                return (None, bytes_read, False)

            tail_offset = live_size - edge
            left_fh.seek(tail_offset)
            right_fh.seek(tail_offset)

            tail_l = _read_exact(left_fh, edge)
            tail_r = _read_exact(right_fh, edge)
            bytes_read += len(tail_l) + len(tail_r)
            if not binary_hint and (b"\x00" in tail_l or b"\x00" in tail_r):
                binary_hint = True

            if len(tail_l) != edge or len(tail_r) != edge:
                cur_l, cur_r = _refresh_sizes()
                return (
                    _row(
                        "diff_size",
                        "size-0B",
                        left_size=cur_l,
                        right_size=cur_r,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            if tail_l != tail_r:
                return (
                    _row(
                        "diff_content",
                        "edge-4K",
                        left_size=live_size,
                        right_size=live_size,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            left_fh.seek(edge)
            right_fh.seek(edge)
            remaining = live_size - 2 * edge
        else:
            remaining = live_size

        # Tier 2: bounded chunk_bytes short-circuit streaming
        chunk_size = options.chunk_bytes
        while remaining > 0:
            if cancel_event is not None and cancel_event.is_set():
                return (None, bytes_read, False)

            to_read = chunk_size if remaining > chunk_size else remaining
            chunk_l = _read_exact(left_fh, to_read)
            chunk_r = _read_exact(right_fh, to_read)
            bytes_read += len(chunk_l) + len(chunk_r)

            if not sampled_binary:
                sampled_binary = True
                if b"\x00" in chunk_l or b"\x00" in chunk_r:
                    binary_hint = True

            if len(chunk_l) != to_read or len(chunk_r) != to_read:
                cur_l, cur_r = _refresh_sizes()
                return (
                    _row(
                        "diff_size",
                        "size-0B",
                        left_size=cur_l,
                        right_size=cur_r,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            if chunk_l != chunk_r:
                return (
                    _row(
                        "diff_content",
                        "chunk-64K",
                        left_size=live_size,
                        right_size=live_size,
                        left_mtime=live_mtime_l,
                        right_mtime=live_mtime_r,
                        is_binary_hint=binary_hint,
                    ),
                    bytes_read,
                    False,
                )

            remaining -= to_read

        # Post-read live size stability verification (F-2)
        post_l, post_r = _refresh_sizes()
        if post_l != live_size or post_r != live_size:
            return (
                _row(
                    "diff_size",
                    "size-0B",
                    left_size=post_l,
                    right_size=post_r,
                    left_mtime=live_mtime_l,
                    right_mtime=live_mtime_r,
                    is_binary_hint=binary_hint,
                ),
                bytes_read,
                False,
            )

        return (
            _row(
                "same",
                "chunk-64K",
                left_size=live_size,
                right_size=live_size,
                left_mtime=live_mtime_l,
                right_mtime=live_mtime_r,
                is_binary_hint=binary_hint,
            ),
            bytes_read,
            False,
        )

    except _NonRegularFileError as exc:
        return (
            _row("error", "error", is_binary_hint=binary_hint, error=_sanitize_error_text(exc)),
            bytes_read,
            False,
        )
    except (PermissionError, OSError) as exc:
        if getattr(exc, "errno", None) in _SYMLINK_ERRNOS and not options.follow_symlinks:
            l_kind = "link" if opening_side == "left" else left.kind
            r_kind = "link" if opening_side == "right" else right.kind
            return (
                _row("link", "link", left_kind=l_kind, right_kind=r_kind, is_link=True),
                bytes_read,
                False,
            )
        return (
            _row("error", "error", is_binary_hint=binary_hint, error=_sanitize_error_text(exc)),
            bytes_read,
            False,
        )
    finally:
        if left_fh is not None:
            try:
                left_fh.close()
            except OSError:
                pass
        if right_fh is not None:
            try:
                right_fh.close()
            except OSError:
                pass


def _empty_counts() -> dict[str, int]:
    return {
        "all": 0,
        "diff": 0,
        "diff_size": 0,
        "diff_content": 0,
        "type_mismatch": 0,
        "left_only": 0,
        "right_only": 0,
        "same": 0,
        "link": 0,
        "error": 0,
    }


def _compute_counts(rows: Sequence[FolderCompareRow]) -> dict[str, int]:
    counts = _empty_counts()
    counts["all"] = len(rows)
    for row in rows:
        st = row.status
        if st in counts:
            counts[st] += 1
        if st in DIFF_STATUSES:
            counts["diff"] += 1
    return counts


def _is_under_pruned(key: str, pruned_dir_keys: set[str]) -> bool:
    """Return True if key is a strict descendant matching pruned_key + '/'."""
    if not pruned_dir_keys:
        return False
    pos = key.find("/")
    while pos != -1:
        if key[:pos] in pruned_dir_keys:
            return True
        pos = key.find("/", pos + 1)
    return False


def _mark_ancestor_dirs(key: str, out: set[str]) -> None:
    pos = key.find("/")
    while pos != -1:
        out.add(key[:pos])
        pos = key.find("/", pos + 1)


def compare_folders(
    left_root: str | Path,
    right_root: str | Path,
    options: FolderCompareOptions | None = None,
    *,
    cancel_event: threading.Event | None = None,
    on_progress: Callable[[FolderCompareProgress], None] | None = None,
    is_remote_fn: Callable[[str | Path], bool] | None = None,
) -> FolderCompareResult:
    """Compare two directories progressively with bounded I/O, safety guards, and telemetry."""
    t0 = time.perf_counter()
    opts = FolderCompareOptions() if options is None else options

    raw_left = "" if left_root is None else str(left_root)
    raw_right = "" if right_root is None else str(right_root)
    mode_str = opts.mode if isinstance(opts, FolderCompareOptions) and isinstance(opts.mode, str) else ""

    opt_err = _validate_options(opts)
    if opt_err is not None:
        return FolderCompareResult(
            left_root=raw_left,
            right_root=raw_right,
            mode=mode_str,
            rows=(),
            counts=_empty_counts(),
            bytes_read=0,
            zero_byte_skipped=0,
            elapsed_s=max(0.0, time.perf_counter() - t0),
            effective_workers=1,
            truncated=False,
            cancelled=False,
            error=opt_err,
        )

    resolved_left, left_remote, left_err = _validate_root_dir(left_root, is_remote_fn=is_remote_fn)
    if left_err is not None or resolved_left is None:
        return FolderCompareResult(
            left_root=raw_left,
            right_root=raw_right,
            mode=opts.mode,
            rows=(),
            counts=_empty_counts(),
            bytes_read=0,
            zero_byte_skipped=0,
            elapsed_s=max(0.0, time.perf_counter() - t0),
            effective_workers=1,
            truncated=False,
            cancelled=False,
            error=_sanitize_error_text(f"Left root: {left_err or 'Invalid root directory'}"),
        )

    resolved_right, right_remote, right_err = _validate_root_dir(right_root, is_remote_fn=is_remote_fn)
    if right_err is not None or resolved_right is None:
        return FolderCompareResult(
            left_root=resolved_left,
            right_root=raw_right,
            mode=opts.mode,
            rows=(),
            counts=_empty_counts(),
            bytes_read=0,
            zero_byte_skipped=0,
            elapsed_s=max(0.0, time.perf_counter() - t0),
            effective_workers=1,
            truncated=False,
            cancelled=False,
            error=_sanitize_error_text(f"Right root: {right_err or 'Invalid root directory'}"),
        )

    effective_workers = (
        1
        if (left_remote or right_remote)
        else min(MAX_WORKERS_CAP, max(1, int(opts.max_workers)))
    )

    last_emit_ts = -1.0
    max_discovered_emitted = 0

    def _emit_progress(
        phase: str,
        *,
        discovered_entries: int,
        verified_pairs: int,
        total_pairs: int,
        bytes_read: int,
        zero_byte_skipped: int,
        force: bool = False,
    ) -> None:
        nonlocal last_emit_ts, max_discovered_emitted
        if on_progress is None:
            return
        now = time.perf_counter()
        if not force and last_emit_ts >= 0.0 and (now - last_emit_ts) < opts.progress_interval_s:
            return
        last_emit_ts = now
        if discovered_entries > max_discovered_emitted:
            max_discovered_emitted = discovered_entries
        snap = FolderCompareProgress(
            phase=phase,
            discovered_entries=max_discovered_emitted,
            verified_pairs=verified_pairs,
            total_pairs=total_pairs,
            bytes_read=bytes_read,
            zero_byte_skipped=zero_byte_skipped,
        )
        try:
            on_progress(snap)
        except Exception:
            pass

    # Pre-cancelled fast exit
    if cancel_event is not None and cancel_event.is_set():
        _emit_progress(
            "done",
            discovered_entries=0,
            verified_pairs=0,
            total_pairs=0,
            bytes_read=0,
            zero_byte_skipped=0,
            force=True,
        )
        return FolderCompareResult(
            left_root=resolved_left,
            right_root=resolved_right,
            mode=opts.mode,
            rows=(),
            counts=_empty_counts(),
            bytes_read=0,
            zero_byte_skipped=0,
            elapsed_s=max(0.0, time.perf_counter() - t0),
            effective_workers=effective_workers,
            truncated=False,
            cancelled=True,
            error=None,
        )

    _emit_progress(
        "walk",
        discovered_entries=0,
        verified_pairs=0,
        total_pairs=0,
        bytes_read=0,
        zero_byte_skipped=0,
        force=True,
    )

    # Walk both trees (sequential when effective_workers == 1, parallel with orchestrator polling when >= 2)
    if effective_workers == 1:
        disc_counts = [0, 0]

        def _on_left_disc(n: int) -> None:
            disc_counts[0] = n
            _emit_progress(
                "walk",
                discovered_entries=disc_counts[0] + disc_counts[1],
                verified_pairs=0,
                total_pairs=0,
                bytes_read=0,
                zero_byte_skipped=0,
            )

        def _on_right_disc(n: int) -> None:
            disc_counts[1] = n
            _emit_progress(
                "walk",
                discovered_entries=disc_counts[0] + disc_counts[1],
                verified_pairs=0,
                total_pairs=0,
                bytes_read=0,
                zero_byte_skipped=0,
            )

        left_entries, left_errors, left_err_dirs, left_trunc, left_cancel = _walk_tree_entries(
            resolved_left,
            "left",
            opts,
            cancel_event=cancel_event,
            on_discover=_on_left_disc if on_progress is not None else None,
        )
        if left_cancel or (cancel_event is not None and cancel_event.is_set()):
            right_entries: dict[str, _ScannedEntry] = {}
            right_errors: tuple[FolderCompareRow, ...] = ()
            right_err_dirs: set[str] = set()
            right_trunc = False
            right_cancel = True
        else:
            right_entries, right_errors, right_err_dirs, right_trunc, right_cancel = _walk_tree_entries(
                resolved_right,
                "right",
                opts,
                cancel_event=cancel_event,
                on_discover=_on_right_disc if on_progress is not None else None,
            )
    else:
        disc_lock = threading.Lock()
        disc_counts = [0, 0]

        def _worker_left_disc(n: int) -> None:
            with disc_lock:
                disc_counts[0] = n

        def _worker_right_disc(n: int) -> None:
            with disc_lock:
                disc_counts[1] = n

        walk_exec = ThreadPoolExecutor(max_workers=2)
        try:
            fut_l = walk_exec.submit(
                _walk_tree_entries,
                resolved_left,
                "left",
                opts,
                cancel_event=cancel_event,
                on_discover=_worker_left_disc if on_progress is not None else None,
            )
            fut_r = walk_exec.submit(
                _walk_tree_entries,
                resolved_right,
                "right",
                opts,
                cancel_event=cancel_event,
                on_discover=_worker_right_disc if on_progress is not None else None,
            )
            pending_walk: set[Future[object]] = {fut_l, fut_r}
            poll_slice = max(0.01, min(0.05, opts.progress_interval_s if opts.progress_interval_s > 0.0 else 0.01))
            while pending_walk:
                _, pending_walk = wait(pending_walk, timeout=poll_slice, return_when=FIRST_COMPLETED)
                if on_progress is not None:
                    with disc_lock:
                        cur_disc = disc_counts[0] + disc_counts[1]
                    _emit_progress(
                        "walk",
                        discovered_entries=cur_disc,
                        verified_pairs=0,
                        total_pairs=0,
                        bytes_read=0,
                        zero_byte_skipped=0,
                    )
            left_entries, left_errors, left_err_dirs, left_trunc, left_cancel = fut_l.result()
            right_entries, right_errors, right_err_dirs, right_trunc, right_cancel = fut_r.result()
        finally:
            walk_exec.shutdown(wait=True, cancel_futures=True)

    # Surface root-level (rel_path == "") scandir failures (e.g. chmod 000 root) as top-level error (F-13)
    for side_label, side_errs in (("Left root", left_errors), ("Right root", right_errors)):
        for err_row in side_errs:
            if err_row.rel_path == "" and err_row.is_dir:
                return FolderCompareResult(
                    left_root=resolved_left,
                    right_root=resolved_right,
                    mode=opts.mode,
                    rows=(),
                    counts=_empty_counts(),
                    bytes_read=0,
                    zero_byte_skipped=0,
                    elapsed_s=max(0.0, time.perf_counter() - t0),
                    effective_workers=effective_workers,
                    truncated=False,
                    cancelled=False,
                    error=_sanitize_error_text(f"{side_label}: {err_row.error or 'Unable to read root directory'}"),
                )

    discovered_entries = max(
        max_discovered_emitted,
        len(left_entries) + len(left_errors) + len(right_entries) + len(right_errors),
    )
    truncated = left_trunc or right_trunc
    cancelled = left_cancel or right_cancel or (cancel_event is not None and cancel_event.is_set())

    case_sensitive = (os.name != "nt") if opts.case_sensitive is None else bool(opts.case_sensitive)

    # Pass 1: Identify pruned directory keys (type_mismatch or link-vs-dir)
    pruned_dir_keys: set[str] = set()
    shared_keys = left_entries.keys() & right_entries.keys()
    for key in shared_keys:
        l_ent = left_entries[key]
        r_ent = right_entries[key]
        if l_ent.is_link or r_ent.is_link:
            if l_ent.is_dir or r_ent.is_dir:
                pruned_dir_keys.add(key)
        elif l_ent.is_dir != r_ent.is_dir:
            pruned_dir_keys.add(key)

    # Collect non-pruned walk error rows and track ancestor dirs that have non-pruned descendants
    rows: list[FolderCompareRow] = []
    left_dirs_with_descendants: set[str] = set()
    right_dirs_with_descendants: set[str] = set()

    for err_row in left_errors:
        err_key = err_row.rel_path if case_sensitive else err_row.rel_path.casefold()
        if not _is_under_pruned(err_key, pruned_dir_keys):
            rows.append(err_row)
            if err_key:
                _mark_ancestor_dirs(err_key, left_dirs_with_descendants)

    for err_row in right_errors:
        err_key = err_row.rel_path if case_sensitive else err_row.rel_path.casefold()
        if not _is_under_pruned(err_key, pruned_dir_keys):
            rows.append(err_row)
            if err_key:
                _mark_ancestor_dirs(err_key, right_dirs_with_descendants)

    for key in left_entries:
        if not _is_under_pruned(key, pruned_dir_keys):
            _mark_ancestor_dirs(key, left_dirs_with_descendants)

    for key in right_entries:
        if not _is_under_pruned(key, pruned_dir_keys):
            _mark_ancestor_dirs(key, right_dirs_with_descendants)

    # Pass 2: Align entries, classify one-sided/link/type_mismatch, run Tier 0 triage
    verify_candidates: list[tuple[str, _ScannedEntry, _ScannedEntry]] = []
    total_pairs = 0
    verified_pairs = 0
    zero_byte_skipped = 0
    bytes_read = 0

    all_keys = sorted(left_entries.keys() | right_entries.keys())
    for key in all_keys:
        if _is_under_pruned(key, pruned_dir_keys):
            continue

        l_ent = left_entries.get(key)
        r_ent = right_entries.get(key)

        if l_ent is not None and r_ent is None:
            if l_ent.is_link:
                rows.append(
                    FolderCompareRow(
                        rel_path=l_ent.rel_path,
                        status="link",
                        phase="link",
                        left_path=l_ent.abs_path,
                        right_path=None,
                        left_size=l_ent.size,
                        right_size=None,
                        left_mtime=l_ent.mtime,
                        right_mtime=None,
                        left_kind="link",
                        right_kind=None,
                        is_dir=False,
                        is_link=True,
                        is_binary_hint=False,
                        error=None,
                    )
                )
            elif l_ent.is_dir:
                if key not in left_err_dirs and key not in left_dirs_with_descendants and not l_ent.has_raw_children:
                    rows.append(
                        FolderCompareRow(
                            rel_path=l_ent.rel_path,
                            status="left_only",
                            phase="meta-0B",
                            left_path=l_ent.abs_path,
                            right_path=None,
                            left_size=None,
                            right_size=None,
                            left_mtime=l_ent.mtime,
                            right_mtime=None,
                            left_kind="dir",
                            right_kind=None,
                            is_dir=True,
                            is_link=False,
                            is_binary_hint=False,
                            error=None,
                        )
                    )
            else:
                rows.append(
                    FolderCompareRow(
                        rel_path=l_ent.rel_path,
                        status="left_only",
                        phase="meta-0B",
                        left_path=l_ent.abs_path,
                        right_path=None,
                        left_size=l_ent.size,
                        right_size=None,
                        left_mtime=l_ent.mtime,
                        right_mtime=None,
                        left_kind="file",
                        right_kind=None,
                        is_dir=False,
                        is_link=False,
                        is_binary_hint=False,
                        error=None,
                    )
                )
            continue

        if r_ent is not None and l_ent is None:
            if r_ent.is_link:
                rows.append(
                    FolderCompareRow(
                        rel_path=r_ent.rel_path,
                        status="link",
                        phase="link",
                        left_path=None,
                        right_path=r_ent.abs_path,
                        left_size=None,
                        right_size=r_ent.size,
                        left_mtime=None,
                        right_mtime=r_ent.mtime,
                        left_kind=None,
                        right_kind="link",
                        is_dir=False,
                        is_link=True,
                        is_binary_hint=False,
                        error=None,
                    )
                )
            elif r_ent.is_dir:
                if key not in right_err_dirs and key not in right_dirs_with_descendants and not r_ent.has_raw_children:
                    rows.append(
                        FolderCompareRow(
                            rel_path=r_ent.rel_path,
                            status="right_only",
                            phase="meta-0B",
                            left_path=None,
                            right_path=r_ent.abs_path,
                            left_size=None,
                            right_size=None,
                            left_mtime=None,
                            right_mtime=r_ent.mtime,
                            left_kind=None,
                            right_kind="dir",
                            is_dir=True,
                            is_link=False,
                            is_binary_hint=False,
                            error=None,
                        )
                    )
            else:
                rows.append(
                    FolderCompareRow(
                        rel_path=r_ent.rel_path,
                        status="right_only",
                        phase="meta-0B",
                        left_path=None,
                        right_path=r_ent.abs_path,
                        left_size=None,
                        right_size=r_ent.size,
                        left_mtime=None,
                        right_mtime=r_ent.mtime,
                        left_kind=None,
                        right_kind="file",
                        is_dir=False,
                        is_link=False,
                        is_binary_hint=False,
                        error=None,
                    )
                )
            continue

        assert l_ent is not None and r_ent is not None
        display_rel = l_ent.rel_path  # Left-side display casing on cross-side match (F-5)

        if l_ent.is_link or r_ent.is_link:
            rows.append(
                FolderCompareRow(
                    rel_path=display_rel,
                    status="link",
                    phase="link",
                    left_path=l_ent.abs_path,
                    right_path=r_ent.abs_path,
                    left_size=l_ent.size,
                    right_size=r_ent.size,
                    left_mtime=l_ent.mtime,
                    right_mtime=r_ent.mtime,
                    left_kind=l_ent.kind,
                    right_kind=r_ent.kind,
                    is_dir=False,
                    is_link=True,
                    is_binary_hint=False,
                    error=None,
                )
            )
            continue

        if l_ent.is_dir and r_ent.is_dir:
            # Shared directory: traversed only (no row emitted)
            continue

        if l_ent.is_dir != r_ent.is_dir:
            rows.append(
                FolderCompareRow(
                    rel_path=display_rel,
                    status="type_mismatch",
                    phase="meta-0B",
                    left_path=l_ent.abs_path,
                    right_path=r_ent.abs_path,
                    left_size=l_ent.size,
                    right_size=r_ent.size,
                    left_mtime=l_ent.mtime,
                    right_mtime=r_ent.mtime,
                    left_kind=l_ent.kind,
                    right_kind=r_ent.kind,
                    is_dir=False,
                    is_link=False,
                    is_binary_hint=False,
                    error=None,
                )
            )
            continue

        # Paired regular files: single-source-of-truth Tier 0 triage immediately (0 B read)
        total_pairs += 1
        tier0_row = _triage_file_pair_tier0(display_rel, l_ent, r_ent, opts)
        if tier0_row is not None:
            rows.append(tier0_row)
            verified_pairs += 1
            zero_byte_skipped += 1
        else:
            verify_candidates.append((display_rel, l_ent, r_ent))

    # Tier 1/2 verification (bounded in-flight window when effective_workers >= 2)
    if verify_candidates and not cancelled:
        _emit_progress(
            "verify",
            discovered_entries=discovered_entries,
            verified_pairs=verified_pairs,
            total_pairs=total_pairs,
            bytes_read=bytes_read,
            zero_byte_skipped=zero_byte_skipped,
            force=True,
        )

        if effective_workers == 1:
            for rel_p, l_ent, r_ent in verify_candidates:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                row, pair_bytes, pair_skipped = _compare_file_pair(
                    rel_p,
                    l_ent,
                    r_ent,
                    opts,
                    cancel_event=cancel_event,
                )
                bytes_read += pair_bytes
                if row is None:
                    cancelled = True
                    break
                rows.append(row)
                verified_pairs += 1
                if pair_skipped:
                    zero_byte_skipped += 1
                _emit_progress(
                    "verify",
                    discovered_entries=discovered_entries,
                    verified_pairs=verified_pairs,
                    total_pairs=total_pairs,
                    bytes_read=bytes_read,
                    zero_byte_skipped=zero_byte_skipped,
                )
        else:
            max_in_flight = effective_workers * 4
            cand_iter = iter(verify_candidates)
            in_flight: set[Future[tuple[FolderCompareRow | None, int, bool]]] = set()
            exhausted = False
            executor = ThreadPoolExecutor(max_workers=effective_workers)
            try:
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        cancelled = True
                        break
                    while not exhausted and len(in_flight) < max_in_flight:
                        if cancel_event is not None and cancel_event.is_set():
                            cancelled = True
                            break
                        nxt = next(cand_iter, None)
                        if nxt is None:
                            exhausted = True
                            break
                        rel_p, l_ent, r_ent = nxt
                        in_flight.add(
                            executor.submit(
                                _compare_file_pair,
                                rel_p,
                                l_ent,
                                r_ent,
                                opts,
                                cancel_event=cancel_event,
                            )
                        )
                    if cancelled or not in_flight:
                        break
                    done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                    for fut in done:
                        row, pair_bytes, pair_skipped = fut.result()
                        bytes_read += pair_bytes
                        if row is None:
                            cancelled = True
                        else:
                            rows.append(row)
                            verified_pairs += 1
                            if pair_skipped:
                                zero_byte_skipped += 1
                    _emit_progress(
                        "verify",
                        discovered_entries=discovered_entries,
                        verified_pairs=verified_pairs,
                        total_pairs=total_pairs,
                        bytes_read=bytes_read,
                        zero_byte_skipped=zero_byte_skipped,
                    )
                    if cancelled:
                        break
            finally:
                executor.shutdown(wait=True, cancel_futures=True)
                for fut in in_flight:
                    if fut.done() and not fut.cancelled():
                        try:
                            row, pair_bytes, pair_skipped = fut.result()
                        except Exception:
                            continue
                        bytes_read += pair_bytes
                        if row is not None:
                            rows.append(row)
                            verified_pairs += 1
                            if pair_skipped:
                                zero_byte_skipped += 1

    if cancel_event is not None and cancel_event.is_set():
        cancelled = True

    # Deterministic tie-broken sort (F-7)
    rows.sort(
        key=lambda r: (
            r.rel_path.casefold(),
            r.rel_path,
            r.status,
            r.left_path or "",
            r.right_path or "",
        )
    )
    rows_tuple = tuple(rows)
    counts = _compute_counts(rows_tuple)

    _emit_progress(
        "done",
        discovered_entries=discovered_entries,
        verified_pairs=verified_pairs,
        total_pairs=total_pairs,
        bytes_read=bytes_read,
        zero_byte_skipped=zero_byte_skipped,
        force=True,
    )

    return FolderCompareResult(
        left_root=resolved_left,
        right_root=resolved_right,
        mode=opts.mode,
        rows=rows_tuple,
        counts=counts,
        bytes_read=bytes_read,
        zero_byte_skipped=zero_byte_skipped,
        elapsed_s=max(0.0, time.perf_counter() - t0),
        effective_workers=effective_workers,
        truncated=truncated,
        cancelled=cancelled,
        error=None,
    )


def filter_compare_rows(
    rows: Sequence[FolderCompareRow],
    *,
    kind: str = "all",
    query: str = "",
) -> tuple[FolderCompareRow, ...]:
    """Filter comparison rows by canonical status category and optional substring query."""
    if not isinstance(kind, str) or kind not in VALID_FILTER_KINDS:
        return ()
    q = query.strip().casefold() if isinstance(query, str) else ""
    out: list[FolderCompareRow] = []
    for row in rows:
        if kind == "all":
            pass
        elif kind == "diff":
            if row.status not in DIFF_STATUSES:
                continue
        elif row.status != kind:
            continue
        if q and q not in row.rel_path.casefold():
            continue
        out.append(row)
    return tuple(out)
