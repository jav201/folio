"""Windows-safe and network-safe filesystem primitives with bounded health caching."""
from __future__ import annotations

import ctypes
import errno
import ntpath
import os
import threading
import time
from pathlib import Path
from typing import Callable, Literal

from folio.models import norm_key

AccessState = Literal["ok", "denied", "offline"]

DRIVE_REMOTE = 4

_DENIED_WINERRORS: frozenset[int] = frozenset({5, 65, 1314, 1326})
_DENIED_ERRNOS: frozenset[int] = frozenset({errno.EACCES, errno.EPERM})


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
        if not native:
            return False
        return Path(native).is_dir()
    except (PermissionError, OSError, RuntimeError, ValueError):
        return False


def safe_exists(path: str | Path) -> bool:
    """Return True if path exists, False on invalid paths or OS errors."""
    if not is_valid_path_input(path):
        return False
    try:
        expanded = Path(str(path)).expanduser()
        native = to_native_path(expanded)
        if not native:
            return False
        return Path(native).exists()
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
        if not native:
            return None
        return os.stat(native) if follow_symlinks else os.lstat(native)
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


def probe_dir_access(
    path: str | Path,
    *,
    scandir_fn: Callable[[str], object] | None = None,
) -> AccessState:
    """Probe directory readability via ``to_native_path`` and close the handle promptly."""
    if not is_valid_path_input(path):
        return "offline"
    native = to_native_path(path)
    if not native:
        return "offline"

    scanner = scandir_fn if scandir_fn is not None else os.scandir
    it: object | None = None
    used_cm = False
    try:
        it = scanner(native)
        enter_fn = getattr(it, "__enter__", None)
        exit_fn = getattr(it, "__exit__", None)
        if callable(enter_fn) and callable(exit_fn):
            with it:  # type: ignore[union-attr]
                used_cm = True
        return "ok"
    except (PermissionError, OSError, RuntimeError, ValueError) as exc:
        return _classify_access_error(exc)
    finally:
        if it is not None and not used_cm:
            close_fn = getattr(it, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass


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
