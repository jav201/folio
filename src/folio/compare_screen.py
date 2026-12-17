"""Interactive Option A Classic Modal Compare Workbench screens, modals, and safe copy helpers.

Implements ``CompareScreen``, ``ComparePickerModal``, ``CompareExportModal``,
``CompareSyncModal``, ``HunkCopyConfirmModal``, and pure validation / atomic
symlink-proof folder-row copy helpers for folio v2.2 inc-3.
"""
from __future__ import annotations

from dataclasses import replace
import errno
import os
from pathlib import Path
import stat
import tempfile
import threading
import time
from typing import TYPE_CHECKING, BinaryIO

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Static

from folio.actions import ActionError, copy_text_to_clipboard
from folio.compare_export import (
    FORMAT_EXTENSIONS,
    VALID_EXPORT_FORMATS,
    ExportOptions,
    ExportResult,
    export_compare_report,
    suggest_export_filename,
)
from folio.compare_file import (
    DEFAULT_HEX_WINDOW_BYTES,
    HEX_ROW_BYTES,
    FileDiffHunk,
    FileDiffOptions,
    FileDiffResult,
    HexDiffResult,
    HunkCopyResult,
    apply_hunk_copy,
    compare_binary_window,
    compare_text_files,
    find_next_binary_diff_offset,
)
from folio.compare_folder import (
    FolderCompareOptions,
    FolderCompareProgress,
    FolderCompareResult,
    FolderCompareRow,
    _NonRegularFileError,
    _SYMLINK_ERRNOS,
    _is_reparse_point,
    _open_regular_file,
    _read_exact,
    _sanitize_error_text,
    compare_folders,
)
from folio.compare_widgets import (
    COMPARE_FILTER_KINDS,
    COMPARE_MODES,
    CompareFileDiffView,
    CompareFolderTable,
    CompareHeaderAction,
    CompareHeaderBar,
    CompareRowActivated,
    filter_folder_rows_ui,
)
from folio.fileops import (
    POLICIES,
    POLICY_LABELS,
    OperationOutcome,
    resolve_keep_both_path,
)
from folio.fs_safe import is_valid_path_input, to_native_path
from folio.models import fmt_bytes, norm_key
from folio.themes import PALETTES
from folio.widgets import _single_line

if TYPE_CHECKING:
    from folio.app import FolioApp

_SYMLINK_REFUSAL_MSG: str = "Refused: symbolic links cannot be copied or overwritten from Compare."
_KNOWN_EXPORT_EXTS: tuple[str, ...] = (".html", ".md", ".csv", ".diff", ".txt")
_COPY_CHUNK_BYTES: int = 65536
_PROGRESS_THROTTLE_S: float = 0.05

_EXPORT_FORMAT_ORDER: tuple[tuple[str, str, str], ...] = (
    ("1", "html", "HTML"),
    ("2", "markdown", "Markdown"),
    ("3", "csv", "CSV"),
    ("4", "unified_diff", "Unified .diff"),
)

__all__ = [
    "validate_compare_pair",
    "update_export_path_extension",
    "plan_compare_row_copy",
    "safe_ensure_dest_subdir",
    "execute_compare_row_copy",
    "ComparePickerModal",
    "CompareExportModal",
    "CompareSyncModal",
    "HunkCopyConfirmModal",
    "CompareScreen",
]


def _app_palette(app: object) -> dict[str, str]:
    """Return active theme palette tokens, falling back safely to Corgi in bare test apps."""
    pal = getattr(app, "pal", None)
    if isinstance(pal, dict):
        return pal
    return PALETTES["corgi"].tokens


def _log_app_event(app: object, message: str, severity: str = "information") -> None:
    """Log to FolioApp event log if available without failing in standalone test harnesses."""
    fn = getattr(app, "log_event", None)
    if callable(fn):
        try:
            fn(_sanitize_error_text(message), severity)
        except Exception:
            pass


def _safe_norm_key(path: str | Path) -> str:
    """Return norm_key(path) safely without raising on invalid input or deleted CWD."""
    if not is_valid_path_input(path):
        return ""
    try:
        return norm_key(str(path))
    except (OSError, RuntimeError, ValueError):
        return ""


def _has_windows_drive_prefix(segment: str) -> bool:
    """Return True when a path segment starts with an ASCII Windows drive prefix like 'C:'."""
    return len(segment) >= 2 and segment[0].isascii() and segment[0].isalpha() and segment[1] == ":"


def _is_path_under_root(root_abs: str, candidate_abs: str) -> bool:
    """Return True when candidate_abs equals or is a descendant of root_abs (boundary-safe)."""
    try:
        return os.path.commonpath((root_abs, candidate_abs)) == root_abs
    except (OSError, ValueError):
        return False


def _is_same_filesystem_entry(st_a: os.stat_result, path_a: str, st_b: os.stat_result, path_b: str) -> bool:
    """Return True if two paths refer to the exact same file/dir (inode match or norm_key match)."""
    if getattr(st_a, "st_ino", 0) and getattr(st_b, "st_ino", 0):
        if st_a.st_ino == st_b.st_ino and st_a.st_dev == st_b.st_dev:
            return True
    ka = _safe_norm_key(path_a)
    kb = _safe_norm_key(path_b)
    return bool(ka and kb and ka == kb)


def _strip_matching_quotes(text: str) -> str:
    """Strip one pair of matching outer single or double quotes when present."""
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        return text[1:-1]
    return text


def validate_compare_pair(
    left_raw: str,
    right_raw: str,
) -> tuple[str | None, str | None, str | None, str | None]:
    """Validate two user-entered compare paths without raising.

    Returns ``(left_abs, right_abs, kind, error_msg)`` where ``kind`` is
    ``"folder"`` or ``"file"``. Rejects empty, whitespace-only, NUL-containing,
    unexpandable ``~``, missing, symbolic-link, non-regular/non-dir special
    files, and file-vs-folder mismatches with sanitized single-line messages.
    """
    if left_raw is None or right_raw is None:
        return (None, None, None, "Enter both Left and Right paths.")
    if not isinstance(left_raw, (str, Path)) or not isinstance(right_raw, (str, Path)):
        return (None, None, None, "Enter valid Left and Right paths.")

    raw_l = str(left_raw)
    raw_r = str(right_raw)
    if "\x00" in raw_l or "\x00" in raw_r:
        return (None, None, None, "Path cannot contain NUL characters.")

    clean_l = _strip_matching_quotes(raw_l.strip()).strip()
    clean_r = _strip_matching_quotes(raw_r.strip()).strip()
    if not clean_l or not clean_r:
        return (None, None, None, "Enter both Left and Right paths.")
    if not is_valid_path_input(clean_l) or not is_valid_path_input(clean_r):
        return (None, None, None, "Enter valid Left and Right paths.")

    def _inspect_side(cleaned: str, label: str) -> tuple[str | None, str | None, str | None]:
        try:
            expanded = str(Path(cleaned).expanduser())
        except (PermissionError, OSError, RuntimeError, ValueError) as exc:
            return (None, None, _sanitize_error_text(f"{label} path cannot be expanded: {exc}"))
        if cleaned.startswith("~") and expanded.startswith("~"):
            return (None, None, f"{label} path user home directory could not be expanded.")
        if not is_valid_path_input(expanded):
            return (None, None, f"{label} path is invalid.")
        try:
            abs_p = os.path.abspath(expanded)
        except (OSError, ValueError) as exc:
            return (None, None, _sanitize_error_text(f"{label} path is invalid: {exc}"))

        native = to_native_path(abs_p)
        if not native:
            return (None, None, f"{label} path is invalid.")

        try:
            lst = os.lstat(native)
        except FileNotFoundError:
            return (None, None, _sanitize_error_text(f"{label} path does not exist: {expanded}"))
        except (PermissionError, OSError, ValueError) as exc:
            return (None, None, _sanitize_error_text(f"{label} path is not accessible: {exc}"))

        if stat.S_ISLNK(lst.st_mode) or _is_reparse_point(lst):
            return (
                None,
                None,
                f"{label} path is a symbolic link; select a regular file or folder.",
            )
        if stat.S_ISDIR(lst.st_mode):
            return (abs_p, "folder", None)
        if stat.S_ISREG(lst.st_mode):
            return (abs_p, "file", None)
        return (None, None, f"{label} path is not a regular file or folder.")

    left_abs, left_kind, left_err = _inspect_side(clean_l, "Left")
    if left_err is not None or left_abs is None or left_kind is None:
        return (None, None, None, left_err or "Invalid Left path.")

    right_abs, right_kind, right_err = _inspect_side(clean_r, "Right")
    if right_err is not None or right_abs is None or right_kind is None:
        return (None, None, None, right_err or "Invalid Right path.")

    if left_kind != right_kind:
        return (None, None, None, "Cannot compare a file with a folder.")

    return (left_abs, right_abs, left_kind, None)


def update_export_path_extension(
    current_path: str,
    new_fmt: str,
    left_root: str,
    right_root: str,
    *,
    default_dir: str = "",
) -> str:
    """Update export output path extension for ``new_fmt`` preserving dir dots & separators (F-6).

    Splits strictly on the last ``/`` or ``\\``, appends a suggested filename for
    empty or directory-like paths (trailing separator, ``.``, or ``..``), and
    replaces known export extensions case-insensitively only when the basename
    has a non-empty stem before the extension.
    """
    new_ext = FORMAT_EXTENSIONS.get(new_fmt, ".txt") if isinstance(new_fmt, str) else ".txt"
    raw = "" if current_path is None else str(current_path)
    stripped = raw.strip()

    if not stripped:
        suggested = suggest_export_filename(left_root, right_root, new_fmt)
        base_dir = "" if default_dir is None else str(default_dir).strip()
        return os.path.join(base_dir, suggested) if base_dir else suggested

    last_sep = max(stripped.rfind("/"), stripped.rfind("\\"))
    if last_sep >= 0:
        prefix = stripped[: last_sep + 1]
        base = stripped[last_sep + 1 :]
    else:
        prefix = ""
        base = stripped

    if base in {"", ".", ".."}:
        suggested = suggest_export_filename(left_root, right_root, new_fmt)
        if base == "":
            return prefix + suggested
        sep = stripped[last_sep] if last_sep >= 0 else os.sep
        return stripped + sep + suggested

    base_low = base.lower()
    for ext in _KNOWN_EXPORT_EXTS:
        if base_low.endswith(ext) and len(base) > len(ext):
            return prefix + base[: -len(ext)] + new_ext

    return prefix + base + new_ext


def _validate_rel_path_segments(rel_path: object) -> tuple[tuple[str, ...] | None, str | None]:
    """Validate FolderCompareRow.rel_path strictly against traversal, backslash, drive, and UNC tricks."""
    if not isinstance(rel_path, str) or not rel_path:
        return (None, "Refused: empty relative path.")
    if "\x00" in rel_path:
        return (None, "Refused: relative path contains NUL character.")
    if "\\" in rel_path:
        return (None, "Refused: relative path cannot contain backslashes.")
    if rel_path.startswith("/") or rel_path.endswith("/") or rel_path.startswith("//"):
        return (None, "Refused: relative path must not be absolute or start/end with '/'.")

    parts = rel_path.split("/")
    for seg in parts:
        if not seg or seg in {".", ".."}:
            return (None, "Refused: relative path contains unsafe traversal segment.")
        if _has_windows_drive_prefix(seg):
            return (None, "Refused: relative path cannot contain a drive prefix.")
    return (tuple(parts), None)


def plan_compare_row_copy(
    row: FolderCompareRow,
    direction: str,
    left_root: str,
    right_root: str,
) -> tuple[str | None, str | None, bool, str | None]:
    """Resolve safe source & destination parent for a folder compare copy without touching disk (F-1).

    Returns ``(src_path, dest_parent_dir, needs_mkdir, error_msg)``.
    Enforces strict ``rel_path`` checks, basename agreement, and live ``os.lstat``
    checks on ``src_path``, ``dest_root``, every existing component along
    ``dest_parent``, and ``dest_target``.
    """
    if direction not in {"left_to_right", "right_to_left"}:
        return (None, None, False, _sanitize_error_text(f"Invalid copy direction: {direction!r}"))
    if not isinstance(row, FolderCompareRow):
        return (None, None, False, "Invalid comparison row.")

    if row.is_link or row.status == "link":
        return (None, None, False, _SYMLINK_REFUSAL_MSG)
    if row.status == "error":
        return (None, None, False, "Refused: error rows cannot be copied from Compare.")
    if row.status == "type_mismatch":
        return (None, None, False, "Refused: file-vs-folder type mismatches cannot be copied from Compare.")

    if direction == "left_to_right":
        src_raw = row.left_path
        dest_root_raw = right_root
        side_lbl = "Left"
    else:
        src_raw = row.right_path
        dest_root_raw = left_root
        side_lbl = "Right"

    if not src_raw or not is_valid_path_input(src_raw):
        return (None, None, False, f"No source item exists on the {side_lbl} side for this row.")
    if not dest_root_raw or not is_valid_path_input(dest_root_raw):
        return (None, None, False, "Invalid destination root directory.")

    parts, rel_err = _validate_rel_path_segments(row.rel_path)
    if rel_err is not None or parts is None:
        return (None, None, False, rel_err or "Refused: invalid relative path.")

    try:
        src_abs = os.path.abspath(str(src_raw))
        dest_root_abs = os.path.abspath(str(dest_root_raw))
    except (OSError, ValueError) as exc:
        return (None, None, False, _sanitize_error_text(exc))

    src_leaf = os.path.basename(src_abs.rstrip("\\/"))
    if src_leaf != parts[-1]:
        return (None, None, False, "Refused: source filename does not match row relative path.")

    native_src = to_native_path(src_abs)
    if not native_src:
        return (None, None, False, "Invalid source path.")
    try:
        src_st = os.lstat(native_src)
    except FileNotFoundError:
        return (None, None, False, "Source item no longer exists.")
    except (PermissionError, OSError, ValueError) as exc:
        return (None, None, False, _sanitize_error_text(f"Source is not accessible: {exc}"))

    if stat.S_ISLNK(src_st.st_mode) or _is_reparse_point(src_st):
        return (None, None, False, _SYMLINK_REFUSAL_MSG)
    src_is_dir = stat.S_ISDIR(src_st.st_mode)
    src_is_reg = stat.S_ISREG(src_st.st_mode)
    if not src_is_dir and not src_is_reg:
        return (None, None, False, "Refused: unsupported special file cannot be copied from Compare.")

    native_dest_root = to_native_path(dest_root_abs)
    if not native_dest_root:
        return (None, None, False, "Invalid destination root directory.")
    try:
        root_st = os.lstat(native_dest_root)
    except (PermissionError, OSError, ValueError) as exc:
        return (None, None, False, _sanitize_error_text(f"Destination root is not accessible: {exc}"))

    if stat.S_ISLNK(root_st.st_mode) or _is_reparse_point(root_st):
        return (None, None, False, _SYMLINK_REFUSAL_MSG)
    if not stat.S_ISDIR(root_st.st_mode):
        return (None, None, False, "Destination root is not a directory.")

    cur = dest_root_abs
    needs_mkdir = False
    for seg in parts[:-1]:
        cur = os.path.join(cur, seg)
        if not needs_mkdir:
            native_cur = to_native_path(cur)
            try:
                seg_st = os.lstat(native_cur)
            except FileNotFoundError:
                needs_mkdir = True
            except (PermissionError, OSError, ValueError) as exc:
                return (None, None, False, _sanitize_error_text(f"Destination path is not accessible: {exc}"))
            else:
                if stat.S_ISLNK(seg_st.st_mode) or _is_reparse_point(seg_st):
                    return (None, None, False, _SYMLINK_REFUSAL_MSG)
                if not stat.S_ISDIR(seg_st.st_mode):
                    return (
                        None,
                        None,
                        False,
                        _sanitize_error_text(f"Refused: destination ancestor '{seg}' is not a directory."),
                    )

    dest_parent = cur
    if not _is_path_under_root(dest_root_abs, dest_parent):
        return (None, None, False, "Refused: destination path escapes compare root.")

    if src_is_dir and _is_path_under_root(src_abs, dest_parent):
        return (None, None, False, "Refused: cannot copy a folder inside itself.")

    if not needs_mkdir:
        dest_target = os.path.join(dest_parent, parts[-1])
        native_target = to_native_path(dest_target)
        try:
            dst_st = os.lstat(native_target)
        except FileNotFoundError:
            pass
        except (PermissionError, OSError, ValueError) as exc:
            return (None, None, False, _sanitize_error_text(f"Destination target is not accessible: {exc}"))
        else:
            if stat.S_ISLNK(dst_st.st_mode) or _is_reparse_point(dst_st):
                return (None, None, False, _SYMLINK_REFUSAL_MSG)
            dst_is_dir = stat.S_ISDIR(dst_st.st_mode)
            dst_is_reg = stat.S_ISREG(dst_st.st_mode)
            if not dst_is_dir and not dst_is_reg:
                return (None, None, False, "Refused: destination target is an unsupported special file.")
            if src_is_dir != dst_is_dir:
                return (
                    None,
                    None,
                    False,
                    "Refused: cannot overwrite a directory with a file or vice versa.",
                )

    return (src_abs, dest_parent, needs_mkdir, None)


def safe_ensure_dest_subdir(dest_root: str, dest_parent: str) -> str | None:
    """Create missing subdirectories strictly beneath ``dest_root`` checking ``lstat`` at every hop (F-1).

    Returns ``None`` on success or a sanitized error string. Never raises.
    """
    if not is_valid_path_input(dest_root) or not is_valid_path_input(dest_parent):
        return "Invalid destination directory path."
    try:
        root_abs = os.path.abspath(str(dest_root))
        parent_abs = os.path.abspath(str(dest_parent))
    except (OSError, ValueError) as exc:
        return _sanitize_error_text(exc)

    if not _is_path_under_root(root_abs, parent_abs):
        return "Refused: destination path escapes compare root."

    native_root = to_native_path(root_abs)
    if not native_root:
        return "Invalid destination root path."
    try:
        root_st = os.lstat(native_root)
    except (PermissionError, OSError, ValueError) as exc:
        return _sanitize_error_text(f"Destination root is not accessible: {exc}")
    if stat.S_ISLNK(root_st.st_mode) or _is_reparse_point(root_st):
        return _SYMLINK_REFUSAL_MSG
    if not stat.S_ISDIR(root_st.st_mode):
        return "Destination root is not a directory."

    try:
        rel = os.path.relpath(parent_abs, root_abs)
    except ValueError as exc:
        return _sanitize_error_text(exc)
    if rel in {"", "."}:
        return None

    parts = Path(rel).parts
    cur = root_abs
    for seg in parts:
        if not seg or seg in {".", ".."}:
            return "Refused: invalid destination subdirectory component."
        cur = os.path.join(cur, seg)
        native_cur = to_native_path(cur)
        try:
            st = os.lstat(native_cur)
        except FileNotFoundError:
            try:
                os.mkdir(native_cur)
            except FileExistsError:
                try:
                    st = os.lstat(native_cur)
                except (PermissionError, OSError, ValueError) as exc:
                    return _sanitize_error_text(exc)
                if stat.S_ISLNK(st.st_mode) or _is_reparse_point(st):
                    return _SYMLINK_REFUSAL_MSG
                if not stat.S_ISDIR(st.st_mode):
                    return _sanitize_error_text(f"Refused: destination component '{seg}' is not a directory.")
            except (PermissionError, OSError, ValueError) as exc:
                return _sanitize_error_text(exc)
        except (PermissionError, OSError, ValueError) as exc:
            return _sanitize_error_text(exc)
        else:
            if stat.S_ISLNK(st.st_mode) or _is_reparse_point(st):
                return _SYMLINK_REFUSAL_MSG
            if not stat.S_ISDIR(st.st_mode):
                return _sanitize_error_text(f"Refused: destination component '{seg}' is not a directory.")

    return None


def _verify_existing_dest_chain(root_abs: str, parent_abs: str) -> str | None:
    """Verify via ``os.lstat`` that every directory from ``root_abs`` to ``parent_abs`` is a real dir."""
    if not _is_path_under_root(root_abs, parent_abs):
        return "Refused: destination path escapes compare root."
    native_root = to_native_path(root_abs)
    try:
        root_st = os.lstat(native_root)
    except (PermissionError, OSError, ValueError) as exc:
        return _sanitize_error_text(f"Destination root is not accessible: {exc}")
    if stat.S_ISLNK(root_st.st_mode) or _is_reparse_point(root_st):
        return _SYMLINK_REFUSAL_MSG
    if not stat.S_ISDIR(root_st.st_mode):
        return "Destination root is not a directory."

    try:
        rel = os.path.relpath(parent_abs, root_abs)
    except ValueError as exc:
        return _sanitize_error_text(exc)
    if rel in {"", "."}:
        return None

    cur = root_abs
    for seg in Path(rel).parts:
        if not seg or seg in {".", ".."}:
            return "Refused: invalid destination subdirectory component."
        cur = os.path.join(cur, seg)
        try:
            st = os.lstat(to_native_path(cur))
        except FileNotFoundError:
            return _sanitize_error_text(f"Destination folder does not exist: {cur}")
        except (PermissionError, OSError, ValueError) as exc:
            return _sanitize_error_text(exc)
        if stat.S_ISLNK(st.st_mode) or _is_reparse_point(st):
            return _SYMLINK_REFUSAL_MSG
        if not stat.S_ISDIR(st.st_mode):
            return _sanitize_error_text(f"Refused: destination component '{seg}' is not a directory.")
    return None


def _copy_regular_file_atomic(
    src_abs: str,
    dest_parent_abs: str,
    final_target: str,
    *,
    policy: str,
) -> str | None:
    """Copy a regular file atomically without following symlinks on source or destination (F-1).

    Returns ``None`` on success or a sanitized error string on failure.
    """
    src_fh: BinaryIO | None = None
    tmp_fd: int | None = None
    tmp_path: str | None = None
    native_parent = to_native_path(dest_parent_abs)
    native_final = to_native_path(final_target)

    try:
        src_fh, src_st = _open_regular_file(src_abs, follow_symlinks=False)
        src_mode = stat.S_IMODE(src_st.st_mode)

        tmp_fd, tmp_path = tempfile.mkstemp(
            prefix=".folio-cmp-",
            suffix=".tmp",
            dir=native_parent,
        )
        while True:
            chunk = _read_exact(src_fh, _COPY_CHUNK_BYTES)
            if not chunk:
                break
            view = memoryview(chunk)
            written = 0
            while written < len(view):
                n = os.write(tmp_fd, view[written:])
                if n <= 0:
                    raise OSError(errno.EIO, "Short write while copying file")
                written += n

        src_fh.close()
        src_fh = None

        if os.name != "nt":
            try:
                os.chmod(tmp_fd, src_mode)
            except OSError:
                pass
        try:
            os.fsync(tmp_fd)
        except OSError:
            pass

        os.close(tmp_fd)
        tmp_fd = None

        # Pre-replace lstat guard defeating destination symlink/directory swaps (F-1)
        try:
            pre_st = os.lstat(native_final)
        except FileNotFoundError:
            pre_st = None

        if pre_st is not None:
            if stat.S_ISLNK(pre_st.st_mode) or _is_reparse_point(pre_st):
                return _SYMLINK_REFUSAL_MSG
            if not stat.S_ISREG(pre_st.st_mode):
                return "Refused: destination target is not a regular file."
            if policy == "keep_both":
                return "Destination appeared concurrently during keep_both copy."

        os.replace(tmp_path, native_final)
        tmp_path = None
        return None
    except _NonRegularFileError as exc:
        return _sanitize_error_text(exc) or "Refused: unsupported special file."
    except OSError as exc:
        if exc.errno in _SYMLINK_ERRNOS:
            return _SYMLINK_REFUSAL_MSG
        return _sanitize_error_text(exc) or "File copy failed."
    except (RuntimeError, ValueError) as exc:
        return _sanitize_error_text(exc) or "File copy failed."
    finally:
        if src_fh is not None:
            try:
                src_fh.close()
            except OSError:
                pass
        if tmp_fd is not None:
            try:
                os.close(tmp_fd)
            except OSError:
                pass
        if tmp_path is not None:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _copy_dir_no_symlinks(src_abs: str, final_target: str, *, policy: str) -> str | None:
    """Iteratively copy a regular directory without following or duplicating symlinks (F-1, F-12)."""
    # Pre-walk src_abs read-only to refuse nested symlinks/special files before creating any target dir/files (F-12)
    pre_stack: list[str] = [src_abs]
    while pre_stack:
        cur_check = pre_stack.pop()
        try:
            with os.scandir(to_native_path(cur_check)) as it:
                pre_entries = sorted(list(it), key=lambda d: d.name)
        except (PermissionError, OSError, ValueError) as exc:
            return _sanitize_error_text(exc)
        for de in pre_entries:
            c_path = os.path.join(cur_check, de.name)
            try:
                c_st = os.lstat(to_native_path(c_path))
            except (PermissionError, OSError, ValueError) as exc:
                return _sanitize_error_text(exc)
            if stat.S_ISLNK(c_st.st_mode) or _is_reparse_point(c_st):
                return _SYMLINK_REFUSAL_MSG
            if stat.S_ISDIR(c_st.st_mode):
                pre_stack.append(c_path)
            elif not stat.S_ISREG(c_st.st_mode):
                return "Refused: unsupported special file inside source directory."

    native_final = to_native_path(final_target)
    try:
        dst_st = os.lstat(native_final)
    except FileNotFoundError:
        try:
            os.mkdir(native_final)
        except (PermissionError, OSError, ValueError) as exc:
            return _sanitize_error_text(exc)
    except (PermissionError, OSError, ValueError) as exc:
        return _sanitize_error_text(exc)
    else:
        if stat.S_ISLNK(dst_st.st_mode) or _is_reparse_point(dst_st):
            return _SYMLINK_REFUSAL_MSG
        if not stat.S_ISDIR(dst_st.st_mode):
            return "Refused: cannot overwrite a non-directory with a directory."

    stack: list[tuple[str, str]] = [(src_abs, final_target)]
    while stack:
        cur_src, cur_dst = stack.pop()
        try:
            with os.scandir(to_native_path(cur_src)) as it:
                entries = sorted(list(it), key=lambda d: d.name)
        except (PermissionError, OSError, ValueError) as exc:
            return _sanitize_error_text(exc)

        for de in entries:
            child_src = os.path.join(cur_src, de.name)
            child_dst = os.path.join(cur_dst, de.name)
            try:
                c_st = os.lstat(to_native_path(child_src))
            except (PermissionError, OSError, ValueError) as exc:
                return _sanitize_error_text(exc)
            if stat.S_ISLNK(c_st.st_mode) or _is_reparse_point(c_st):
                return _SYMLINK_REFUSAL_MSG
            if stat.S_ISDIR(c_st.st_mode):
                native_cdst = to_native_path(child_dst)
                try:
                    d_st = os.lstat(native_cdst)
                except FileNotFoundError:
                    try:
                        os.mkdir(native_cdst)
                    except (PermissionError, OSError, ValueError) as exc:
                        return _sanitize_error_text(exc)
                except (PermissionError, OSError, ValueError) as exc:
                    return _sanitize_error_text(exc)
                else:
                    if stat.S_ISLNK(d_st.st_mode) or _is_reparse_point(d_st):
                        return _SYMLINK_REFUSAL_MSG
                    if not stat.S_ISDIR(d_st.st_mode):
                        return "Refused: destination conflict between file and directory."
                stack.append((child_src, child_dst))
            elif stat.S_ISREG(c_st.st_mode):
                err = _copy_regular_file_atomic(child_src, cur_dst, child_dst, policy=policy)
                if err is not None:
                    return err
            else:
                return "Refused: unsupported special file inside source directory."
    return None


def execute_compare_row_copy(
    src_path: str,
    dest_parent: str,
    *,
    dest_root: str,
    policy: str = "keep_both",
    needs_mkdir: bool = False,
) -> OperationOutcome:
    """Execute symlink-proof atomic regular-file or directory copy for ``CompareSyncModal`` (F-1).

    Never calls ``shutil.copy2`` on a destination path and never raises.
    """
    src_str = "" if src_path is None else str(src_path)
    parent_str = "" if dest_parent is None else str(dest_parent)

    def _fail(reason: str) -> OperationOutcome:
        return OperationOutcome(
            verb="COPY",
            destination_dir=parent_str,
            succeeded=(),
            skipped=(),
            failed=((src_str, _sanitize_error_text(reason)),),
            cancelled=False,
        )

    if policy not in POLICIES:
        return _fail(f"Unsupported collision policy: {policy!r}")
    if (
        not is_valid_path_input(src_path)
        or not is_valid_path_input(dest_parent)
        or not is_valid_path_input(dest_root)
    ):
        return _fail("Invalid source or destination path.")

    try:
        src_abs = os.path.abspath(src_str)
        dest_root_abs = os.path.abspath(str(dest_root))
        dest_parent_abs = os.path.abspath(parent_str)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))

    parent_str = dest_parent_abs
    src_str = src_abs

    if not _is_path_under_root(dest_root_abs, dest_parent_abs):
        return _fail("Refused: destination path escapes compare root.")

    basename = os.path.basename(src_abs.rstrip("\\/"))
    if not basename or basename in {".", ".."}:
        return _fail("Invalid source filename.")

    # Live source lstat verification (refuses symlink/reparse/special/missing)
    try:
        src_st = os.lstat(to_native_path(src_abs))
    except FileNotFoundError:
        return _fail("Source item no longer exists.")
    except (PermissionError, OSError, ValueError) as exc:
        return _fail(f"Source is not accessible: {exc}")

    if stat.S_ISLNK(src_st.st_mode) or _is_reparse_point(src_st):
        return _fail(_SYMLINK_REFUSAL_MSG)
    src_is_dir = stat.S_ISDIR(src_st.st_mode)
    src_is_reg = stat.S_ISREG(src_st.st_mode)
    if not src_is_dir and not src_is_reg:
        return _fail("Refused: unsupported special file cannot be copied from Compare.")

    if src_is_dir and _is_path_under_root(src_abs, dest_parent_abs):
        return _fail("Refused: cannot copy a folder inside itself.")

    # Verify or safely create destination parent directory chain
    if needs_mkdir:
        dir_err = safe_ensure_dest_subdir(dest_root_abs, dest_parent_abs)
    else:
        dir_err = _verify_existing_dest_chain(dest_root_abs, dest_parent_abs)
    if dir_err is not None:
        return _fail(dir_err)

    raw_target = os.path.join(dest_parent_abs, basename)
    native_raw_target = to_native_path(raw_target)
    try:
        raw_st = os.lstat(native_raw_target)
    except FileNotFoundError:
        raw_st = None
    except (PermissionError, OSError, ValueError) as exc:
        return _fail(f"Destination target is not accessible: {exc}")

    if raw_st is not None:
        if stat.S_ISLNK(raw_st.st_mode) or _is_reparse_point(raw_st):
            return _fail(_SYMLINK_REFUSAL_MSG)
        dst_is_dir = stat.S_ISDIR(raw_st.st_mode)
        dst_is_reg = stat.S_ISREG(raw_st.st_mode)
        if not dst_is_dir and not dst_is_reg:
            return _fail("Refused: destination target is an unsupported special file.")
        if policy == "overwrite" and src_is_dir != dst_is_dir:
            return _fail("Refused: cannot overwrite a directory with a file or vice versa.")

        if policy == "skip":
            return OperationOutcome(
                verb="COPY",
                destination_dir=dest_parent_abs,
                succeeded=(),
                skipped=(src_abs,),
                failed=(),
                cancelled=False,
            )
        if policy == "keep_both":
            cand = resolve_keep_both_path(Path(raw_target), set())
            final_target = str(cand)
            try:
                os.lstat(to_native_path(final_target))
            except FileNotFoundError:
                pass
            else:
                return _fail("Resolved keep_both destination already exists.")
        else:
            if _is_same_filesystem_entry(src_st, src_abs, raw_st, raw_target):
                return _fail("Refused: cannot overwrite an item with itself.")
            final_target = raw_target
    else:
        final_target = raw_target

    if src_is_reg:
        copy_err = _copy_regular_file_atomic(src_abs, dest_parent_abs, final_target, policy=policy)
    else:
        copy_err = _copy_dir_no_symlinks(src_abs, final_target, policy=policy)

    if copy_err is not None:
        return _fail(copy_err)

    return OperationOutcome(
        verb="COPY",
        destination_dir=dest_parent_abs,
        succeeded=((src_abs, final_target),),
        skipped=(),
        failed=(),
        cancelled=False,
    )


class ComparePickerModal(ModalScreen[tuple[str, str, str, str] | None]):
    """Option A centered modal for choosing two folders or two files to compare."""

    AUTO_FOCUS = "#cmp-left-input"
    DEFAULT_CSS = """
    ComparePickerModal { align: center middle; }
    #cmp-picker-dialog { width: 84; max-width: 94%; height: auto; max-height: 90%; padding: 1 2; }
    #cmp-left-input, #cmp-right-input { height: 1; margin-bottom: 1; }
    #cmp-picker-mode { height: 1; margin-bottom: 1; }
    #cmp-picker-error { min-height: 1; height: auto; max-height: 2; margin-bottom: 1; }
    .cmp-field-lbl { height: 1; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+m", "cycle_mode", "Mode", show=False),
    ]

    def __init__(
        self,
        *,
        initial_left: str = "",
        initial_right: str = "",
        initial_mode: str = "fast",
        initial_error: str = "",
    ) -> None:
        super().__init__()
        self.initial_left = "" if initial_left is None else str(initial_left)
        self.initial_right = "" if initial_right is None else str(initial_right)
        self.mode = initial_mode if initial_mode in COMPARE_MODES else "fast"
        self.initial_error = _sanitize_error_text(initial_error)
        self._screen_closed = False

    def compose(self) -> ComposeResult:
        with Vertical(id="cmp-picker-dialog"):
            yield Static("COMPARE · SELECT TWO FOLDERS OR TWO FILES", id="modal-title", markup=False)
            yield Static("Left path:", classes="cmp-field-lbl", markup=False)
            yield Input(
                value=self.initial_left,
                placeholder="/path/to/left (folder or file)",
                id="cmp-left-input",
            )
            yield Static("Right path:", classes="cmp-field-lbl", markup=False)
            yield Input(
                value=self.initial_right,
                placeholder="/path/to/right (folder or file)",
                id="cmp-right-input",
            )
            yield Static("", id="cmp-picker-mode")
            yield Static(self.initial_error, id="cmp-picker-error", markup=False)
            with Horizontal(id="modal-buttons"):
                yield Button("↵ Start Compare", id="cmp-start-btn", variant="primary", compact=True)
                yield Button("esc  Cancel", id="cmp-cancel-btn", compact=True)

    def on_mount(self) -> None:
        self._render_mode()

    def on_unmount(self) -> None:
        self._screen_closed = True

    def _render_mode(self) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        matches = list(self.query("#cmp-picker-mode"))
        if not matches:
            return
        pal = _app_palette(self.app)
        txt = Text(no_wrap=True, overflow="crop")
        txt.append("Mode (Alt+M): ", style=str(pal["dim"]))
        for m in COMPARE_MODES:
            active = m == self.mode
            style = f"bold {pal['ground']} on {pal['accent']}" if active else str(pal["dim"])
            mark = "●" if active else "○"
            txt.append(f" {mark} {m.upper()} ", style=style)
            txt.append(" ")
        matches[0].update(txt)

    def action_cycle_mode(self) -> None:
        idx = COMPARE_MODES.index(self.mode)
        self.mode = COMPARE_MODES[(idx + 1) % len(COMPARE_MODES)]
        self._render_mode()

    def _submit(self) -> None:
        left_raw = self.query_one("#cmp-left-input", Input).value
        right_raw = self.query_one("#cmp-right-input", Input).value
        left_abs, right_abs, kind, err = validate_compare_pair(left_raw, right_raw)
        err_widget = self.query_one("#cmp-picker-error", Static)
        if err is not None or left_abs is None or right_abs is None or kind is None:
            err_widget.update(_sanitize_error_text(err or "Invalid compare paths."))
            return
        err_widget.update("")
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss((left_abs, right_abs, kind, self.mode))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "cmp-left-input":
            right_inp = self.query_one("#cmp-right-input", Input)
            if not right_inp.value.strip():
                right_inp.focus()
                return
            self._submit()
        elif event.input.id == "cmp-right-input":
            self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cmp-start-btn":
            self._submit()
        elif event.button.id == "cmp-cancel-btn":
            self.action_cancel()

    def action_cancel(self) -> None:
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(None)


class CompareExportModal(ModalScreen[ExportResult | None]):
    """Option A Centered Export Report modal supporting HTML, Markdown, CSV, and Unified diff."""

    AUTO_FOCUS = "#cmp-export-run"
    DEFAULT_CSS = """
    CompareExportModal { align: center middle; }
    #cmp-export-dialog { width: 88; max-width: 94%; height: auto; max-height: 92%; padding: 1 2; }
    #cmp-export-fmt, #cmp-export-scope, #cmp-export-inline { height: 1; margin-bottom: 1; }
    #cmp-export-path { height: 1; margin-bottom: 1; }
    #cmp-export-error { min-height: 1; height: auto; max-height: 3; margin-bottom: 1; }
    .cmp-field-lbl { height: 1; }
    """
    BINDINGS = [
        Binding("1", "select_fmt('html')", "HTML", show=False),
        Binding("2", "select_fmt('markdown')", "Markdown", show=False),
        Binding("3", "select_fmt('csv')", "CSV", show=False),
        Binding("4", "select_fmt('unified_diff')", "Unified diff", show=False),
        Binding("s", "toggle_scope", "Scope", show=False),
        Binding("i", "toggle_inline", "Inline diffs", show=False),
        Binding("y", "export_and_copy", "Export + Copy Path", show=False),
        Binding("alt+e", "run_export", "Export", show=False),
        Binding("escape", "cancel", "Cancel"),
    ]

    def __init__(
        self,
        *,
        folder_result: FolderCompareResult | None = None,
        file_result: FileDiffResult | None = None,
        default_dir: str = "",
        diff_options: FileDiffOptions | None = None,
        initial_fmt: str = "html",
    ) -> None:
        super().__init__()
        self.folder_result = folder_result
        self.file_result = file_result
        self.diff_options = diff_options

        if folder_result is not None:
            self._left_root = folder_result.left_root
            self._right_root = folder_result.right_root
        elif file_result is not None:
            self._left_root = file_result.left_path
            self._right_root = file_result.right_path
        else:
            self._left_root = ""
            self._right_root = ""

        if default_dir and str(default_dir).strip():
            self._default_dir = str(default_dir).strip()
        elif self._left_root:
            try:
                self._default_dir = os.path.dirname(os.path.abspath(self._left_root))
            except (OSError, ValueError):
                self._default_dir = ""
        else:
            try:
                self._default_dir = os.getcwd()
            except OSError:
                self._default_dir = ""

        if initial_fmt not in VALID_EXPORT_FORMATS or (initial_fmt == "csv" and folder_result is None):
            self.fmt = "html"
        else:
            self.fmt = initial_fmt

        self.scope: str = "diff_only"
        self.include_inline_diffs: bool = True
        self._exporting: bool = False
        self._screen_closed: bool = False
        self.clipboard_warning: str = ""

        suggested = suggest_export_filename(self._left_root, self._right_root, self.fmt)
        self._initial_path = os.path.join(self._default_dir, suggested) if self._default_dir else suggested

    def compose(self) -> ComposeResult:
        source_lbl = "FOLDER COMPARE" if self.folder_result is not None else "FILE DIFF"
        with Vertical(id="cmp-export-dialog"):
            yield Static(f"EXPORT COMPARE REPORT · {source_lbl}", id="modal-title", markup=False)
            yield Static("", id="cmp-export-fmt")
            yield Static("", id="cmp-export-scope")
            yield Static("", id="cmp-export-inline")
            yield Static("Output path (Tab to edit):", classes="cmp-field-lbl", markup=False)
            yield Input(value=self._initial_path, placeholder="/path/to/report.html", id="cmp-export-path")
            yield Static("", id="cmp-export-error", markup=False)
            with Horizontal(id="modal-buttons"):
                yield Button("↵ Export", id="cmp-export-run", variant="primary", compact=True)
                yield Button("y  Export + Copy Path", id="cmp-export-copy", compact=True)
                yield Button("esc  Cancel", id="cmp-export-cancel", compact=True)

    def on_mount(self) -> None:
        self._render_controls()

    def on_unmount(self) -> None:
        self._screen_closed = True

    def _render_controls(self) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if not self.query("#cmp-export-fmt"):
            return
        pal = _app_palette(self.app)
        has_folder = self.folder_result is not None

        fmt_txt = Text(no_wrap=True, overflow="crop")
        fmt_txt.append("Format (1-4):  ", style=str(pal["dim"]))
        for key, fmt_id, label in _EXPORT_FORMAT_ORDER:
            disabled = fmt_id == "csv" and not has_folder
            active = fmt_id == self.fmt
            if active:
                style = f"bold {pal['ground']} on {pal['accent']}"
            elif disabled:
                style = str(pal["dim"])
            else:
                style = str(pal["ink"])
            mark = "●" if active else "○"
            suffix = " (folder only)" if disabled else ""
            fmt_txt.append(f" {mark} [{key}] {label}{suffix} ", style=style)
            fmt_txt.append(" ")
        self.query_one("#cmp-export-fmt", Static).update(fmt_txt)

        scope_txt = Text(no_wrap=True, overflow="crop")
        scope_txt.append("Scope (s):     ", style=str(pal["dim"]))
        if has_folder:
            for sc_val, sc_lbl in (("diff_only", "DIFF ONLY"), ("all", "ALL ROWS")):
                active = self.scope == sc_val
                style = f"bold {pal['ground']} on {pal['source']}" if active else str(pal["ink"])
                mark = "●" if active else "○"
                scope_txt.append(f" {mark} {sc_lbl} ", style=style)
                scope_txt.append(" ")
        else:
            scope_txt.append(" ● SINGLE FILE ", style=f"bold {pal['source']}")
        self.query_one("#cmp-export-scope", Static).update(scope_txt)

        inl_txt = Text(no_wrap=True, overflow="crop")
        inl_txt.append("Inline (i):    ", style=str(pal["dim"]))
        if self.fmt == "csv":
            inl_txt.append(" [ ] N/A for CSV ", style=f"{pal['dim']} on {pal['panel']}")
        elif self.include_inline_diffs:
            inl_txt.append(" [✓] Embed intra-line diffs ", style=f"bold {pal['ground']} on {pal['ready']}")
        else:
            inl_txt.append(" [ ] Embed intra-line diffs ", style=f"{pal['ink']} on {pal['elevated']}")
        self.query_one("#cmp-export-inline", Static).update(inl_txt)

    def action_select_fmt(self, fmt: str) -> None:
        if isinstance(self.focused, Input) or self._exporting:
            return
        if fmt not in VALID_EXPORT_FORMATS:
            return
        if fmt == "csv" and self.folder_result is None:
            self.query_one("#cmp-export-error", Static).update(
                "CSV export is only available for folder comparisons."
            )
            return
        self.query_one("#cmp-export-error", Static).update("")
        self.fmt = fmt
        path_inp = self.query_one("#cmp-export-path", Input)
        path_inp.value = update_export_path_extension(
            path_inp.value,
            fmt,
            self._left_root,
            self._right_root,
            default_dir=self._default_dir,
        )
        self._render_controls()

    def action_toggle_scope(self) -> None:
        if isinstance(self.focused, Input) or self._exporting:
            return
        self.scope = "all" if self.scope == "diff_only" else "diff_only"
        self.query_one("#cmp-export-error", Static).update("")
        self._render_controls()

    def action_toggle_inline(self) -> None:
        if isinstance(self.focused, Input) or self._exporting:
            return
        self.include_inline_diffs = not self.include_inline_diffs
        self.query_one("#cmp-export-error", Static).update("")
        self._render_controls()

    def action_run_export(self) -> None:
        if self._exporting:
            return
        self.start_export(copy_path=False)

    def action_export_and_copy(self) -> None:
        if isinstance(self.focused, Input) or self._exporting:
            return
        self.start_export(copy_path=True)

    def _set_controls_disabled(self, disabled: bool) -> None:
        self.query_one("#cmp-export-path", Input).disabled = disabled
        self.query_one("#cmp-export-run", Button).disabled = disabled
        self.query_one("#cmp-export-copy", Button).disabled = disabled

    def _finish_export(self, result: ExportResult, clip_warn: str) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        self._exporting = False
        self.clipboard_warning = clip_warn
        if not result.ok:
            self._set_controls_disabled(False)
            for bid in ("#cmp-export-run", "#cmp-export-copy"):
                self.query_one(bid, Button).remove_class("-active")
            self.query_one("#cmp-export-error", Static).update(
                _sanitize_error_text(result.error or "Export failed.")
            )
            self.query_one("#cmp-export-run", Button).focus()
            return
        if clip_warn:
            _log_app_event(
                self.app,
                f"Exported compare report (clipboard unavailable: {clip_warn})",
                "warning",
            )
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(result)

    def start_export(self, copy_path: bool = False) -> None:
        """Execute ``export_compare_report`` off the UI thread with re-entrancy guard (F-2, F-6)."""
        if self._exporting or self._screen_closed or self._closed:
            return
        output_path = self.query_one("#cmp-export-path", Input).value
        self._exporting = True
        self.clipboard_warning = ""
        self.query_one("#cmp-export-error", Static).update("")
        self._set_controls_disabled(True)

        opts = ExportOptions(
            fmt=self.fmt,
            scope=self.scope,
            include_inline_diffs=self.include_inline_diffs,
            diff_options=self.diff_options,
        )
        app_ref = self.app
        folder_res = self.folder_result
        file_res = self.file_result

        def _worker() -> None:
            clip_warn = ""
            try:
                res = export_compare_report(
                    output_path,
                    folder_result=folder_res,
                    file_result=file_res,
                    options=opts,
                )
                if copy_path and res.ok and not self._screen_closed and not self._closed:
                    try:
                        copy_text_to_clipboard(res.output_path)
                    except ActionError as exc:
                        clip_warn = _sanitize_error_text(exc)
            except Exception as exc:
                res = ExportResult(
                    ok=False,
                    fmt=opts.fmt,
                    output_path="" if output_path is None else str(output_path),
                    bytes_written=0,
                    rows_exported=0,
                    inline_diffs_embedded=0,
                    inline_diffs_skipped=0,
                    error=_sanitize_error_text(exc) or "Export failed.",
                )
            try:
                app_ref.call_from_thread(self._finish_export, res, clip_warn)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name="folio-cmp-export", daemon=True).start()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "cmp-export-path" and not self._exporting:
            self.start_export(copy_path=False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "cmp-export-run":
            self.start_export(copy_path=False)
        elif bid == "cmp-export-copy":
            self.start_export(copy_path=True)
        elif bid == "cmp-export-cancel":
            self.action_cancel()

    def action_cancel(self) -> None:
        if self._exporting:
            return
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(None)


class CompareSyncModal(ModalScreen[OperationOutcome | None]):
    """Pre-flight review and atomic symlink-proof copy dialog for Folder Compare `>` / `<` (F-1, F-2)."""

    AUTO_FOCUS = "#cmp-sync-commit"
    DEFAULT_CSS = """
    CompareSyncModal { align: center middle; }
    #cmp-sync-dialog { width: 88; max-width: 94%; height: auto; max-height: 90%; padding: 1 2; }
    #cmp-sync-summary { height: 1; margin-bottom: 1; }
    #cmp-sync-scroll { height: auto; max-height: 14; margin-bottom: 1; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("alt+c", "commit", "Commit"),
        Binding("alt+p", "cycle_policy", "Policy"),
    ]

    def __init__(
        self,
        *,
        row: FolderCompareRow,
        direction: str,
        left_root: str,
        right_root: str,
        src_path: str,
        dest_parent: str,
        needs_mkdir: bool = False,
        initial_policy: str = "keep_both",
    ) -> None:
        super().__init__()
        self.row = row
        self.direction = direction
        self.left_root = left_root
        self.right_root = right_root
        self.src_path = src_path
        self.dest_parent = dest_parent
        self.dest_root = right_root if direction == "left_to_right" else left_root
        self.needs_mkdir = bool(needs_mkdir)
        self.policy = initial_policy if initial_policy in POLICIES else "keep_both"
        self._can_commit = False
        self._copy_busy = False
        self._screen_closed = False

    def compose(self) -> ComposeResult:
        arrow = "LEFT → RIGHT" if self.direction == "left_to_right" else "RIGHT → LEFT"
        with Vertical(id="cmp-sync-dialog"):
            yield Static(f"COMPARE COPY · {arrow}", id="modal-title", markup=False)
            yield Static("", id="cmp-sync-summary", markup=False)
            with VerticalScroll(id="cmp-sync-scroll"):
                yield Static("", id="cmp-sync-body")
            with Horizontal(id="modal-buttons"):
                yield Button("Alt+C  Commit copy", id="cmp-sync-commit", variant="primary", compact=True)
                yield Button("Alt+P  Policy", id="cmp-sync-policy", compact=True)
                yield Button("esc  Cancel", id="cmp-sync-cancel", compact=True)

    def on_mount(self) -> None:
        self._refresh_preview()

    def on_unmount(self) -> None:
        self._screen_closed = True

    def _refresh_preview(self) -> None:
        """Compute read-only pre-flight review without creating any directories on disk (F-1)."""
        pal = _app_palette(self.app)
        src_p, dst_parent, needs_mkdir, err = plan_compare_row_copy(
            self.row,
            self.direction,
            self.left_root,
            self.right_root,
        )
        body = Text()
        blocked_reason = err or ""

        if src_p is not None and dst_parent is not None:
            self.src_path = src_p
            self.dest_parent = dst_parent
            self.needs_mkdir = needs_mkdir

        basename = os.path.basename(self.src_path.rstrip("\\/")) if self.src_path else ""
        raw_target = os.path.join(self.dest_parent, basename) if (self.dest_parent and basename) else ""

        src_size: int | None = None
        src_is_dir = False
        collision = False
        resolved_target = raw_target

        if not blocked_reason and self.src_path:
            try:
                src_st = os.lstat(to_native_path(self.src_path))
                src_is_dir = stat.S_ISDIR(src_st.st_mode)
                src_size = 0 if src_is_dir else int(src_st.st_size)
            except OSError as exc:
                blocked_reason = _sanitize_error_text(exc)

        if not blocked_reason and not self.needs_mkdir and raw_target:
            try:
                dst_st = os.lstat(to_native_path(raw_target))
            except FileNotFoundError:
                dst_st = None
            except OSError as exc:
                blocked_reason = _sanitize_error_text(exc)
                dst_st = None

            if dst_st is not None and not blocked_reason:
                collision = True
                if stat.S_ISLNK(dst_st.st_mode) or _is_reparse_point(dst_st):
                    blocked_reason = _SYMLINK_REFUSAL_MSG
                elif self.policy == "keep_both":
                    resolved_target = str(resolve_keep_both_path(Path(raw_target), set()))
                elif self.policy == "overwrite":
                    try:
                        src_st_cur = os.lstat(to_native_path(self.src_path))
                        if _is_same_filesystem_entry(src_st_cur, self.src_path, dst_st, raw_target):
                            blocked_reason = "Refused: cannot overwrite an item with itself."
                    except OSError as exc:
                        blocked_reason = _sanitize_error_text(exc)

        self._can_commit = not blocked_reason
        kind_lbl = "folder" if src_is_dir else "file"
        size_lbl = "dir" if src_is_dir else (fmt_bytes(src_size) if src_size is not None else "?")
        coll_lbl = "collision" if collision else "no collision"
        summary = f"1 {kind_lbl} · {size_lbl} · {coll_lbl} · {POLICY_LABELS[self.policy]}"
        if blocked_reason:
            summary += " · BLOCKED"
        self.query_one("#cmp-sync-summary", Static).update(summary)

        body.append("01 · ITEM\n", style=f"bold {pal['source']}")
        body.append(f"  Rel path:    {_single_line(self.row.rel_path)}\n", style=str(pal["ink"]))
        body.append(f"  Source:      {_single_line(self.src_path)}\n", style=str(pal["ink"]))
        body.append(f"  Dest folder: {_single_line(self.dest_parent)}\n", style=str(pal["ink"]))
        if self.needs_mkdir:
            body.append(
                "  ! Missing parent subfolder(s) will be created ONLY on Commit (Cancel touches nothing).\n",
                style=f"bold {pal['warn']}",
            )

        body.append("\n02 · TARGET & POLICY (Alt+P)\n", style=f"bold {pal['source']}")
        body.append(f"  Policy:      {POLICY_LABELS[self.policy]}\n", style=f"bold {pal['accent']}")
        if collision:
            if self.policy == "keep_both":
                body.append(
                    f"  Result:      {_single_line(os.path.basename(resolved_target))} (kept both)\n",
                    style=str(pal["warn"]),
                )
            elif self.policy == "skip":
                body.append("  Result:      SKIPPED (destination already exists)\n", style=str(pal["dim"]))
            else:
                body.append(
                    f"  Result:      OVERWRITES {_single_line(os.path.basename(raw_target))} atomically\n",
                    style=f"bold {pal['alert']}",
                )
        else:
            body.append(
                f"  Result:      Creates {_single_line(os.path.basename(raw_target))}\n",
                style=str(pal["ready"]),
            )

        body.append("\n03 · PREFLIGHT\n", style=f"bold {pal['source']}")
        if blocked_reason:
            body.append(f"  ✗ {_sanitize_error_text(blocked_reason)}\n", style=f"bold {pal['alert']}")
        else:
            body.append(
                "  ✓ Atomic symlink-proof copy ready · Cancel leaves disk untouched.\n",
                style=str(pal["ready"]),
            )

        self.query_one("#cmp-sync-body", Static).update(body)
        self.query_one("#cmp-sync-commit", Button).disabled = not self._can_commit

    def action_cycle_policy(self) -> None:
        if self._copy_busy:
            return
        idx = POLICIES.index(self.policy)
        self.policy = POLICIES[(idx + 1) % len(POLICIES)]
        self._refresh_preview()

    def _finish_copy(self, outcome: OperationOutcome) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        self._copy_busy = False
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(outcome)

    def action_commit(self) -> None:
        if self._copy_busy or self._screen_closed or self._closed or not self._can_commit:
            return
        self._copy_busy = True
        self.query_one("#cmp-sync-commit", Button).disabled = True
        self.query_one("#cmp-sync-policy", Button).disabled = True
        self.query_one("#cmp-sync-cancel", Button).disabled = True
        self.query_one("#cmp-sync-summary", Static).update("Copying atomically…")

        app_ref = self.app
        src_p = self.src_path
        dst_parent = self.dest_parent
        dst_root = self.dest_root
        pol = self.policy
        needs_mkdir = self.needs_mkdir

        def _worker() -> None:
            outcome = execute_compare_row_copy(
                src_p,
                dst_parent,
                dest_root=dst_root,
                policy=pol,
                needs_mkdir=needs_mkdir,
            )
            try:
                app_ref.call_from_thread(self._finish_copy, outcome)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name="folio-cmp-sync", daemon=True).start()

    def action_cancel(self) -> None:
        if self._copy_busy:
            return
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(None)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = str(event.button.id or "")
        if bid == "cmp-sync-commit":
            self.action_commit()
        elif bid == "cmp-sync-policy":
            self.action_cycle_policy()
        elif bid == "cmp-sync-cancel":
            self.action_cancel()


class HunkCopyConfirmModal(ModalScreen[bool]):
    """Explicit confirmation modal before splicing one text diff hunk into destination (R-CMPU-010)."""

    AUTO_FOCUS = "#cmp-hunk-confirm"
    DEFAULT_CSS = """
    HunkCopyConfirmModal { align: center middle; }
    #cmp-hunk-dialog { width: 82; max-width: 94%; height: auto; max-height: 85%; padding: 1 2; }
    #cmp-hunk-body { height: auto; margin-bottom: 1; }
    """
    BINDINGS = [
        Binding("escape", "cancel", "Cancel"),
        Binding("y", "confirm", "Confirm", show=False),
        Binding("n", "cancel", "Cancel", show=False),
    ]

    def __init__(
        self,
        *,
        hunk: FileDiffHunk,
        direction: str,
        left_path: str,
        right_path: str,
    ) -> None:
        super().__init__()
        self.hunk = hunk
        self.direction = direction
        self.left_path = left_path
        self.right_path = right_path
        self._screen_closed = False

    def compose(self) -> ComposeResult:
        arrow = "LEFT → RIGHT" if self.direction == "left_to_right" else "RIGHT → LEFT"
        with Vertical(id="cmp-hunk-dialog"):
            yield Static(f"APPLY HUNK #{self.hunk.hunk_id} · {arrow}", id="modal-title", markup=False)
            yield Static("", id="cmp-hunk-body")
            with Horizontal(id="modal-buttons"):
                yield Button("↵ Apply hunk", id="cmp-hunk-confirm", variant="primary", compact=True)
                yield Button("esc  Cancel", id="cmp-hunk-cancel", compact=True)

    def on_mount(self) -> None:
        pal = _app_palette(self.app)
        src_p = self.left_path if self.direction == "left_to_right" else self.right_path
        dst_p = self.right_path if self.direction == "left_to_right" else self.left_path
        l_cnt = max(0, self.hunk.left_end - self.hunk.left_start)
        r_cnt = max(0, self.hunk.right_end - self.hunk.right_start)
        body = Text()
        body.append(f"Hunk #{self.hunk.hunk_id}\n", style=f"bold {pal['accent']}")
        body.append(f"  Source:      {_single_line(src_p)}\n", style=str(pal["ink"]))
        body.append(f"  Destination: {_single_line(dst_p)}\n", style=str(pal["warn"]))
        body.append(
            f"  Line span:   L {self.hunk.left_start + 1}..{self.hunk.left_end} ({l_cnt} lines)  ↔  "
            f"R {self.hunk.right_start + 1}..{self.hunk.right_end} ({r_cnt} lines)\n\n",
            style=str(pal["dim"]),
        )
        body.append(
            "Destination will be updated atomically after verifying its SHA-256 hash.\n"
            "Cancel writes zero bytes.",
            style=str(pal["ink"]),
        )
        self.query_one("#cmp-hunk-body", Static).update(body)

    def on_unmount(self) -> None:
        self._screen_closed = True

    def action_confirm(self) -> None:
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(True)

    def action_cancel(self) -> None:
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(False)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "cmp-hunk-confirm":
            self.action_confirm()
        elif event.button.id == "cmp-hunk-cancel":
            self.action_cancel()


class CompareScreen(ModalScreen[bool]):
    """Full-screen Option A Compare Workbench supporting Folder, Side-by-Side/Unified, and Hex Diff."""

    AUTO_FOCUS = "#cmp-folder-table"
    DEFAULT_CSS = """
    CompareScreen { align: center middle; }
    #cmp-root { width: 100%; height: 100%; }
    #cmp-header { height: auto; min-height: 2; max-height: 3; width: 100%; }
    #cmp-filter-row { height: 1; width: 100%; }
    #cmp-filter-lbl { width: auto; height: 1; }
    #cmp-filter-input { width: 1fr; height: 1; border: none; }
    #cmp-filter-input:focus { background: $selected; border-left: heavy $accent; }
    #cmp-folder-table { width: 100%; height: 1fr; }
    #cmp-folder-table:focus { border-left: heavy $accent; }
    #cmp-file-view { width: 100%; height: 1fr; }
    #cmp-file-view:focus { border-left: heavy $accent; }
    #cmp-footer { height: 1; width: 100%; }
    .hidden { display: none; }
    """
    BINDINGS = [
        Binding("escape", "escape_back", "Back / Close"),
        Binding("alt+z", "toggle_diff_zoom", "Zoom", show=False),
        Binding("greater_than_sign", "copy_side('left_to_right')", "Copy L->R", show=False),
        Binding("less_than_sign", "copy_side('right_to_left')", "Copy R->L", show=False),
        Binding("right_square_bracket", "step_diff('next')", "Next diff", show=False),
        Binding("left_square_bracket", "step_diff('prev')", "Prev diff", show=False),
        Binding("slash", "focus_filter", "Filter", show=False),
        Binding("E", "open_export", "Export", show=False),
        Binding("ctrl+e", "open_export", "Export", show=False),
        Binding("1", "set_filter('all')", "All", show=False),
        Binding("2", "set_filter('diff')", "Diff", show=False),
        Binding("3", "set_filter('left_only')", "Left", show=False),
        Binding("4", "set_filter('right_only')", "Right", show=False),
        Binding("5", "set_filter('same')", "Same", show=False),
        Binding("6", "set_filter('link_error')", "Links/Err", show=False),
        Binding("m", "cycle_mode", "Mode", show=False),
        Binding("r", "refresh_compare", "Refresh", show=False),
        Binding("u", "toggle_unified", "Unified", show=False),
        Binding("h", "toggle_hex", "Hex", show=False),
        Binding("w", "toggle_ignore_ws", "Ignore WS", show=False),
        Binding("i", "toggle_ignore_case", "Ignore case", show=False),
        Binding("l", "toggle_ignore_eol", "Ignore EOL", show=False),
        Binding("pageup", "page_up", "Page Up", show=False, priority=True),
        Binding("pagedown", "page_down", "Page Down", show=False, priority=True),
    ]

    def __init__(
        self,
        left_path: str,
        right_path: str,
        *,
        initial_kind: str = "folder",
        mode: str = "fast",
        initial_mode: str | None = None,
        folder_options: FolderCompareOptions | None = None,
        file_options: FileDiffOptions | None = None,
        default_export_dir: str = "",
    ) -> None:
        super().__init__()
        self.left_root: str = str(left_path)
        self.right_root: str = str(right_path)
        self.initial_kind: str = "file" if initial_kind == "file" else "folder"
        eff_mode = initial_mode if initial_mode is not None else mode
        self.mode: str = eff_mode if eff_mode in COMPARE_MODES else "fast"
        self._base_folder_options: FolderCompareOptions = (
            folder_options if folder_options is not None else FolderCompareOptions(mode=self.mode)
        )
        self._base_file_options: FileDiffOptions = (
            file_options if file_options is not None else FileDiffOptions()
        )
        self._default_export_dir: str = str(default_export_dir or "")

        self.active_view: str = self.initial_kind
        self.active_filter: str = "all"
        self.filter_query: str = ""
        self.modified: bool = False
        self._screen_closed: bool = False

        self._folder_result: FolderCompareResult | None = None
        self._file_result: FileDiffResult | None = None
        self._hex_result: HexDiffResult | None = None

        self._folder_gen: int = 0
        self._file_gen: int = 0
        self._hex_gen: int = 0

        self._folder_cancel: threading.Event | None = None
        self._file_cancel: threading.Event | None = None
        self._hex_cancel: threading.Event | None = None

        self._folder_busy: bool = False
        self._file_busy: bool = False
        self._hex_busy: bool = False
        self._hunk_busy: bool = False
        self._folder_dirty: bool = False

        self._current_file_left: str = self.left_root if self.initial_kind == "file" else ""
        self._current_file_right: str = self.right_root if self.initial_kind == "file" else ""
        self._current_file_rel: str = ""
        self._hex_offset: int = 0

        self._ignore_whitespace: bool = bool(self._base_file_options.ignore_whitespace)
        self._ignore_case: bool = bool(self._base_file_options.ignore_case)
        self._ignore_eol: bool = bool(self._base_file_options.ignore_eol)

        self._progress_subtitle: str = ""
        self._status_notice: str = ""
        self.diff_zoomed: bool = False

    def compose(self) -> ComposeResult:
        with Vertical(id="cmp-root"):
            yield CompareHeaderBar(id="cmp-header")
            with Horizontal(id="cmp-filter-row", classes="hidden"):
                yield Static("/ Filter: ", id="cmp-filter-lbl", markup=False)
                yield Input(
                    placeholder="Filter relative path… (Enter apply · Esc close)",
                    id="cmp-filter-input",
                )
            yield CompareFolderTable(
                id="cmp-folder-table",
                classes="hidden" if self.initial_kind == "file" else "",
            )
            yield CompareFileDiffView(
                id="cmp-file-view",
                classes="" if self.initial_kind == "file" else "hidden",
            )
            yield Static("", id="cmp-footer")

    def on_mount(self) -> None:
        if self.initial_kind == "file":
            l_name = os.path.basename(self.left_root.rstrip("\\/")) or self.left_root
            r_name = os.path.basename(self.right_root.rstrip("\\/")) or self.right_root
            self._current_file_rel = l_name if l_name == r_name else f"{l_name} vs {r_name}"
            self.active_view = "file"
            self.query_one("#cmp-file-view", CompareFileDiffView).focus()
            self._refresh_header()
            self._refresh_footer()
            self._start_file_diff(reset_scroll=True)
        else:
            self.active_view = "folder"
            self._refresh_header()
            self._refresh_footer()
            self.start_folder_compare(reset_cursor=True)

    def on_unmount(self) -> None:
        self._screen_closed = True
        for ev in (self._folder_cancel, self._file_cancel, self._hex_cancel):
            if ev is not None:
                ev.set()
        self._folder_cancel = None
        self._file_cancel = None
        self._hex_cancel = None

    def on_resize(self, _event: events.Resize) -> None:
        if not self._screen_closed and not self._closed and self.is_attached:
            self._refresh_footer()

    def on_key(self, event: events.Key) -> None:
        if self._screen_closed or self._closed or self.active_view != "file":
            return
        if event.key in {"up", "down", "j", "k", "g", "G", "home", "end"}:
            self.call_after_refresh(self._refresh_header)

    def _set_notice(self, message: str) -> None:
        self._status_notice = _sanitize_error_text(message)
        if self.is_attached:
            table = self.query_one("#cmp-folder-table", CompareFolderTable)
            table.status_notice = self._status_notice
            if self.active_view == "folder":
                table.refresh()
            self._refresh_header()
            self._refresh_footer()

    def _folder_summary_subtitle(self) -> str:
        if self._progress_subtitle:
            return self._progress_subtitle
        if self._status_notice:
            return self._status_notice
        if self._folder_result is None:
            return "Ready"
        r = self._folder_result
        return (
            f"{r.mode.upper()} · {len(r.rows):,} items · "
            f"{r.counts.get('diff', 0)} diff · {fmt_bytes(r.bytes_read)} read · "
            f"{r.elapsed_s * 1000:.0f} ms"
        )

    def _refresh_header(self) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        header = self.query_one("#cmp-header", CompareHeaderBar)
        if self.active_view == "folder":
            counts = (
                dict(self._folder_result.counts)
                if self._folder_result is not None
                else {"all": 0, "diff": 0, "left_only": 0, "right_only": 0, "same": 0, "link": 0, "error": 0}
            )
            header.update_folder_header(
                self.left_root,
                self.right_root,
                self.mode,
                self.active_filter,
                counts,
                self._folder_summary_subtitle(),
                filter_query=self.filter_query,
                busy=self._folder_busy,
            )
            return

        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        view_mode = file_view.view_mode
        hunk_pos = ""
        hex_info = ""
        if self._file_busy:
            hunk_pos = "Loading diff…"
        elif view_mode == "hex":
            if self._hex_busy:
                hex_info = "Scanning binary diff… (Esc cancels)"
            elif self._hex_result is not None:
                hr = self._hex_result
                hex_info = (
                    f"0x{hr.offset:08X} · {hr.changed_bytes:,} diff B · "
                    f"L:{fmt_bytes(hr.left_total_size)} R:{fmt_bytes(hr.right_total_size)}"
                )
        elif self._file_result is not None:
            fr = self._file_result
            if fr.status == "ok":
                cur_h = file_view.current_hunk_id()
                hunk_pos = (
                    f"Hunk {cur_h or 0}/{len(fr.hunks)} "
                    f"(+{fr.added_lines}/-{fr.deleted_lines}/~{fr.replaced_lines})"
                )
            else:
                hunk_pos = fr.status.upper()

        header.update_file_header(
            self._current_file_rel,
            hunk_pos,
            view_mode=view_mode,
            ignore_ws=self._ignore_whitespace,
            ignore_case=self._ignore_case,
            ignore_eol=self._ignore_eol,
            is_direct=(self.initial_kind == "file"),
            hex_info=hex_info,
        )

    def _refresh_footer(self) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        pal = _app_palette(self.app)
        txt = Text(no_wrap=True, overflow="crop")
        if self.active_view == "folder":
            hints = [
                ("↵", "Diff"),
                ("/", "Filter"),
                ("1-6", "Status"),
                ("m", "Mode"),
                (">", "L→R"),
                ("<", "R→L"),
                ("Alt+Z", "Zoom"),
                ("r", "Refresh"),
                ("E", "Export"),
                ("Esc", "Cancel" if self._folder_busy else "Close"),
            ]
        else:
            file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
            esc_lbl = (
                "Cancel"
                if (self._file_busy or self._hex_busy)
                else ("Close" if self.initial_kind == "file" else "Back")
            )
            if file_view.view_mode == "hex":
                hints = [
                    ("↑↓", "Scroll"),
                    ("PgUp/Dn", "64KB"),
                    ("]/[", "Diff"),
                    ("h", "Text"),
                    ("Alt+Z", "Zoom"),
                    ("E", "Export"),
                    ("Esc", esc_lbl),
                ]
            else:
                hints = [
                    ("↑↓", "Scroll"),
                    ("]/[", "Hunk"),
                    ("u", "Unified"),
                    ("h", "Hex"),
                    ("w/i/l", "Opts"),
                    ("Alt+Z", "Zoom"),
                    (">", "L→R"),
                    ("<", "R→L"),
                    ("E", "Export"),
                    ("Esc", esc_lbl),
                ]

        for idx, (k, desc) in enumerate(hints):
            if idx:
                txt.append("  ")
            txt.append(f" {k} ", style=f"bold {pal['accent']} on {pal['elevated']}")
            txt.append(f" {desc}", style=str(pal["dim"]))

        if self._status_notice:
            txt.append("   │ ", style=str(pal["track"]))
            txt.append(_single_line(self._status_notice), style=f"bold {pal['warn']}")

        self.query_one("#cmp-footer", Static).update(txt)

    # --- Folder Compare Lifecycle (R-CMPU-003, R-CMPU-005) ---

    def _apply_folder_filter(self, *, preserve_rel: str | None = None) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        table = self.query_one("#cmp-folder-table", CompareFolderTable)
        if preserve_rel is None:
            sel = table.selected_row()
            preserve_rel = sel.rel_path if sel is not None else ""
        rows = (
            filter_folder_rows_ui(
                self._folder_result.rows,
                kind=self.active_filter,
                query=self.filter_query,
            )
            if self._folder_result is not None
            else ()
        )
        left_lbl = os.path.basename(self.left_root.rstrip("\\/")) or self.left_root
        right_lbl = os.path.basename(self.right_root.rstrip("\\/")) or self.right_root
        table.status_notice = self._status_notice
        table.set_rows(rows, left_label=left_lbl, right_label=right_lbl, preserve_rel=preserve_rel)
        self._refresh_header()
        self._refresh_footer()

    def _apply_folder_progress(self, gen: int, prog: FolderCompareProgress) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if gen != self._folder_gen or not self._folder_busy:
            return
        self._progress_subtitle = (
            f"Scanning ({prog.phase}) · {prog.discovered_entries:,} items · "
            f"{prog.verified_pairs:,}/{prog.total_pairs:,} pairs · "
            f"{fmt_bytes(prog.bytes_read)} · Esc cancels"
        )
        self._refresh_header()
        self._refresh_footer()

    def _apply_folder_result(
        self,
        gen: int,
        result: FolderCompareResult,
        preserve_rel: str,
    ) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if gen != self._folder_gen:
            return
        self._folder_busy = False
        self._folder_cancel = None
        self._folder_dirty = False
        self._folder_result = result
        self._progress_subtitle = ""

        if result.error:
            self._status_notice = f"Compare error: {_sanitize_error_text(result.error)}"
        elif result.cancelled:
            self._status_notice = "Folder scan cancelled. Press r to re-run."
        elif result.truncated:
            self._status_notice = f"Result truncated at limit ({len(result.rows):,} rows)."
        else:
            self._status_notice = ""

        self._apply_folder_filter(preserve_rel=preserve_rel)

    def start_folder_compare(self, reset_cursor: bool = False) -> None:
        """Cancel any active folder worker, bump generation, and run ``compare_folders`` off UI thread."""
        if self._screen_closed or self._closed:
            return
        if self._folder_cancel is not None:
            self._folder_cancel.set()

        self._folder_gen += 1
        gen = self._folder_gen
        cancel_event = threading.Event()
        self._folder_cancel = cancel_event
        self._folder_busy = True
        self._progress_subtitle = f"Scanning ({self.mode.upper()})… · Esc cancels"

        preserve_rel = ""
        if not reset_cursor and self.is_attached:
            sel = self.query_one("#cmp-folder-table", CompareFolderTable).selected_row()
            if sel is not None:
                preserve_rel = sel.rel_path

        opts = replace(self._base_folder_options, mode=self.mode)
        app_ref = self.app
        left_root = self.left_root
        right_root = self.right_root

        self._refresh_header()
        self._refresh_footer()

        def _worker() -> None:
            last_emit = [0.0]

            def _on_progress(prog: FolderCompareProgress) -> None:
                if cancel_event.is_set():
                    return
                now = time.monotonic()
                if prog.phase != "done" and (now - last_emit[0]) < _PROGRESS_THROTTLE_S:
                    return
                last_emit[0] = now
                try:
                    app_ref.call_from_thread(self._apply_folder_progress, gen, prog)
                except RuntimeError:
                    pass

            result = compare_folders(
                left_root,
                right_root,
                opts,
                cancel_event=cancel_event,
                on_progress=_on_progress,
            )
            try:
                app_ref.call_from_thread(self._apply_folder_result, gen, result, preserve_rel)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name=f"folio-cmp-folder-{gen}", daemon=True).start()

    # --- File & Hex Diff Lifecycle (R-CMPU-006, R-CMPU-007, R-CMPU-008) ---

    def _set_diff_zoom(self, enabled: bool) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            self.diff_zoomed = bool(enabled)
            return
        self.diff_zoomed = bool(enabled)
        header = self.query_one("#cmp-header", CompareHeaderBar)
        filter_row = self.query_one("#cmp-filter-row", Horizontal)
        footer = self.query_one("#cmp-footer", Static)
        table = self.query_one("#cmp-folder-table", CompareFolderTable)
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        table.zoomed = self.diff_zoomed
        file_view.zoomed = self.diff_zoomed
        header.set_class(self.diff_zoomed, "hidden")
        footer.set_class(self.diff_zoomed, "hidden")
        if self.diff_zoomed:
            filter_row.add_class("hidden")
        if self.active_view == "file":
            file_view.refresh()
        else:
            table.refresh()
        if not self.diff_zoomed:
            self._refresh_header()
            self._refresh_footer()

    def action_toggle_diff_zoom(self) -> None:
        if self._screen_closed or self._closed or isinstance(self.focused, Input):
            return
        self._set_diff_zoom(not self.diff_zoomed)

    def _enter_file_view(self) -> None:
        if self.diff_zoomed:
            self._set_diff_zoom(False)
        self.active_view = "file"
        self.query_one("#cmp-filter-row", Horizontal).add_class("hidden")
        self.query_one("#cmp-folder-table", CompareFolderTable).add_class("hidden")
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        file_view.remove_class("hidden")
        file_view.focus()
        self._refresh_header()
        self._refresh_footer()

    def _return_to_folder_view(self) -> None:
        if self.diff_zoomed:
            self._set_diff_zoom(False)
        for ev in (self._file_cancel, self._hex_cancel):
            if ev is not None:
                ev.set()
        self._file_cancel = None
        self._hex_cancel = None
        self._file_busy = False
        self._hex_busy = False
        self._file_gen += 1
        self._hex_gen += 1

        self.active_view = "folder"
        self.query_one("#cmp-file-view", CompareFileDiffView).add_class("hidden")
        table = self.query_one("#cmp-folder-table", CompareFolderTable)
        table.remove_class("hidden")
        table.focus()
        self._status_notice = ""
        table.status_notice = ""
        self._refresh_header()
        self._refresh_footer()
        if self._folder_dirty:
            self.start_folder_compare(reset_cursor=False)

    def _apply_file_diff_result(
        self,
        gen: int,
        res: FileDiffResult,
        hex_res: HexDiffResult | None,
        reset_scroll: bool,
        prefer_view: str | None,
    ) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if gen != self._file_gen:
            return
        self._file_busy = False
        self._file_cancel = None
        # F-5: always keep _file_result populated (including binary/oversized) for Export exclusivity
        self._file_result = res

        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        left_lbl = os.path.basename(res.left_path.rstrip("\\/")) or res.left_path
        right_lbl = os.path.basename(res.right_path.rstrip("\\/")) or res.right_path
        file_view.set_file_diff(res, left_label=left_lbl, right_label=right_lbl, reset_scroll=reset_scroll)

        if res.status in {"binary", "oversized"} and hex_res is not None:
            self._hex_result = hex_res
            self._hex_offset = hex_res.offset
            file_view.set_hex_diff(hex_res, left_label=left_lbl, right_label=right_lbl)
            file_view.set_view_mode("hex")
            reason = "Binary file detected" if res.status == "binary" else "Oversized file"
            self._status_notice = f"{reason} — switched to 64 KB Hex Diff."
        else:
            if prefer_view in {"split", "unified"}:
                file_view.set_view_mode(prefer_view)
            elif file_view.view_mode == "hex":
                file_view.set_view_mode("split")
            if res.status == "identical":
                self._status_notice = "Files are identical under current diff options."
            elif res.status == "error":
                self._status_notice = f"Diff error: {_sanitize_error_text(res.error or 'failed')}"
            elif res.status == "link":
                self._status_notice = "Symbolic link cannot be diffed."
            else:
                self._status_notice = ""

        self._refresh_header()
        self._refresh_footer()

    def _start_file_diff(
        self,
        *,
        reset_scroll: bool = True,
        prefer_view: str | None = None,
    ) -> None:
        if self._screen_closed or self._closed or not self._current_file_left or not self._current_file_right:
            return
        if self._file_cancel is not None:
            self._file_cancel.set()
        if self._hex_cancel is not None:
            self._hex_cancel.set()
            self._hex_cancel = None
            self._hex_busy = False

        self._file_gen += 1
        gen = self._file_gen
        cancel_event = threading.Event()
        self._file_cancel = cancel_event
        self._file_busy = True

        opts = replace(
            self._base_file_options,
            ignore_whitespace=self._ignore_whitespace,
            ignore_case=self._ignore_case,
            ignore_eol=self._ignore_eol,
        )
        app_ref = self.app
        left_p = self._current_file_left
        right_p = self._current_file_right

        self._refresh_header()
        self._refresh_footer()

        def _worker() -> None:
            if cancel_event.is_set():
                return
            res = compare_text_files(left_p, right_p, opts)
            if cancel_event.is_set():
                return
            hex_res: HexDiffResult | None = None
            if res.status in {"binary", "oversized"}:
                hex_res = compare_binary_window(
                    left_p,
                    right_p,
                    offset=0,
                    window_bytes=DEFAULT_HEX_WINDOW_BYTES,
                    follow_symlinks=opts.follow_symlinks,
                )
                if cancel_event.is_set():
                    return
            try:
                app_ref.call_from_thread(
                    self._apply_file_diff_result,
                    gen,
                    res,
                    hex_res,
                    reset_scroll,
                    prefer_view,
                )
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name=f"folio-cmp-file-{gen}", daemon=True).start()

    def _apply_hex_window_result(
        self,
        gen: int,
        hex_res: HexDiffResult,
        notice: str = "",
    ) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if gen != self._hex_gen:
            return
        self._hex_busy = False
        self._hex_cancel = None
        self._hex_result = hex_res
        self._hex_offset = hex_res.offset

        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        left_lbl = os.path.basename(hex_res.left_path.rstrip("\\/")) or hex_res.left_path
        right_lbl = os.path.basename(hex_res.right_path.rstrip("\\/")) or hex_res.right_path
        file_view.set_hex_diff(hex_res, left_label=left_lbl, right_label=right_lbl)
        file_view.set_view_mode("hex")
        if hex_res.status == "error":
            self._status_notice = f"Hex diff error: {_sanitize_error_text(hex_res.error or 'failed')}"
        elif hex_res.status == "link":
            self._status_notice = "Symbolic link cannot be opened in Hex Diff."
        else:
            self._status_notice = _sanitize_error_text(notice)
        self._refresh_header()
        self._refresh_footer()

    def _start_hex_window(self, offset: int, *, notice: str = "") -> None:
        if self._screen_closed or self._closed or not self._current_file_left or not self._current_file_right:
            return
        if self._hex_cancel is not None:
            self._hex_cancel.set()

        self._hex_gen += 1
        gen = self._hex_gen
        cancel_event = threading.Event()
        self._hex_cancel = cancel_event
        self._hex_busy = True

        app_ref = self.app
        left_p = self._current_file_left
        right_p = self._current_file_right
        follow_symlinks = self._base_file_options.follow_symlinks
        safe_off = max(0, (int(offset) // HEX_ROW_BYTES) * HEX_ROW_BYTES)

        self._refresh_header()
        self._refresh_footer()

        def _worker() -> None:
            if cancel_event.is_set():
                return
            hex_res = compare_binary_window(
                left_p,
                right_p,
                offset=safe_off,
                window_bytes=DEFAULT_HEX_WINDOW_BYTES,
                follow_symlinks=follow_symlinks,
            )
            if cancel_event.is_set():
                return
            try:
                app_ref.call_from_thread(self._apply_hex_window_result, gen, hex_res, notice)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name=f"folio-cmp-hex-{gen}", daemon=True).start()

    def open_selected_file_diff(self, row: FolderCompareRow | None = None) -> None:
        """Open selected paired regular file into Side-by-Side text diff or auto-routed Hex Diff."""
        if self._screen_closed or self._closed or self.active_view != "folder":
            return
        target_row = (
            row
            if row is not None
            else self.query_one("#cmp-folder-table", CompareFolderTable).selected_row()
        )
        if target_row is None:
            self._set_notice("No row selected.")
            return
        if target_row.is_link or target_row.status == "link":
            self._set_notice("Symbolic link rows cannot be opened in File Diff.")
            return
        if target_row.status == "error":
            self._set_notice(f"Error row: {_sanitize_error_text(target_row.error or 'unreadable')}")
            return
        if target_row.is_dir or target_row.status == "type_mismatch":
            self._set_notice("Only paired regular files can be opened in File Diff.")
            return
        if not target_row.left_path or not target_row.right_path:
            self._set_notice("One-sided item — press > or < to copy to the opposite side.")
            return

        self._current_file_left = target_row.left_path
        self._current_file_right = target_row.right_path
        self._current_file_rel = target_row.rel_path
        self._file_result = None
        self._hex_result = None
        self._hex_offset = 0
        self._status_notice = ""
        self._enter_file_view()
        self._start_file_diff(reset_scroll=True)

    # --- Navigation, Filter, Mode & Diff Actions ---

    def on_compare_row_activated(self, event: CompareRowActivated) -> None:
        if not self._screen_closed and not self._closed and self.active_view == "folder":
            self.open_selected_file_diff(row=event.row)

    def on_compare_header_action(self, event: CompareHeaderAction) -> None:
        if self._screen_closed or self._closed:
            return
        if event.action == "export":
            self.action_open_export()
        elif event.action == "close":
            self.action_escape_back()
        elif event.action == "filter":
            if self.active_view == "folder" and event.value in COMPARE_FILTER_KINDS:
                self.active_filter = event.value
                self._apply_folder_filter()

    def action_set_filter(self, kind: str) -> None:
        if isinstance(self.focused, Input) or self.active_view != "folder":
            return
        if kind not in COMPARE_FILTER_KINDS:
            return
        self.active_filter = kind
        self._apply_folder_filter()

    def action_focus_filter(self) -> None:
        if isinstance(self.focused, Input) or self.active_view != "folder":
            return
        self.query_one("#cmp-filter-row", Horizontal).remove_class("hidden")
        inp = self.query_one("#cmp-filter-input", Input)
        inp.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "cmp-filter-input":
            self.filter_query = event.value
            self._apply_folder_filter()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "cmp-filter-input":
            self.filter_query = event.value
            self._apply_folder_filter()
            if not self.filter_query.strip():
                self.query_one("#cmp-filter-row", Horizontal).add_class("hidden")
            self.query_one("#cmp-folder-table", CompareFolderTable).focus()

    def action_cycle_mode(self) -> None:
        if isinstance(self.focused, Input) or self.active_view != "folder":
            return
        idx = COMPARE_MODES.index(self.mode)
        self.mode = COMPARE_MODES[(idx + 1) % len(COMPARE_MODES)]
        self.start_folder_compare(reset_cursor=False)

    def action_refresh_compare(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.active_view == "folder":
            self.start_folder_compare(reset_cursor=False)
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode == "hex":
            self._start_hex_window(self._hex_offset)
        else:
            self._start_file_diff(reset_scroll=False, prefer_view=file_view.view_mode)

    def action_toggle_unified(self) -> None:
        if isinstance(self.focused, Input) or self.active_view != "file":
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if self._file_result is not None and self._file_result.status in {"binary", "oversized"}:
            self._set_notice("Unified text diff is unavailable for binary/oversized files.")
            return
        next_mode = "split" if file_view.view_mode == "unified" else "unified"
        file_view.set_view_mode(next_mode)
        self._refresh_header()
        self._refresh_footer()

    def action_toggle_hex(self) -> None:
        if isinstance(self.focused, Input) or self.active_view != "file":
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode == "hex":
            if self._file_result is not None and self._file_result.status in {"binary", "oversized"}:
                self._set_notice("Binary/oversized files remain in Hex Diff mode.")
                return
            file_view.set_view_mode("split")
            self._refresh_header()
            self._refresh_footer()
        else:
            self._start_hex_window(0)

    def _toggle_text_option(self, attr_name: str) -> None:
        if isinstance(self.focused, Input) or self.active_view != "file":
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if (
            file_view.view_mode == "hex"
            and self._file_result is not None
            and self._file_result.status in {"binary", "oversized"}
        ):
            self._set_notice("Text diff options do not apply to binary/oversized Hex Diff.")
            return
        setattr(self, attr_name, not getattr(self, attr_name))
        prefer = file_view.view_mode if file_view.view_mode in {"split", "unified"} else "split"
        self._start_file_diff(reset_scroll=False, prefer_view=prefer)

    def action_toggle_ignore_ws(self) -> None:
        self._toggle_text_option("_ignore_whitespace")

    def action_toggle_ignore_case(self) -> None:
        self._toggle_text_option("_ignore_case")

    def action_toggle_ignore_eol(self) -> None:
        self._toggle_text_option("_ignore_eol")

    def action_page_down(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.active_view == "folder":
            self.query_one("#cmp-folder-table", CompareFolderTable).page_move(1)
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode != "hex":
            step = max(1, file_view.visible_row_count() - 2)
            file_view.jump_to_row(file_view.cursor_row + step)
            self._refresh_header()
            return
        if self._hex_result is None or self._hex_busy:
            return
        win_bytes = self._hex_result.window_bytes or DEFAULT_HEX_WINDOW_BYTES
        max_size = max(self._hex_result.left_total_size, self._hex_result.right_total_size)
        last_valid = 0 if max_size <= 0 else ((max_size - 1) // win_bytes) * win_bytes
        cur_off = self._hex_result.offset
        if cur_off >= last_valid or cur_off + win_bytes >= max_size:
            self._set_notice(f"Already at final 64 KB hex window (0x{cur_off:08X}).")
            return
        next_off = min(last_valid, cur_off + win_bytes)
        self._start_hex_window(next_off)

    def action_page_up(self) -> None:
        if isinstance(self.focused, Input):
            return
        if self.active_view == "folder":
            self.query_one("#cmp-folder-table", CompareFolderTable).page_move(-1)
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode != "hex":
            step = max(1, file_view.visible_row_count() - 2)
            file_view.jump_to_row(max(0, file_view.cursor_row - step))
            self._refresh_header()
            return
        if self._hex_result is None or self._hex_busy:
            return
        win_bytes = self._hex_result.window_bytes or DEFAULT_HEX_WINDOW_BYTES
        cur_off = self._hex_result.offset
        prev_off = max(0, cur_off - win_bytes)
        if prev_off == cur_off:
            self._set_notice("Already at start of file (0x00000000).")
            return
        self._start_hex_window(prev_off)

    def _apply_hex_jump_result(
        self,
        gen: int,
        found_offset: int | None,
        hex_res: HexDiffResult | None,
        direction: str,
        cancelled: bool,
    ) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if gen != self._hex_gen:
            return
        self._hex_busy = False
        self._hex_cancel = None

        if cancelled:
            self._set_notice("Binary diff scan cancelled.")
            return
        if found_offset is None:
            msg = (
                "No further binary differences."
                if direction == "next"
                else "No previous binary differences."
            )
            self._set_notice(msg)
            return

        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if hex_res is not None:
            self._hex_result = hex_res
            self._hex_offset = hex_res.offset
            left_lbl = os.path.basename(hex_res.left_path.rstrip("\\/")) or hex_res.left_path
            right_lbl = os.path.basename(hex_res.right_path.rstrip("\\/")) or hex_res.right_path
            file_view.set_hex_diff(hex_res, left_label=left_lbl, right_label=right_lbl)
            file_view.set_view_mode("hex")
            row_idx = max(0, (found_offset - hex_res.offset) // HEX_ROW_BYTES)
            file_view.jump_to_row(row_idx)
        elif self._hex_result is not None:
            row_idx = max(0, (found_offset - self._hex_result.offset) // HEX_ROW_BYTES)
            file_view.jump_to_row(row_idx)
        self._set_notice(f"Jumped to binary diff at 0x{found_offset:08X}.")

    def action_step_diff(self, direction: str = "next") -> None:
        """Step to next/prev text hunk (split or unified) or run cancellable binary diff jump (F-3, F-5)."""
        if isinstance(self.focused, Input) or self.active_view != "file":
            return
        if direction not in {"next", "prev"}:
            return

        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode != "hex":
            if (
                self._file_result is None
                or self._file_result.status != "ok"
                or not self._file_result.hunks
            ):
                self._set_notice("No text hunks to navigate.")
                return
            target_row = file_view.step_active_hunk(direction)
            if target_row is None:
                self._set_notice("No text hunks to navigate.")
                return
            file_view.jump_to_row(target_row)
            hid = file_view.current_hunk_id()
            if hid is not None:
                self._set_notice(f"Hunk {hid}/{len(self._file_result.hunks)}.")
            else:
                self._refresh_header()
                self._refresh_footer()
            return

        if not self._current_file_left or not self._current_file_right:
            return

        # F-5: "next" passes cur_row_offset + 16 (inclusive scan), "prev" passes cur_row_offset (exclusive scan)
        cur_row_off = file_view.current_hex_row_offset()
        if direction == "next":
            if self._hex_result is not None and len(self._hex_result.rows) > 0:
                start_offset = cur_row_off + HEX_ROW_BYTES
            else:
                start_offset = 0
        else:
            start_offset = cur_row_off
            if start_offset <= 0:
                self._set_notice("No previous binary differences.")
                return

        if self._hex_cancel is not None:
            self._hex_cancel.set()

        self._hex_gen += 1
        gen = self._hex_gen
        cancel_event = threading.Event()
        self._hex_cancel = cancel_event
        self._hex_busy = True

        app_ref = self.app
        left_p = self._current_file_left
        right_p = self._current_file_right
        follow_symlinks = self._base_file_options.follow_symlinks
        cur_win = self._hex_result

        self._refresh_header()
        self._refresh_footer()

        def _worker() -> None:
            found = find_next_binary_diff_offset(
                left_p,
                right_p,
                start_offset=start_offset,
                direction=direction,
                follow_symlinks=follow_symlinks,
                cancel_event=cancel_event,
            )
            if cancel_event.is_set():
                try:
                    app_ref.call_from_thread(self._apply_hex_jump_result, gen, None, None, direction, True)
                except RuntimeError:
                    pass
                return
            if found is None:
                try:
                    app_ref.call_from_thread(self._apply_hex_jump_result, gen, None, None, direction, False)
                except RuntimeError:
                    pass
                return

            new_hex: HexDiffResult | None = None
            in_current_window = (
                cur_win is not None
                and len(cur_win.rows) > 0
                and cur_win.offset <= found < cur_win.offset + len(cur_win.rows) * HEX_ROW_BYTES
            )
            if not in_current_window:
                new_hex = compare_binary_window(
                    left_p,
                    right_p,
                    offset=found,
                    window_bytes=DEFAULT_HEX_WINDOW_BYTES,
                    follow_symlinks=follow_symlinks,
                )
                if cancel_event.is_set():
                    try:
                        app_ref.call_from_thread(
                            self._apply_hex_jump_result, gen, None, None, direction, True
                        )
                    except RuntimeError:
                        pass
                    return

            try:
                app_ref.call_from_thread(self._apply_hex_jump_result, gen, found, new_hex, direction, False)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name=f"folio-cmp-hex-jump-{gen}", daemon=True).start()

    # --- Reviewed Copy & Hunk Copy Actions (R-CMPU-009, R-CMPU-010) ---

    def _on_sync_modal_done(self, outcome: OperationOutcome | None) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if outcome is None:
            self._set_notice("Copy cancelled — no files modified.")
            return
        if outcome.succeeded:
            self.modified = True
            dst_name = os.path.basename(outcome.succeeded[0][1])
            self._set_notice(f"Copied {_sanitize_error_text(dst_name)}. Re-comparing…")
            _log_app_event(self.app, f"Compare copied {dst_name}", "information")
            self.start_folder_compare(reset_cursor=False)
        elif outcome.skipped:
            self._set_notice("Copy skipped (destination already exists).")
        elif outcome.failed:
            self._set_notice(f"Copy failed: {_sanitize_error_text(outcome.failed[0][1])}")

    def _finish_hunk_copy(self, res: HunkCopyResult) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        self._hunk_busy = False
        if not res.ok:
            self._set_notice(f"Hunk copy refused: {_sanitize_error_text(res.error or 'failed')}")
            return
        self.modified = True
        self._folder_dirty = True
        self._set_notice(
            f"Applied hunk #{res.hunk_id} ({res.bytes_written:,} B, {res.preserved_eol}). Re-diffing…"
        )
        _log_app_event(
            self.app,
            f"Compare applied hunk #{res.hunk_id} to {os.path.basename(res.target_path)}",
            "information",
        )
        if self.active_view != "file":
            self.start_folder_compare(reset_cursor=False)
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        prefer = file_view.view_mode if file_view.view_mode in {"split", "unified"} else "split"
        self._start_file_diff(reset_scroll=False, prefer_view=prefer)

    def _on_hunk_confirm_done(
        self,
        confirmed: bool | None,
        diff_snapshot: FileDiffResult,
        hunk_id: int,
        direction: str,
    ) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if not confirmed:
            self._set_notice("Hunk copy cancelled — no files modified.")
            return
        self._hunk_busy = True
        app_ref = self.app

        def _worker() -> None:
            res = apply_hunk_copy(diff_snapshot, hunk_id, direction)
            try:
                app_ref.call_from_thread(self._finish_hunk_copy, res)
            except RuntimeError:
                pass

        threading.Thread(target=_worker, name="folio-cmp-hunk", daemon=True).start()

    def action_copy_side(self, direction: str = "left_to_right") -> None:
        """Open reviewed CompareSyncModal (folder) or HunkCopyConfirmModal (split/unified text diff)."""
        if isinstance(self.focused, Input):
            return
        if direction not in {"left_to_right", "right_to_left"}:
            return

        if self.active_view == "folder":
            if self._folder_busy:
                self._set_notice("Wait for folder scan to complete before copying.")
                return
            row = self.query_one("#cmp-folder-table", CompareFolderTable).selected_row()
            if row is None:
                self._set_notice("No row selected to copy.")
                return
            src_path, dest_parent, needs_mkdir, err = plan_compare_row_copy(
                row,
                direction,
                self.left_root,
                self.right_root,
            )
            if err is not None or src_path is None or dest_parent is None:
                self._set_notice(_sanitize_error_text(err or "Row cannot be copied."))
                return
            modal = CompareSyncModal(
                row=row,
                direction=direction,
                left_root=self.left_root,
                right_root=self.right_root,
                src_path=src_path,
                dest_parent=dest_parent,
                needs_mkdir=needs_mkdir,
            )
            self.app.push_screen(modal, self._on_sync_modal_done)
            return

        if self._file_busy or self._hunk_busy:
            self._set_notice("Wait for active diff operation to finish.")
            return
        file_view = self.query_one("#cmp-file-view", CompareFileDiffView)
        if file_view.view_mode == "hex":
            self._set_notice("Single-hunk copy is only available in text diff mode.")
            return
        if (
            self._file_result is None
            or self._file_result.status != "ok"
            or not self._file_result.hunks
        ):
            self._set_notice("No text hunk available to copy.")
            return
        hunk_id = file_view.current_hunk_id()
        if hunk_id is None:
            self._set_notice("No text hunk available to copy.")
            return
        target_hunk = next((h for h in self._file_result.hunks if h.hunk_id == hunk_id), None)
        if target_hunk is None:
            self._set_notice("Selected hunk is no longer available.")
            return

        diff_snapshot = self._file_result
        hunk_modal = HunkCopyConfirmModal(
            hunk=target_hunk,
            direction=direction,
            left_path=diff_snapshot.left_path,
            right_path=diff_snapshot.right_path,
        )
        self.app.push_screen(
            hunk_modal,
            lambda confirmed: self._on_hunk_confirm_done(confirmed, diff_snapshot, hunk_id, direction),
        )

    # --- Export Report Entrypoint (R-CMPU-011, F-5) ---

    def _on_export_modal_done(self, modal: CompareExportModal, result: ExportResult | None) -> None:
        if self._screen_closed or self._closed or not self.is_attached:
            return
        if result is None or not result.ok:
            return
        msg = (
            f"Exported {result.fmt.upper()} ({result.bytes_written:,} B) → "
            f"{_sanitize_error_text(os.path.basename(result.output_path))}"
        )
        if modal.clipboard_warning:
            msg += f" (clipboard: {modal.clipboard_warning})"
        self._set_notice(msg)
        _log_app_event(self.app, msg, "information")

    def action_open_export(self) -> None:
        """Open centered CompareExportModal with strictly one bound source (folder XOR file, F-5)."""
        if isinstance(self.focused, Input):
            return

        folder_src: FolderCompareResult | None = None
        file_src: FileDiffResult | None = None

        if self.active_view == "folder":
            if self._folder_busy:
                self._set_notice("Export unavailable while folder scan is running.")
                return
            if self._folder_result is None:
                self._set_notice("No folder comparison result to export.")
                return
            if self._folder_result.cancelled:
                self._set_notice("Cannot export a cancelled folder scan. Press r to re-run.")
                return
            if self._folder_result.error is not None:
                self._set_notice(
                    f"Cannot export failed folder scan: {_sanitize_error_text(self._folder_result.error)}"
                )
                return
            folder_src = self._folder_result
        else:
            if self._file_busy or self._hex_busy or self._hunk_busy:
                self._set_notice("Export unavailable while file diff is loading.")
                return
            if self._file_result is None:
                self._set_notice("No file diff result to export.")
                return
            file_src = self._file_result

        default_dir = self._default_export_dir
        if not default_dir:
            try:
                default_dir = os.path.dirname(os.path.abspath(self.left_root))
            except (OSError, ValueError):
                default_dir = ""

        diff_opts = replace(
            self._base_file_options,
            ignore_whitespace=self._ignore_whitespace,
            ignore_case=self._ignore_case,
            ignore_eol=self._ignore_eol,
        )
        export_modal = CompareExportModal(
            folder_result=folder_src,
            file_result=file_src,
            default_dir=default_dir,
            diff_options=diff_opts,
        )
        self.app.push_screen(
            export_modal,
            lambda res: self._on_export_modal_done(export_modal, res),
        )

    # --- Esc Precedence (F-7) ---

    def action_escape_back(self) -> None:
        """Four-stage Esc precedence: blur filter -> cancel worker -> drill back -> dismiss(modified)."""
        # 1. Blur/close filter input back to folder table
        if isinstance(self.focused, Input) and self.focused.id == "cmp-filter-input":
            self.query_one("#cmp-filter-row", Horizontal).add_class("hidden")
            self.query_one("#cmp-folder-table", CompareFolderTable).focus()
            self._refresh_header()
            self._refresh_footer()
            return

        # 1b. Restore full-canvas Compare zoom without cancelling or dismissing
        if self.diff_zoomed:
            self._set_diff_zoom(False)
            return

        # 2. Cooperatively cancel any active background worker without closing screen
        if self._hunk_busy:
            self._set_notice("Finishing hunk write…")
            return
        if self._folder_busy or self._file_busy or self._hex_busy:
            if self._folder_busy and self._folder_cancel is not None:
                self._folder_cancel.set()
            if self._file_busy:
                if self._file_cancel is not None:
                    self._file_cancel.set()
                self._file_cancel = None
                self._file_busy = False
                self._file_gen += 1
            if self._hex_busy:
                if self._hex_cancel is not None:
                    self._hex_cancel.set()
                self._hex_cancel = None
                self._hex_busy = False
                self._hex_gen += 1
            self._set_notice("Cancelling active compare operation…")
            return

        # 3. Return from file/hex view to folder table when opened from folder compare
        if self.active_view == "file" and self.initial_kind == "folder":
            self._return_to_folder_view()
            return

        # 4. Dismiss returning whether any files were modified
        if not self._screen_closed and not self._closed and self.is_current:
            self.dismiss(self.modified)
