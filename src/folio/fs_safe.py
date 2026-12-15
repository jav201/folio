"""Windows-safe and network-safe filesystem primitives with bounded health caching."""
from __future__ import annotations

import ctypes
import errno
import ntpath
import os
import stat
import threading
import time
from pathlib import Path
from typing import Callable, Literal

from folio.models import norm_key

AccessState = Literal["ok", "denied", "offline"]

DRIVE_REMOTE = 4

FILE_ATTRIBUTE_DIRECTORY: int = 0x00000010
FILE_ATTRIBUTE_REPARSE_POINT: int = 0x00000400
FILE_ATTRIBUTE_OFFLINE: int = 0x00001000
FILE_ATTRIBUTE_RECALL_ON_OPEN: int = 0x00040000
FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS: int = 0x00400000

IO_REPARSE_TAG_MOUNT_POINT: int = 0xA0000003
IO_REPARSE_TAG_SYMLINK: int = 0xA000000C
IO_REPARSE_TAG_ONEDRIVE: int = 0x80000021
IO_REPARSE_TAG_CLOUD_BASE: int = 0x9000001A
IO_REPARSE_TAG_CLOUD_MASK: int = 0x0000F000

_MAX_UINT32: int = 0xFFFFFFFF
_UNHYDRATED_CLOUD_ATTR_MASK: int = (
    FILE_ATTRIBUTE_OFFLINE
    | FILE_ATTRIBUTE_RECALL_ON_OPEN
    | FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS
)
_WINDOWS_RESERVED_DEVICE_NAMES: frozenset[str] = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)

_DENIED_WINERRORS: frozenset[int] = frozenset({5, 65, 1314, 1326})
_DENIED_ERRNOS: frozenset[int] = frozenset({errno.EACCES, errno.EPERM})


def _is_uint32(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAX_UINT32


def is_cloud_reparse_tag(tag: object) -> bool:
    """Return True only for Microsoft Cloud Files (0x9000001A..0x9000F01A) or legacy OneDrive (0x80000021) tags."""
    if not _is_uint32(tag) or tag == 0:
        return False
    return (
        tag == IO_REPARSE_TAG_ONEDRIVE
        or (tag & ~IO_REPARSE_TAG_CLOUD_MASK) == IO_REPARSE_TAG_CLOUD_BASE
    )


def is_link_reparse_stat(st: object) -> bool:
    """Fail-closed link/reparse classifier allowing valid Microsoft cloud reparse entries."""
    if st is None:
        return False

    mode = getattr(st, "st_mode", None)
    if mode is not None:
        if not _is_uint32(mode):
            return True
        if stat.S_ISLNK(mode):
            return True

    raw_tag = getattr(st, "st_reparse_tag", None)
    if raw_tag is None:
        tag = 0
    else:
        if not _is_uint32(raw_tag):
            return True
        tag = raw_tag

    raw_attrs = getattr(st, "st_file_attributes", None)
    if raw_attrs is None:
        attrs = 0
    else:
        if not _is_uint32(raw_attrs):
            return True
        attrs = raw_attrs

    if tag != 0:
        return not is_cloud_reparse_tag(tag)
    return bool(attrs & FILE_ATTRIBUTE_REPARSE_POINT)


def is_unhydrated_cloud_stat(st: object) -> bool:
    """Return True only for non-directory, non-link unhydrated cloud placeholder file stats."""
    if st is None or is_link_reparse_stat(st):
        return False

    mode = getattr(st, "st_mode", None)
    if mode is not None:
        if not _is_uint32(mode):
            return False
        if stat.S_ISDIR(mode):
            return False

    attrs = getattr(st, "st_file_attributes", None)
    if not _is_uint32(attrs):
        return False
    if attrs & FILE_ATTRIBUTE_DIRECTORY:
        return False
    return bool(attrs & _UNHYDRATED_CLOUD_ATTR_MASK)


def is_safe_traversable_dir_stat(st: object) -> bool:
    """Return True when st is a valid non-link directory stat (allowing Microsoft cloud reparse dirs)."""
    if st is None:
        return False
    mode = getattr(st, "st_mode", None)
    if not _is_uint32(mode):
        return False
    return stat.S_ISDIR(mode) and not is_link_reparse_stat(st)


def strip_local_extended_prefix(native: str) -> str | None:
    """Strip Windows ``\\\\?\\`` prefix only for strictly normalized rooted local drive paths."""
    if not isinstance(native, str):
        return None
    if not native.startswith("\\\\?\\") or native.lower().startswith("\\\\?\\unc\\"):
        return None
    plain = native[4:]
    if (
        len(plain) < 3
        or not (plain[0].isascii() and plain[0].isalpha())
        or plain[1] != ":"
        or plain[2] != "\\"
    ):
        return None
    if "/" in plain or "\x00" in plain:
        return None
    rest = plain[3:]
    if not rest:
        return plain
    if "\\\\" in rest:
        return None
    for seg in rest.rstrip("\\").split("\\"):
        if not seg or seg in {".", ".."}:
            return None
        if seg.endswith((" ", ".")):
            return None
        base_stem = seg.split(":", 1)[0].split(".", 1)[0].rstrip(" ").upper()
        if base_stem in _WINDOWS_RESERVED_DEVICE_NAMES:
            return None
    return plain


def is_valid_path_input(path: str | Path) -> bool:
    """Return False when path is empty, whitespace-only, or contains NUL.

    Does not strip valid non-whitespace paths, preserving legitimate leading or
    trailing spaces on POSIX filesystems.
    """
    if path is None:
        return False
    raw = str(path)
    if not raw or not raw.strip() or "\x00" in raw:
        return False
    return True


def to_native_path(path: str | Path, *, is_windows: bool | None = None) -> str:
    """Normalize a path and add Windows extended-length or UNC prefixes when on Windows.

    Returns an empty string for empty, whitespace-only, or NUL-containing input.
    On non-Windows platforms, returns ``str(path)`` unchanged for valid inputs.
    """
    if not is_valid_path_input(path):
        return ""
    raw = str(path)
    win = (os.name == "nt") if is_windows is None else bool(is_windows)
    if not win:
        return raw

    win_raw = raw.replace("/", "\\")

    if win_raw.lower().startswith("\\\\?\\unc\\"):
        rest = win_raw[8:]
        normed = ntpath.normpath("\\\\" + rest)
        return "\\\\?\\UNC\\" + normed.lstrip("\\")

    if win_raw.startswith(("\\\\?\\", "\\\\.\\")):
        return ntpath.normpath(win_raw)

    if win_raw.startswith("\\\\") and len(win_raw) > 2 and win_raw[2] != "\\":
        normed = ntpath.normpath(win_raw)
        return "\\\\?\\UNC\\" + normed.lstrip("\\")

    try:
        resolved = ntpath.abspath(win_raw)
    except (OSError, ValueError):
        resolved = ntpath.normpath(win_raw)

    if resolved.lower().startswith("\\\\?\\unc\\"):
        return "\\\\?\\UNC\\" + resolved[8:].lstrip("\\")
    if resolved.startswith(("\\\\?\\", "\\\\.\\")):
        return resolved
    if resolved.startswith("\\\\") and len(resolved) > 2 and resolved[2] != "\\":
        return "\\\\?\\UNC\\" + resolved.lstrip("\\")
    return "\\\\?\\" + resolved


def safe_is_dir(path: str | Path) -> bool:
    """Return True if path is an existing directory, False on invalid paths or OS errors."""
    if not is_valid_path_input(path):
        return False
    try:
        expanded = Path(str(path)).expanduser()
        native = to_native_path(expanded)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return False
    if not native:
        return False
    try:
        if Path(native).is_dir():
            return True
    except (RuntimeError, ValueError):
        return False
    except OSError as exc:
        if is_denied_error(exc):
            return False
    plain = strip_local_extended_prefix(native)
    if not plain:
        return False
    try:
        return Path(plain).is_dir()
    except (PermissionError, OSError, RuntimeError, ValueError):
        return False


def safe_exists(path: str | Path) -> bool:
    """Return True if path exists, False on invalid paths or OS errors."""
    if not is_valid_path_input(path):
        return False
    try:
        expanded = Path(str(path)).expanduser()
        native = to_native_path(expanded)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return False
    if not native:
        return False
    try:
        if Path(native).exists():
            return True
    except (RuntimeError, ValueError):
        return False
    except OSError as exc:
        if is_denied_error(exc):
            return False
    plain = strip_local_extended_prefix(native)
    if not plain:
        return False
    try:
        return Path(plain).exists()
    except (PermissionError, OSError, RuntimeError, ValueError):
        return False


def safe_resolve(path: str | Path) -> str:
    """Resolve path safely without raising.

    Returns an empty string on empty, whitespace-only, or NUL input. On
    resolution errors, falls back to ``os.path.abspath`` (or the expanded input
    string if ``abspath`` itself fails).
    """
    if not is_valid_path_input(path):
        return ""
    raw = str(path)
    try:
        expanded = str(Path(raw).expanduser())
    except (PermissionError, OSError, RuntimeError, ValueError):
        try:
            expanded = os.path.expanduser(raw)
        except (OSError, RuntimeError, ValueError):
            expanded = raw

    try:
        return str(Path(expanded).resolve())
    except (PermissionError, OSError, RuntimeError, ValueError):
        try:
            return os.path.abspath(expanded)
        except (OSError, ValueError):
            return expanded if is_valid_path_input(expanded) else ""


def safe_stat(path: str | Path, *, follow_symlinks: bool = False) -> os.stat_result | None:
    """Query ``os.lstat`` or ``os.stat`` via ``to_native_path``; returns None on error."""
    if not is_valid_path_input(path):
        return None
    try:
        native = to_native_path(path)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return None
    if not native:
        return None
    stat_fn = os.stat if follow_symlinks else os.lstat
    try:
        return stat_fn(native)
    except (RuntimeError, ValueError):
        return None
    except OSError as exc:
        if is_denied_error(exc):
            return None
    plain = strip_local_extended_prefix(native)
    if not plain:
        return None
    try:
        return stat_fn(plain)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return None


def _windows_drive_type(drive_root: str) -> int:
    """Query Win32 GetDriveTypeW safely; returns 0 outside Windows or on failure."""
    try:
        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return 0
        fn = windll.kernel32.GetDriveTypeW
        fn.argtypes = [ctypes.c_wchar_p]
        fn.restype = ctypes.c_uint
        return int(fn(drive_root))
    except Exception:
        return 0


def is_network_path(
    path: str | Path,
    *,
    platform_name: str | None = None,
    drive_type_fn: Callable[[str], int] | None = None,
) -> bool:
    """Classify UNC network paths and Windows DRIVE_REMOTE drives as remote."""
    if not is_valid_path_input(path):
        return False
    raw = str(path)

    norm_slash = raw.replace("/", "\\")

    if norm_slash.lower().startswith("\\\\?\\unc\\"):
        rest = norm_slash[8:].lstrip("\\")
        return bool(rest)

    stripped = norm_slash
    had_device_prefix = False
    if stripped.startswith(("\\\\?\\", "\\\\.\\")):
        stripped = stripped[4:]
        had_device_prefix = True

    if not had_device_prefix and stripped.startswith("\\\\"):
        if len(stripped) > 2 and stripped[2] != "\\":
            return True

    plat = platform_name if platform_name is not None else os.name
    if (
        plat == "nt"
        and len(stripped) >= 2
        and stripped[1] == ":"
        and stripped[0].isascii()
        and stripped[0].isalpha()
    ):
        drive_root = f"{stripped[0].upper()}:\\"
        fn = drive_type_fn if drive_type_fn is not None else _windows_drive_type
        try:
            return int(fn(drive_root)) == DRIVE_REMOTE
        except Exception:
            return False

    return False


def _classify_access_error(exc: BaseException) -> AccessState:
    """Classify a directory-probe exception as 'denied' or 'offline'."""
    if isinstance(exc, PermissionError):
        return "denied"
    if getattr(exc, "errno", None) in _DENIED_ERRNOS:
        return "denied"
    if getattr(exc, "winerror", None) in _DENIED_WINERRORS:
        return "denied"
    return "offline"


def is_denied_error(exc: BaseException) -> bool:
    """Return True iff exc represents a permission or Windows access-denied error."""
    return _classify_access_error(exc) == "denied"


def probe_dir_access(
    path: str | Path,
    *,
    scandir_fn: Callable[[str], object] | None = None,
) -> AccessState:
    """Probe directory readability via ``to_native_path`` and close the handle promptly."""
    if not is_valid_path_input(path):
        return "offline"
    try:
        native = to_native_path(path)
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return _classify_access_error(exc)
    if not native:
        return "offline"

    scanner = scandir_fn if scandir_fn is not None else os.scandir

    def _probe_once(target: str) -> None:
        it: object | None = None
        used_cm = False
        try:
            it = scanner(target)
            enter_fn = getattr(it, "__enter__", None)
            exit_fn = getattr(it, "__exit__", None)
            if callable(enter_fn) and callable(exit_fn):
                with it:  # type: ignore[union-attr]
                    used_cm = True
        finally:
            if it is not None and not used_cm:
                close_fn = getattr(it, "close", None)
                if callable(close_fn):
                    try:
                        close_fn()
                    except Exception:
                        pass

    try:
        _probe_once(native)
        return "ok"
    except (RuntimeError, ValueError) as exc:
        return _classify_access_error(exc)
    except OSError as exc:
        if is_denied_error(exc):
            return "denied"
        plain = strip_local_extended_prefix(native)
        if not plain:
            return _classify_access_error(exc)
        try:
            _probe_once(plain)
            return "ok"
        except (PermissionError, OSError, RuntimeError, ValueError) as retry_exc:
            return _classify_access_error(retry_exc)


class PathHealthCache:
    """Thread-safe bounded TTL cache for directory accessibility probes.

    Invariant: ``_lock`` guards dictionary access only and is never held across
    ``probe_fn`` I/O.
    """

    def __init__(
        self,
        ttl_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 2048,
    ) -> None:
        self.ttl_seconds = max(0.0, float(ttl_seconds))
        self._clock = clock
        self.max_entries = max(0, int(max_entries))
        self._lock = threading.Lock()
        self._entries: dict[str, tuple[AccessState, float]] = {}

    def get(self, path: str | Path) -> AccessState | None:
        """Return cached access state if present and within TTL, else None."""
        if not is_valid_path_input(path):
            return None
        try:
            key = norm_key(str(path))
        except (OSError, ValueError):
            return None
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return None
            state, ts = entry
            if (self._clock() - ts) >= self.ttl_seconds:
                self._entries.pop(key, None)
                return None
            return state

    def set(self, path: str | Path, state: AccessState) -> AccessState:
        """Store access state for path, evicting expired then oldest entries if full."""
        if not is_valid_path_input(path):
            return "offline"
        try:
            key = norm_key(str(path))
        except (OSError, ValueError):
            return "offline"
        now = self._clock()
        with self._lock:
            if self.max_entries <= 0:
                return state
            if key not in self._entries and len(self._entries) >= self.max_entries:
                expired = [
                    k
                    for k, (_, ts) in self._entries.items()
                    if (now - ts) >= self.ttl_seconds
                ]
                for k in expired:
                    del self._entries[k]
                if len(self._entries) >= self.max_entries:
                    overflow = len(self._entries) - self.max_entries + 1
                    if overflow == 1:
                        oldest = min(self._entries, key=lambda k: self._entries[k][1])
                        del self._entries[oldest]
                    else:
                        by_age = sorted(self._entries.items(), key=lambda item: item[1][1])
                        for k, _ in by_age[:overflow]:
                            del self._entries[k]
            self._entries[key] = (state, now)
        return state

    def get_or_probe(
        self,
        path: str | Path,
        probe_fn: Callable[[str], AccessState] | None = None,
    ) -> AccessState:
        """Return cached access state or probe without holding ``_lock`` during I/O."""
        if not is_valid_path_input(path):
            return "offline"
        cached = self.get(path)
        if cached is not None:
            return cached
        raw = str(path)
        fn = probe_fn if probe_fn is not None else probe_dir_access
        try:
            state = fn(raw)
        except (PermissionError, OSError, RuntimeError, ValueError) as exc:
            state = _classify_access_error(exc)
        return self.set(raw, state)

    def invalidate(self, path: str | Path | None = None) -> None:
        """Invalidate one cached path (no-op for invalid input) or clear all on None."""
        if path is None:
            with self._lock:
                self._entries.clear()
            return
        if not is_valid_path_input(path):
            return
        try:
            key = norm_key(str(path))
        except (OSError, ValueError):
            return
        with self._lock:
            self._entries.pop(key, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
