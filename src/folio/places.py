"""Automatic Smart Places discovery, clipboard path detection, and Tab prefix completion.

Pure standard-library implementation plus folio.fs_safe and folio.models.norm_key.
Zero imports from UI modules (widgets, explorer_widgets, op_modals, app).
"""
from __future__ import annotations

import collections
import ctypes
import json
import ntpath
import os
import re
import shutil
import sqlite3
import stat
import struct
import subprocess
import sys
import threading
import time
import urllib.parse
from collections.abc import Callable, Mapping, Sequence, Set as AbstractSet
from dataclasses import dataclass
from pathlib import Path

from folio.fs_safe import (
    AccessState,
    PathHealthCache,
    is_network_path,
    is_valid_path_input,
    probe_dir_access,
    safe_is_dir,
    safe_resolve,
    safe_stat,
    to_native_path,
)
from folio.models import norm_key

# --- Constants ---

_LNK_HEADER_SIZE = 0x4C
_LNK_CLSID = b"\x01\x14\x02\x00\x00\x00\x00\x00\xc0\x00\x00\x00\x00\x00\x00\x46"
_LNK_FLAG_HAS_IDLIST = 0x00000001
_LNK_FLAG_HAS_LINKINFO = 0x00000002
_LNK_FLAG_FORCE_NO_LINKINFO = 0x00000100
_FILE_ATTRIBUTE_DIRECTORY = 0x00000010

_MAX_LNK_BYTES = 256 * 1024
_MAX_GTK_BYTES = 256 * 1024
_MAX_VSCODE_JSON_BYTES = 2 * 1024 * 1024
_MAX_HISTORY_BYTES = 512 * 1024
_MAX_CLIPBOARD_PATH_LEN = 512

_ACCESS_STATES: frozenset[str] = frozenset({"ok", "denied", "offline"})

_DEV_ROOTS: tuple[str, ...] = (
    "Github",
    "Projects",
    "source/repos",
    "dev",
    "work",
    "code",
)

_SKIP_REPO_DIRS: frozenset[str] = frozenset({
    "node_modules",
    ".venv",
    "__pycache__",
    ".git",
    ".tox",
    ".mypy_cache",
    "target",
    "dist",
    "build",
})

_CLOUD_HOME_DIRS: tuple[str, ...] = ("OneDrive", "Google Drive", "Dropbox")
_OS_HOME_DIRS: tuple[str, ...] = ("Desktop", "Downloads", "Documents")

_SHELL_CD_COMMANDS: frozenset[str] = frozenset({"cd", "set-location", "sl", "pushd", "z"})
_SHELL_CD_FLAGS: frozenset[str] = frozenset({"-p", "-l", "-path", "-literalpath"})
_SHELL_FORBIDDEN_CHARS: frozenset[str] = frozenset({"`", "$", "%", ";", "|", "&", "<", ">", "\x00"})

_ANSI_OSC_RE = re.compile(r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)")
_ANSI_CSI_RE = re.compile(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LINE_BREAK_RE = re.compile(r"[\r\n\x0b\x0c\x85\u2028\u2029]+")
_CTRL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_ZSH_HISTORY_PREFIX_RE = re.compile(r"^:\s*\d+:\d+;")


# --- Data Records ---


@dataclass(frozen=True, slots=True)
class SmartPlace:
    """Discovered folder suggestion surfaced in Smart Places and Path Jump."""

    label: str
    path: str
    source: str  # "known" | "quick_access" | "vscode" | "shell_history" | "repo"
    badge: str   # "[1D]" | "[OS]" | "[QA]" | "[VS]" | "[CD]" | "[GIT]"
    score: float
    is_remote: bool = False


@dataclass(frozen=True, slots=True)
class ClipboardPath:
    """Validated path parsed from the operator's clipboard."""

    path: str
    target_dir: str
    is_file: bool
    is_remote: bool = False


# --- Local Helpers (Zero Circular Imports) ---


def _clean_label(text: str) -> str:
    """Strip ANSI/OSC/CSI escapes, C0/C1 controls, and line breaks from display labels."""
    if not text:
        return ""
    cleaned = _ANSI_OSC_RE.sub("", text)
    cleaned = _ANSI_CSI_RE.sub("", cleaned)
    cleaned = _ANSI_ESC_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CTRL_CHARS_RE.sub("", cleaned)
    return cleaned.strip()


def _fs_platform(platform_name: str | None) -> str | None:
    """Map sys.platform names to os.name strings expected by fs_safe.is_network_path."""
    if platform_name is None:
        return None
    low = platform_name.strip().lower()
    if low in {"win32", "nt", "windows"}:
        return "nt"
    if low in {"linux", "darwin", "posix"} or low.startswith(
        ("linux", "darwin", "freebsd", "openbsd", "netbsd")
    ):
        return "posix"
    return low


def _is_remote_path(path: str | Path, *, platform_name: str | None = None) -> bool:
    """Check whether path is a UNC or remote network path with mapped platform_name."""
    return is_network_path(path, platform_name=_fs_platform(platform_name))


def _normalize_unc(raw: str) -> str | None:
    """If raw is a UNC path, return its canonical casefolded key with trailing slashes stripped."""
    norm_slash = raw.replace("/", "\\")
    if norm_slash.lower().startswith("\\\\?\\unc\\"):
        rest = norm_slash[8:].lstrip("\\")
        if not rest:
            return None
        normed = ntpath.normpath("\\\\" + rest).rstrip("\\")
        return normed.casefold() if normed and normed != "\\\\" else None
    if (
        norm_slash.startswith("\\\\")
        and not norm_slash.startswith(("\\\\?\\", "\\\\.\\"))
        and len(norm_slash) > 2
        and norm_slash[2] != "\\"
    ):
        normed = ntpath.normpath(norm_slash).rstrip("\\")
        return normed.casefold() if normed and normed != "\\\\" else None
    return None


def _is_win_drive_abs(raw: str) -> bool:
    """Return True for absolute Windows drive paths such as C:\\Work or C:/Work."""
    return (
        len(raw) >= 3
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
        and raw[2] in ("\\", "/")
    )


def _place_norm_key(path: str, *, platform_name: str | None = None) -> str:
    """Normalize a place path consistently across Linux and Windows, including UNC slashes."""
    if not is_valid_path_input(path):
        return ""
    raw = str(path)
    unc_key = _normalize_unc(raw)
    if unc_key is not None:
        return unc_key
    if _is_win_drive_abs(raw):
        normed = ntpath.normpath(raw.replace("/", "\\"))
        if len(normed) > 3:
            normed = normed.rstrip("\\")
        return normed.casefold()
    if (
        _fs_platform(platform_name) == "nt"
        and len(raw) == 2
        and raw[0].isascii()
        and raw[0].isalpha()
        and raw[1] == ":"
    ):
        return (raw + "\\").casefold()
    try:
        return norm_key(raw)
    except (OSError, RuntimeError, ValueError):
        return ""


def _lookup_health(
    health_cache: PathHealthCache | Mapping[str, AccessState] | None,
    path: str,
    *,
    platform_name: str | None = None,
) -> AccessState | None:
    """Read cached AccessState from a PathHealthCache or an immutable Mapping snapshot."""
    if health_cache is None or not is_valid_path_input(path):
        return None
    if isinstance(health_cache, PathHealthCache):
        state = health_cache.get(path)
        if state is not None:
            return state
        if _is_remote_path(path, platform_name=platform_name):
            trimmed = path.rstrip("\\/")
            if trimmed and trimmed != path:
                state = health_cache.get(trimmed)
                if state is not None:
                    return state
        return None
    if isinstance(health_cache, Mapping):
        direct = health_cache.get(path)
        if direct in _ACCESS_STATES:
            return direct
        try:
            nk = norm_key(path)
        except (OSError, RuntimeError, ValueError):
            nk = ""
        if nk:
            by_nk = health_cache.get(nk)
            if by_nk in _ACCESS_STATES:
                return by_nk
        pk = _place_norm_key(path, platform_name=platform_name)
        if pk:
            by_pk = health_cache.get(pk)
            if by_pk in _ACCESS_STATES:
                return by_pk
            for key, val in health_cache.items():
                if val not in _ACCESS_STATES or not isinstance(key, str):
                    continue
                if _place_norm_key(key, platform_name=platform_name) == pk:
                    return val
                if nk:
                    try:
                        if norm_key(key) == nk:
                            return val
                    except (OSError, RuntimeError, ValueError):
                        pass
        return None
    getter = getattr(health_cache, "get", None)
    if callable(getter):
        val = getter(path)
        if val in _ACCESS_STATES:
            return val
    return None


def _display_label(path: str) -> str:
    """Derive a clean single-line folder label from a local or UNC path."""
    raw = str(path)
    if _normalize_unc(raw) is not None or _is_win_drive_abs(raw):
        trimmed = raw.replace("/", "\\").rstrip("\\")
        name = ntpath.basename(trimmed) or trimmed
        return _clean_label(name) or _clean_label(raw)
    name = Path(raw).name or raw
    return _clean_label(name) or _clean_label(raw)


def _is_cancelled(cancel_event: threading.Event | None) -> bool:
    return cancel_event is not None and cancel_event.is_set()


def _safe_home(home: Path | None) -> Path | None:
    if home is not None:
        return Path(home)
    try:
        return Path.home()
    except (RuntimeError, OSError):
        return None


def _env_get_ci(env_map: Mapping[str, str], target_key: str) -> str:
    """Case-insensitive environment lookup."""
    want = target_key.casefold()
    for key, val in env_map.items():
        if isinstance(key, str) and key.casefold() == want and isinstance(val, str):
            return val
    return ""


# --- R-PL-001: Known OS, Cloud, and Active Git Repository Discovery ---


def discover_known_and_repo_places(
    *,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
    platform_name: str | None = None,
    max_depth: int = 2,
    max_dirs: int = 200,
    max_seconds: float = 1.5,
    clock: Callable[[], float] = time.monotonic,
    cancel_event: threading.Event | None = None,
) -> list[SmartPlace]:
    """Discover accessible Known OS, cloud-sync, and depth-bounded active Git repos."""
    start = clock()
    if _is_cancelled(cancel_event) or max_seconds <= 0.0:
        return []

    home_dir = _safe_home(home)
    env_map = os.environ if env is None else env
    plat = platform_name if platform_name is not None else sys.platform

    results: list[SmartPlace] = []
    seen_keys: set[str] = set()

    def _add_known(cand_path: str, badge: str, score: float, label_override: str = "") -> None:
        if not is_valid_path_input(cand_path):
            return
        key = _place_norm_key(cand_path, platform_name=plat)
        if not key or key in seen_keys:
            return
        if _is_remote_path(cand_path, platform_name=plat):
            seen_keys.add(key)
            label = _clean_label(label_override) or _display_label(cand_path)
            results.append(
                SmartPlace(
                    label=label,
                    path=cand_path,
                    source="known",
                    badge=badge,
                    score=score,
                    is_remote=True,
                )
            )
            return
        if not safe_is_dir(cand_path) or probe_dir_access(cand_path) != "ok":
            return
        seen_keys.add(key)
        label = _clean_label(label_override) or _display_label(cand_path)
        results.append(
            SmartPlace(
                label=label,
                path=cand_path,
                source="known",
                badge=badge,
                score=score,
                is_remote=False,
            )
        )

    # 1. Case-insensitive OneDrive* environment variables
    onedrive_env_items: list[tuple[int, str, str]] = []
    for key, val in env_map.items():
        if not isinstance(key, str) or not isinstance(val, str):
            continue
        low = key.casefold()
        if low.startswith("onedrive") and is_valid_path_input(val):
            prio = 0 if low == "onedrivecommercial" else (1 if low == "onedriveconsumer" else (2 if low == "onedrive" else 3))
            onedrive_env_items.append((prio, key, val.strip()))
    onedrive_env_items.sort(key=lambda item: (item[0], item[1].casefold()))
    for _, _, val in onedrive_env_items:
        if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds:
            return results
        _add_known(val, "[1D]", 35.0)

    # 2. Cloud and OS standard folders under home
    if home_dir is not None:
        for name in _CLOUD_HOME_DIRS:
            if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds:
                return results
            _add_known(str(home_dir / name), "[1D]", 35.0)
        for name in _OS_HOME_DIRS:
            if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds:
                return results
            _add_known(str(home_dir / name), "[OS]", 30.0)

    # 3. Shallow BFS over common development roots (depth 0 = each dev root)
    if home_dir is None or max_depth <= 0 or max_dirs <= 0:
        return results

    queue: collections.deque[tuple[str, int]] = collections.deque()
    for rel_root in _DEV_ROOTS:
        if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds:
            break
        root_path = str(home_dir / rel_root)
        if _is_remote_path(root_path, platform_name=plat):
            continue
        st = safe_stat(root_path, follow_symlinks=False)
        if st is None or not stat.S_ISDIR(st.st_mode):
            continue
        queue.append((root_path, 0))

    visited = 0
    repos: list[tuple[float, str]] = []

    while queue:
        if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds or visited >= max_dirs:
            break
        cur_dir, depth = queue.popleft()
        visited += 1

        if depth > 0:
            git_marker = os.path.join(cur_dir, ".git")
            git_st = safe_stat(git_marker, follow_symlinks=False)
            if git_st is not None:
                if probe_dir_access(cur_dir) == "ok":
                    dir_st = safe_stat(cur_dir, follow_symlinks=False)
                    mtime = max(
                        float(getattr(git_st, "st_mtime", 0.0)),
                        float(getattr(dir_st, "st_mtime", 0.0)) if dir_st is not None else 0.0,
                    )
                    repos.append((mtime, cur_dir))
                continue  # Prune recursion on active Git repo

        if depth >= max_depth:
            continue

        native_dir = to_native_path(cur_dir)
        if not native_dir:
            continue
        try:
            with os.scandir(native_dir) as it:
                children: list[str] = []
                for entry in it:
                    if _is_cancelled(cancel_event) or (clock() - start) >= max_seconds:
                        break
                    name = entry.name
                    if not name or name.startswith(".") or name.casefold() in _SKIP_REPO_DIRS:
                        continue
                    try:
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                    except (PermissionError, OSError, RuntimeError, ValueError):
                        continue
                    child_path = os.path.join(cur_dir, name)
                    if _is_remote_path(child_path, platform_name=plat):
                        continue
                    children.append(child_path)
        except (PermissionError, OSError, RuntimeError, ValueError):
            continue

        children.sort(key=lambda p: p.casefold())
        for child_path in children:
            queue.append((child_path, depth + 1))

    repos.sort(key=lambda item: (-item[0], item[1].casefold()))
    total_repos = len(repos)
    for idx, (_, repo_path) in enumerate(repos):
        key = _place_norm_key(repo_path, platform_name=plat)
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        freshness_bonus = ((total_repos - idx) / max(1, total_repos)) * 5.0
        results.append(
            SmartPlace(
                label=_display_label(repo_path),
                path=repo_path,
                source="repo",
                badge="[GIT]",
                score=round(40.0 + freshness_bonus, 3),
                is_remote=False,
            )
        )

    return results


# --- R-PL-002: MS-SHLLINK Binary Parser & Quick Access / GTK Bookmarks ---


def _read_utf16le_z(data: bytes | bytearray | memoryview, start: int, end: int) -> str | None:
    """Read a NUL-terminated UTF-16LE string strictly on 2-byte aligned offsets."""
    if start < 0 or end > len(data) or start >= end:
        return None
    for pos in range(start, end - 1, 2):
        if data[pos] == 0 and data[pos + 1] == 0:
            try:
                return bytes(data[start:pos]).decode("utf-16-le")
            except UnicodeDecodeError:
                return None
    return None


def _read_ansi_z(data: bytes | bytearray | memoryview, start: int, end: int) -> str | None:
    """Read a NUL-terminated ANSI/UTF-8 string bounded by [start, end)."""
    if start < 0 or end > len(data) or start >= end:
        return None
    buf = bytes(data[start:end])
    nul = buf.find(b"\x00")
    if nul == -1:
        return None
    raw = buf[:nul]
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _join_lnk_parts(base: str, suffix: str) -> str:
    """Join MS-SHLLINK base path and CommonPathSuffix cleanly."""
    if not suffix:
        return base
    sep = "/" if ("/" in base and "\\" not in base) else "\\"
    if base.endswith(("\\", "/")) or suffix.startswith(("\\", "/")):
        return base.rstrip("\\/") + sep + suffix.lstrip("\\/")
    return base + sep + suffix


def _parse_lnk_with_attrs(data: bytes) -> tuple[str, int] | None:
    """Parse MS-SHLLINK binary payload returning (target_path, file_attributes) or None."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        return None
    total = len(data)
    if total < _LNK_HEADER_SIZE:
        return None

    header_size = struct.unpack_from("<I", data, 0)[0]
    if header_size != _LNK_HEADER_SIZE:
        return None
    if bytes(data[4:20]) != _LNK_CLSID:
        return None

    link_flags, file_attrs = struct.unpack_from("<II", data, 0x14)
    if (link_flags & _LNK_FLAG_FORCE_NO_LINKINFO) or not (link_flags & _LNK_FLAG_HAS_LINKINFO):
        return None

    offset = _LNK_HEADER_SIZE
    if link_flags & _LNK_FLAG_HAS_IDLIST:
        if offset + 2 > total:
            return None
        id_list_size = struct.unpack_from("<H", data, offset)[0]
        offset += 2 + id_list_size
        if offset > total:
            return None

    li_start = offset
    if li_start + 0x1C > total:
        return None

    (
        link_info_size,
        link_info_header_size,
        link_info_flags,
        _volume_id_offset,
        local_base_path_offset,
        common_net_rel_link_offset,
        common_path_suffix_offset,
    ) = struct.unpack_from("<7I", data, li_start)

    if link_info_header_size < 0x1C or link_info_size < link_info_header_size:
        return None
    li_end = li_start + link_info_size
    if li_end > total:
        return None

    local_base_path_offset_u = 0
    common_path_suffix_offset_u = 0
    if link_info_header_size >= 0x24:
        if li_start + 0x24 > li_end:
            return None
        local_base_path_offset_u, common_path_suffix_offset_u = struct.unpack_from(
            "<II", data, li_start + 0x1C
        )

    # 1. Local volume path (VolumeIDAndLocalBasePath)
    if link_info_flags & 0x01:
        base: str | None = None
        suffix: str | None = ""
        if link_info_header_size >= 0x24 and local_base_path_offset_u > 0:
            if local_base_path_offset_u < link_info_header_size or li_start + local_base_path_offset_u >= li_end:
                return None
            base = _read_utf16le_z(data, li_start + local_base_path_offset_u, li_end)
            if common_path_suffix_offset_u > 0:
                if common_path_suffix_offset_u < link_info_header_size or li_start + common_path_suffix_offset_u >= li_end:
                    return None
                suffix = _read_utf16le_z(data, li_start + common_path_suffix_offset_u, li_end)
            elif common_path_suffix_offset > 0:
                if common_path_suffix_offset < link_info_header_size or li_start + common_path_suffix_offset >= li_end:
                    return None
                suffix = _read_ansi_z(data, li_start + common_path_suffix_offset, li_end)
        elif local_base_path_offset > 0:
            if local_base_path_offset < link_info_header_size or li_start + local_base_path_offset >= li_end:
                return None
            base = _read_ansi_z(data, li_start + local_base_path_offset, li_end)
            if common_path_suffix_offset > 0:
                if common_path_suffix_offset < link_info_header_size or li_start + common_path_suffix_offset >= li_end:
                    return None
                suffix = _read_ansi_z(data, li_start + common_path_suffix_offset, li_end)

        if base is not None and suffix is not None and is_valid_path_input(base):
            target = _join_lnk_parts(base, suffix)
            if is_valid_path_input(target):
                return (target, file_attrs)

    # 2. Network share path (CommonNetworkRelativeLinkAndPathSuffix)
    if link_info_flags & 0x02:
        if common_net_rel_link_offset < link_info_header_size:
            return None
        cnrl_start = li_start + common_net_rel_link_offset
        if cnrl_start + 0x14 > li_end:
            return None
        cnrl_size, _cnrl_flags, net_name_offset, _dev_name_offset, _net_provider = (
            struct.unpack_from("<5I", data, cnrl_start)
        )
        if cnrl_size < 0x14:
            return None
        cnrl_end = cnrl_start + cnrl_size
        if cnrl_end > li_end:
            return None

        net_name: str | None = None
        if net_name_offset > 0x14 and cnrl_start + 0x18 <= cnrl_end:
            net_name_offset_u = struct.unpack_from("<I", data, cnrl_start + 0x14)[0]
            if net_name_offset_u >= 0x18 and cnrl_start + net_name_offset_u < cnrl_end:
                net_name = _read_utf16le_z(data, cnrl_start + net_name_offset_u, cnrl_end)
        if net_name is None and net_name_offset >= 0x14 and cnrl_start + net_name_offset < cnrl_end:
            net_name = _read_ansi_z(data, cnrl_start + net_name_offset, cnrl_end)

        suffix_net: str | None = ""
        if link_info_header_size >= 0x24 and common_path_suffix_offset_u > 0:
            if common_path_suffix_offset_u < link_info_header_size or li_start + common_path_suffix_offset_u >= li_end:
                return None
            suffix_net = _read_utf16le_z(data, li_start + common_path_suffix_offset_u, li_end)
        elif common_path_suffix_offset > 0:
            if common_path_suffix_offset < link_info_header_size or li_start + common_path_suffix_offset >= li_end:
                return None
            suffix_net = _read_ansi_z(data, li_start + common_path_suffix_offset, li_end)

        if net_name is not None and suffix_net is not None and is_valid_path_input(net_name):
            if suffix_net:
                target = net_name.rstrip("\\") + "\\" + suffix_net.lstrip("\\")
            else:
                target = net_name
            if is_valid_path_input(target):
                return (target, file_attrs)

    return None


def parse_lnk_target(data: bytes) -> str | None:
    """Parse a Windows ShellLink (.lnk) binary buffer and return its target path or None."""
    parsed = _parse_lnk_with_attrs(data)
    return parsed[0] if parsed is not None else None


def _decode_file_uri(
    uri: str,
    *,
    platform_name: str | None = None,
    allow_remote_unc: bool = False,
) -> tuple[str, bool] | None:
    """Decode a file:// URI into (path, is_remote), rejecting malformed/non-file URIs."""
    if not isinstance(uri, str) or not is_valid_path_input(uri):
        return None
    try:
        parsed = urllib.parse.urlsplit(uri.strip())
    except ValueError:
        return None
    if parsed.scheme.lower() != "file":
        return None

    netloc = urllib.parse.unquote(parsed.netloc)
    raw_path = urllib.parse.unquote(parsed.path)
    if "\x00" in netloc or "\x00" in raw_path:
        return None

    is_win = _fs_platform(platform_name) == "nt"

    if netloc and netloc.lower() != "localhost":
        if not allow_remote_unc:
            return None
        segments = [seg for seg in raw_path.split("/") if seg]
        if not segments:
            return None
        unc_path = "\\\\" + netloc + "\\" + "\\".join(segments)
        if not is_valid_path_input(unc_path):
            return None
        return (unc_path, True)

    if not raw_path:
        return None

    # Windows drive URI: file:///c%3A/Work -> /c:/Work -> C:\Work (win32) or C:/Work
    if (
        len(raw_path) >= 3
        and raw_path[0] == "/"
        and raw_path[1].isascii()
        and raw_path[1].isalpha()
        and raw_path[2] == ":"
    ):
        if len(raw_path) > 3 and raw_path[3] != "/":
            return None
        drive_path = raw_path[1].upper() + raw_path[2:]
        if len(drive_path) == 2:
            drive_path += "\\" if is_win else "/"
        elif is_win:
            drive_path = drive_path.replace("/", "\\")
        if not is_valid_path_input(drive_path):
            return None
        return (drive_path, _is_remote_path(drive_path, platform_name=platform_name))

    if not is_valid_path_input(raw_path):
        return None
    return (raw_path, _is_remote_path(raw_path, platform_name=platform_name))


def discover_quick_access_places(
    *,
    recent_dir: Path | None = None,
    gtk_bookmarks_path: Path | None = None,
    platform_name: str | None = None,
    max_files: int = 60,
    cancel_event: threading.Event | None = None,
) -> list[SmartPlace]:
    """Harvest Windows Quick Access .lnk directory targets and Linux GTK bookmarks."""
    if _is_cancelled(cancel_event):
        return []

    plat = platform_name if platform_name is not None else sys.platform
    is_win = _fs_platform(plat) == "nt"

    places: list[SmartPlace] = []
    seen_keys: set[str] = set()

    # Windows Quick Access / Recent .lnk files
    if recent_dir is not None or (is_win and gtk_bookmarks_path is None):
        rec_dir = Path(recent_dir) if recent_dir is not None else None
        if rec_dir is None:
            appdata = os.environ.get("APPDATA", "").strip()
            if appdata:
                rec_dir = Path(appdata) / "Microsoft" / "Windows" / "Recent"
        if rec_dir is not None and max_files > 0 and safe_is_dir(rec_dir):
            native_rec = to_native_path(rec_dir)
            lnk_entries: list[tuple[float, str]] = []
            if native_rec:
                try:
                    with os.scandir(native_rec) as it:
                        for entry in it:
                            if _is_cancelled(cancel_event):
                                break
                            if not entry.name.lower().endswith(".lnk"):
                                continue
                            try:
                                if not entry.is_file(follow_symlinks=False):
                                    continue
                                st = entry.stat(follow_symlinks=False)
                                lnk_entries.append((float(st.st_mtime), entry.path))
                            except (PermissionError, OSError, RuntimeError, ValueError):
                                continue
                except (PermissionError, OSError, RuntimeError, ValueError):
                    lnk_entries = []

            lnk_entries.sort(key=lambda item: -item[0])
            lnk_entries = lnk_entries[:max_files]
            total_lnk = len(lnk_entries)
            for idx, (_, lnk_path) in enumerate(lnk_entries):
                if _is_cancelled(cancel_event):
                    break
                try:
                    with open(lnk_path, "rb") as fh:
                        data = fh.read(_MAX_LNK_BYTES)
                except (PermissionError, OSError, RuntimeError, ValueError):
                    continue
                parsed = _parse_lnk_with_attrs(data)
                if parsed is None:
                    continue
                target, file_attrs = parsed
                if not is_valid_path_input(target):
                    continue
                is_remote = _is_remote_path(target, platform_name=plat)
                if file_attrs != 0 and (file_attrs & _FILE_ATTRIBUTE_DIRECTORY) == 0:
                    continue
                if not is_remote:
                    if not safe_is_dir(target) or probe_dir_access(target) != "ok":
                        continue
                key = _place_norm_key(target, platform_name=plat)
                if not key or key in seen_keys:
                    continue
                seen_keys.add(key)
                recency_bonus = ((total_lnk - idx) / max(1, total_lnk)) * 4.0
                places.append(
                    SmartPlace(
                        label=_display_label(target),
                        path=target,
                        source="quick_access",
                        badge="[QA]",
                        score=round(36.0 + recency_bonus, 3),
                        is_remote=is_remote,
                    )
                )

    # POSIX GTK-3.0 bookmarks
    if gtk_bookmarks_path is not None or (not is_win and recent_dir is None):
        bm_path: Path | None
        if gtk_bookmarks_path is not None:
            bm_path = Path(gtk_bookmarks_path)
        else:
            home_dir = _safe_home(None)
            bm_path = (home_dir / ".config" / "gtk-3.0" / "bookmarks") if home_dir is not None else None

        if bm_path is not None:
            raw_text = ""
            try:
                native_bm = to_native_path(bm_path)
                if native_bm:
                    with open(native_bm, "rb") as fh:
                        raw_bytes = fh.read(_MAX_GTK_BYTES)
                    raw_text = raw_bytes.decode("utf-8", errors="replace")
            except (PermissionError, OSError, RuntimeError, ValueError):
                raw_text = ""

            lines = raw_text.splitlines()
            total_lines = len(lines)
            for idx, raw_line in enumerate(lines):
                if _is_cancelled(cancel_event):
                    break
                stripped = raw_line.strip()
                if not stripped:
                    continue
                parts = stripped.split(" ", 1)
                uri = parts[0].strip()
                custom_label = _clean_label(parts[1]) if len(parts) > 1 else ""
                decoded = _decode_file_uri(uri, platform_name=plat, allow_remote_unc=False)
                if decoded is None:
                    continue
                target_path, is_remote = decoded
                if is_remote:
                    continue
                if not safe_is_dir(target_path) or probe_dir_access(target_path) != "ok":
                    continue
                key = _place_norm_key(target_path, platform_name=plat)
                if not key or key in seen_keys:
                    continue
                seen_keys.add(key)
                order_bonus = ((total_lines - idx) / max(1, total_lines)) * 4.0
                places.append(
                    SmartPlace(
                        label=custom_label or _display_label(target_path),
                        path=target_path,
                        source="quick_access",
                        badge="[QA]",
                        score=round(36.0 + order_bonus, 3),
                        is_remote=False,
                    )
                )

    return places


# --- R-PL-003: VS Code Workspace & Shell History Discovery ---


def _extract_vscode_uris(payload: object) -> list[tuple[str, bool]]:
    """Extract (uri, is_workspace_file) pairs from VS Code storage.json / state.vscdb JSON."""
    if not isinstance(payload, dict):
        return []
    found: list[tuple[str, bool]] = []

    def _collect_entry_list(items: object) -> None:
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, str):
                found.append((item, item.lower().endswith(".code-workspace")))
            elif isinstance(item, dict):
                folder_uri = item.get("folderUri")
                if isinstance(folder_uri, str):
                    found.append((folder_uri, False))
                ws = item.get("workspace")
                if isinstance(ws, dict):
                    cfg = ws.get("configPath")
                    if isinstance(cfg, str):
                        found.append((cfg, True))
                cfg_uri = item.get("configURIPath") or item.get("configPath")
                if isinstance(cfg_uri, str):
                    found.append((cfg_uri, True))

    opened = payload.get("openedPathsList")
    if isinstance(opened, dict):
        _collect_entry_list(opened.get("entries"))
        _collect_entry_list(opened.get("workspaces3"))
        _collect_entry_list(opened.get("workspaces2"))

    _collect_entry_list(payload.get("entries"))
    _collect_entry_list(payload.get("workspaces3"))
    _collect_entry_list(payload.get("workspaces2"))

    return found


def _parent_for_workspace(path: str, *, is_remote: bool, platform_name: str | None) -> str:
    """Resolve a .code-workspace file path to its parent folder cleanly."""
    if is_remote or _is_win_drive_abs(path):
        if "/" in path and "\\" not in path:
            parent = path.rsplit("/", 1)[0]
            if len(parent) == 2 and parent[1] == ":":
                return parent + "/"
            return parent
        return ntpath.dirname(path)
    return str(Path(path).parent)


def _read_vscode_state_vscdb(db_path: Path) -> list[tuple[str, bool]]:
    """Read history.recentlyOpenedPathsList strictly via read-only immutable SQLite URI."""
    try:
        if not db_path.is_file():
            return []
        db_uri = f"{db_path.resolve().as_uri()}?mode=ro&immutable=1"
    except (PermissionError, OSError, RuntimeError, ValueError):
        return []

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(db_uri, uri=True, timeout=0.2)
        row = conn.execute(
            "SELECT value FROM ItemTable WHERE key = 'history.recentlyOpenedPathsList' LIMIT 1"
        ).fetchone()
        if not row or row[0] is None:
            return []
        raw_val = row[0]
        if isinstance(raw_val, bytes):
            raw_val = raw_val.decode("utf-8", errors="replace")
        if not isinstance(raw_val, str):
            return []
        parsed = json.loads(raw_val)
        return _extract_vscode_uris(parsed)
    except (sqlite3.Error, OSError, RuntimeError, ValueError, json.JSONDecodeError):
        return []
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass


def discover_vscode_places(
    *,
    vscode_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
    home: Path | None = None,
    platform_name: str | None = None,
    cancel_event: threading.Event | None = None,
) -> list[SmartPlace]:
    """Read VS Code storage.json and state.vscdb read-only and decode folder/UNC URIs."""
    if _is_cancelled(cancel_event):
        return []

    plat = platform_name if platform_name is not None else sys.platform
    env_map = os.environ if env is None else env
    home_dir = _safe_home(home)

    base_dir: Path | None
    if vscode_dir is not None:
        base_dir = Path(vscode_dir)
    else:
        low_plat = plat.strip().lower()
        if _fs_platform(plat) == "nt":
            appdata = _env_get_ci(env_map, "APPDATA").strip()
            base_dir = (Path(appdata) / "Code") if appdata else None
        elif low_plat == "darwin":
            base_dir = (home_dir / "Library" / "Application Support" / "Code") if home_dir is not None else None
        else:
            xdg = _env_get_ci(env_map, "XDG_CONFIG_HOME").strip()
            if xdg:
                base_dir = Path(xdg) / "Code"
            elif home_dir is not None:
                base_dir = home_dir / ".config" / "Code"
            else:
                base_dir = None

    if base_dir is None:
        return []

    json_candidates = (
        base_dir / "storage.json",
        base_dir / "globalStorage" / "storage.json",
        base_dir / "User" / "globalStorage" / "storage.json",
        base_dir / "User" / "storage.json",
    )
    db_candidates = (
        base_dir / "globalStorage" / "state.vscdb",
        base_dir / "User" / "globalStorage" / "state.vscdb",
        base_dir / "state.vscdb",
    )

    raw_uris: list[tuple[str, bool]] = []
    seen_files: set[str] = set()

    for json_path in json_candidates:
        if _is_cancelled(cancel_event):
            break
        fk = _place_norm_key(str(json_path), platform_name=plat)
        if fk in seen_files:
            continue
        seen_files.add(fk)
        try:
            if not json_path.is_file():
                continue
            native_json = to_native_path(json_path)
            if not native_json:
                continue
            with open(native_json, "rb") as fh:
                raw_bytes = fh.read(_MAX_VSCODE_JSON_BYTES)
            parsed_json = json.loads(raw_bytes.decode("utf-8", errors="replace"))
            raw_uris.extend(_extract_vscode_uris(parsed_json))
        except (PermissionError, OSError, RuntimeError, ValueError, json.JSONDecodeError):
            continue

    for db_path in db_candidates:
        if _is_cancelled(cancel_event):
            break
        fk = _place_norm_key(str(db_path), platform_name=plat)
        if fk in seen_files:
            continue
        seen_files.add(fk)
        raw_uris.extend(_read_vscode_state_vscdb(db_path))

    places: list[SmartPlace] = []
    seen_keys: set[str] = set()
    total = len(raw_uris)

    for idx, (uri, is_workspace) in enumerate(raw_uris):
        if _is_cancelled(cancel_event):
            break
        decoded = _decode_file_uri(uri, platform_name=plat, allow_remote_unc=True)
        if decoded is None:
            continue
        target_path, is_remote = decoded
        if is_workspace or target_path.lower().endswith(".code-workspace"):
            target_path = _parent_for_workspace(target_path, is_remote=is_remote, platform_name=plat)
        if not is_valid_path_input(target_path):
            continue
        key = _place_norm_key(target_path, platform_name=plat)
        if not key or key in seen_keys:
            continue
        seen_keys.add(key)
        recency_bonus = ((total - idx) / max(1, total)) * 4.0
        places.append(
            SmartPlace(
                label=_display_label(target_path),
                path=target_path,
                source="vscode",
                badge="[VS]",
                score=round(38.0 + recency_bonus, 3),
                is_remote=is_remote,
            )
        )

    return places


def _read_tail_lines(path: Path, max_lines: int, max_bytes: int = _MAX_HISTORY_BYTES) -> list[str]:
    """Read at most the last max_bytes of path and return up to max_lines newest lines."""
    if max_lines <= 0 or max_bytes <= 0:
        return []
    try:
        native = to_native_path(path)
        if not native:
            return []
        with open(native, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            start = max(0, size - max_bytes)
            fh.seek(start)
            chunk = fh.read(max_bytes)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return []

    if start > 0:
        nl = chunk.find(b"\n")
        if nl != -1:
            chunk = chunk[nl + 1 :]
    lines = chunk.decode("utf-8", errors="replace").splitlines()
    if len(lines) > max_lines:
        lines = lines[-max_lines:]
    return lines


def _tokenize_shell_line(line: str) -> list[str] | None:
    """Quote-aware tokenizer preserving Windows backslashes (never shlex(posix=True))."""
    tokens: list[str] = []
    buf: list[str] = []
    in_token = False
    quote: str | None = None
    i = 0
    n = len(line)

    while i < n:
        ch = line[i]
        if quote is not None:
            if ch == quote:
                quote = None
            else:
                buf.append(ch)
            i += 1
            continue

        if ch in ('"', "'"):
            quote = ch
            in_token = True
            i += 1
            continue

        if ch.isspace():
            if in_token:
                tokens.append("".join(buf))
                buf.clear()
                in_token = False
            i += 1
            continue

        # Allow POSIX escaped space ("\ ") only when the current token is already a POSIX path.
        if (
            ch == "\\"
            and i + 1 < n
            and line[i + 1] == " "
            and buf
            and buf[0] in ("/", "~")
        ):
            buf.append(" ")
            in_token = True
            i += 2
            continue

        buf.append(ch)
        in_token = True
        i += 1

    if quote is not None:
        return None  # Unclosed quote -> malformed
    if in_token:
        tokens.append("".join(buf))
    return tokens


def _parse_shell_cd_target(
    raw_line: str,
    *,
    home_dir: Path | None,
    platform_name: str | None,
) -> tuple[str, bool] | None:
    """Parse one history line into (absolute_path, is_remote) or None."""
    stripped = raw_line.strip()
    if not stripped:
        return None
    cleaned = _ZSH_HISTORY_PREFIX_RE.sub("", stripped).strip()
    if not cleaned or cleaned.startswith("#"):
        return None
    if any(ch in _SHELL_FORBIDDEN_CHARS for ch in cleaned):
        return None

    tokens = _tokenize_shell_line(cleaned)
    if not tokens:
        return None

    cmd = tokens[0].lower()
    if cmd not in _SHELL_CD_COMMANDS:
        return None

    idx = 1
    inline_target: str | None = None
    while idx < len(tokens):
        tok = tokens[idx]
        low = tok.lower()
        if tok == "--":
            idx += 1
            break
        if low in _SHELL_CD_FLAGS:
            idx += 1
            continue
        if low.startswith(("-path:", "-literalpath:")):
            inline_target = tok.split(":", 1)[1]
            idx += 1
            break
        if tok.startswith("-"):
            return None
        break

    if inline_target is not None:
        if idx != len(tokens):
            return None
        target = inline_target
    else:
        if idx >= len(tokens) or idx + 1 != len(tokens):
            return None
        target = tokens[idx]

    target = target.strip()
    if not is_valid_path_input(target):
        return None
    if any(ch in _SHELL_FORBIDDEN_CHARS for ch in target):
        return None

    # Expand ~ strictly against injected home_dir
    is_posix_target = _fs_platform(platform_name) != "nt"
    if target == "~":
        if home_dir is None:
            return None
        target = home_dir.as_posix() if is_posix_target else str(home_dir)
    elif target.startswith(("~/", "~\\")):
        if home_dir is None:
            return None
        sub = target[2:].replace("\\", "/").lstrip("/")
        if is_posix_target:
            base = home_dir.as_posix().rstrip("/")
            target = f"{base}/{sub}" if sub else (base or "/")
        else:
            target = str(home_dir / sub) if sub else str(home_dir)
    elif target.startswith("~"):
        return None

    # Require an absolute path (UNC, Windows drive, or POSIX /); skip relative paths
    if _normalize_unc(target) is not None:
        return (target, True)
    if _is_win_drive_abs(target):
        return (target, _is_remote_path(target, platform_name=platform_name))
    if target.startswith("/"):
        return (target, _is_remote_path(target, platform_name=platform_name))
    return None


def discover_shell_history_places(
    *,
    history_files: Sequence[Path] | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
    platform_name: str | None = None,
    max_lines: int = 1000,
    cancel_event: threading.Event | None = None,
) -> list[SmartPlace]:
    """Read bounded tails of PowerShell, Bash, and Zsh history and extract absolute cd targets."""
    if _is_cancelled(cancel_event) or max_lines <= 0:
        return []

    plat = platform_name if platform_name is not None else sys.platform
    home_dir = _safe_home(home)
    env_map = os.environ if env is None else env

    files: list[Path]
    if history_files is not None:
        files = [Path(p) for p in history_files]
    else:
        files = []
        appdata = _env_get_ci(env_map, "APPDATA").strip()
        if appdata:
            files.append(
                Path(appdata)
                / "Microsoft"
                / "Windows"
                / "PowerShell"
                / "PSReadLine"
                / "ConsoleHost_history.txt"
            )
        if home_dir is not None:
            files.extend([
                home_dir / ".local" / "share" / "powershell" / "PSReadLine" / "ConsoleHost_history.txt",
                home_dir / ".bash_history",
                home_dir / ".zsh_history",
            ])

    stats: dict[str, tuple[str, bool, int, int]] = {}  # key -> (path, is_remote, freq, last_seq)
    seq = 0

    for hfile in files:
        if _is_cancelled(cancel_event):
            break
        lines = _read_tail_lines(hfile, max_lines=max_lines)
        for raw_line in lines:
            if _is_cancelled(cancel_event):
                break
            seq += 1
            parsed = _parse_shell_cd_target(raw_line, home_dir=home_dir, platform_name=plat)
            if parsed is None:
                continue
            target_path, is_remote = parsed
            key = _place_norm_key(target_path, platform_name=plat)
            if not key:
                continue
            prev = stats.get(key)
            if prev is None:
                stats[key] = (target_path, is_remote, 1, seq)
            else:
                stats[key] = (target_path, is_remote or prev[1], prev[2] + 1, seq)

    if not stats:
        return []

    total_seq = max(1, seq)
    places: list[SmartPlace] = []
    for target_path, is_remote, freq, last_seq in stats.values():
        freq_bonus = min(freq, 10) * 0.6
        recency_bonus = (last_seq / total_seq) * 4.0
        places.append(
            SmartPlace(
                label=_display_label(target_path),
                path=target_path,
                source="shell_history",
                badge="[CD]",
                score=round(25.0 + freq_bonus + recency_bonus, 3),
                is_remote=is_remote,
            )
        )

    places.sort(key=lambda p: (-p.score, p.label.casefold(), p.path.casefold()))
    return places


# --- R-PL-004: Ranked Deduplication, Dismissal Filtering & Remote Safety ---


def _build_exclusion_keys(
    keys: AbstractSet[str],
    *,
    platform_name: str | None = None,
) -> set[str]:
    excluded: set[str] = set()
    for raw in keys:
        if not isinstance(raw, str) or not is_valid_path_input(raw):
            continue
        excluded.add(raw)
        pk = _place_norm_key(raw, platform_name=platform_name)
        if pk:
            excluded.add(pk)
        try:
            nk = norm_key(raw)
            if nk:
                excluded.add(nk)
        except (OSError, RuntimeError, ValueError):
            pass
    return excluded


def discover_places(
    *,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
    platform_name: str | None = None,
    recent_dir: Path | None = None,
    gtk_bookmarks_path: Path | None = None,
    vscode_dir: Path | None = None,
    history_files: Sequence[Path] | None = None,
    pinned_keys: AbstractSet[str] = frozenset(),
    dismissed_keys: AbstractSet[str] = frozenset(),
    health_cache: PathHealthCache | Mapping[str, AccessState] | None = None,
    max_places: int = 20,
    max_seconds: float = 2.0,
    clock: Callable[[], float] = time.monotonic,
    cancel_event: threading.Event | None = None,
) -> tuple[SmartPlace, ...]:
    """Combine all discovery sources with dedup, multi-source boost, dismissal & remote safety."""
    start = clock()
    if _is_cancelled(cancel_event) or max_places <= 0 or max_seconds <= 0.0:
        return ()

    plat = platform_name if platform_name is not None else sys.platform
    is_win = _fs_platform(plat) == "nt"

    def _exhausted() -> bool:
        return _is_cancelled(cancel_event) or (clock() - start) >= max_seconds

    candidates: list[SmartPlace] = []

    # 1. Known OS, cloud & Git repos
    if not _exhausted():
        rem = max(0.0, min(max_seconds * 0.75, max_seconds - (clock() - start)))
        candidates.extend(
            discover_known_and_repo_places(
                home=home,
                env=env,
                platform_name=plat,
                max_seconds=rem,
                clock=clock,
                cancel_event=cancel_event,
            )
        )

    # 2. Quick Access (.lnk) / GTK bookmarks (isolated to home when explicitly supplied)
    if not _exhausted():
        eff_recent_dir = recent_dir
        eff_gtk_path = gtk_bookmarks_path
        if home is not None and eff_recent_dir is None and eff_gtk_path is None:
            if not is_win:
                eff_gtk_path = Path(home) / ".config" / "gtk-3.0" / "bookmarks"
            elif env is not None:
                appdata = _env_get_ci(env, "APPDATA").strip()
                eff_recent_dir = (
                    Path(appdata) / "Microsoft" / "Windows" / "Recent"
                    if appdata
                    else Path(home) / ".folio-no-recent"
                )
        candidates.extend(
            discover_quick_access_places(
                recent_dir=eff_recent_dir,
                gtk_bookmarks_path=eff_gtk_path,
                platform_name=plat,
                cancel_event=cancel_event,
            )
        )

    # 3. VS Code recent workspaces
    if not _exhausted():
        candidates.extend(
            discover_vscode_places(
                vscode_dir=vscode_dir,
                env=env,
                home=home,
                platform_name=plat,
                cancel_event=cancel_event,
            )
        )

    # 4. Shell history
    if not _exhausted():
        candidates.extend(
            discover_shell_history_places(
                history_files=history_files,
                home=home,
                env=env,
                platform_name=plat,
                cancel_event=cancel_event,
            )
        )

    if not candidates or _is_cancelled(cancel_event):
        return ()

    excluded = _build_exclusion_keys(pinned_keys, platform_name=plat) | _build_exclusion_keys(
        dismissed_keys, platform_name=plat
    )

    # Deduplicate by normalized key and track distinct sources for multi-source boosting
    grouped: dict[str, tuple[SmartPlace, set[str], float, bool]] = {}
    for cand in candidates:
        if not is_valid_path_input(cand.path):
            continue
        key = _place_norm_key(cand.path, platform_name=plat)
        if not key or key in excluded:
            continue
        is_remote = cand.is_remote or _is_remote_path(cand.path, platform_name=plat)
        existing = grouped.get(key)
        if existing is None:
            grouped[key] = (cand, {cand.source}, cand.score, is_remote)
        else:
            best_rep, sources, best_score, any_remote = existing
            sources.add(cand.source)
            if cand.score > best_score:
                best_rep = cand
                best_score = cand.score
            grouped[key] = (best_rep, sources, best_score, any_remote or is_remote)

    ranked: list[SmartPlace] = []
    for rep, sources, base_score, is_remote in grouped.values():
        if _exhausted():
            break
        if is_remote:
            state = _lookup_health(health_cache, rep.path, platform_name=plat)
            if state in {"denied", "offline"}:
                continue
        else:
            if not is_valid_path_input(rep.path):
                continue
            if not safe_is_dir(rep.path) or probe_dir_access(rep.path) != "ok":
                continue

        multi_boost = (len(sources) - 1) * 25.0
        clean_lbl = _clean_label(rep.label) or _display_label(rep.path)
        ranked.append(
            SmartPlace(
                label=clean_lbl,
                path=rep.path,
                source=rep.source,
                badge=rep.badge,
                score=round(base_score + multi_boost, 3),
                is_remote=is_remote,
            )
        )

    ranked.sort(key=lambda p: (-p.score, p.label.casefold(), p.path.casefold()))
    return tuple(ranked[:max_places])


# --- R-PL-005: Bounded Clipboard Reading, Path Detection & Tab Completion ---


def _cap_clipboard_text(raw: object, max_bytes: int) -> str | None:
    if raw is None or max_bytes <= 0:
        return None
    if isinstance(raw, bytes):
        text = raw[:max_bytes].decode("utf-8", errors="ignore")
    elif isinstance(raw, str):
        encoded = raw.encode("utf-8", errors="replace")
        text = encoded[:max_bytes].decode("utf-8", errors="ignore") if len(encoded) > max_bytes else raw
    else:
        return None
    return text if text else None


def _read_win32_clipboard_text(max_bytes: int) -> str | None:
    """Read CF_UNICODETEXT on Windows bounded via GlobalSize to prevent huge allocations."""
    try:
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        user32.IsClipboardFormatAvailable.restype = wintypes.BOOL
        user32.OpenClipboard.argtypes = [wintypes.HWND]
        user32.OpenClipboard.restype = wintypes.BOOL
        user32.GetClipboardData.argtypes = [wintypes.UINT]
        user32.GetClipboardData.restype = wintypes.HANDLE
        user32.CloseClipboard.argtypes = []
        user32.CloseClipboard.restype = wintypes.BOOL
        kernel32.GlobalSize.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalSize.restype = ctypes.c_size_t
        kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        kernel32.GlobalUnlock.restype = wintypes.BOOL

        cf_unicodetext = 13
        if not user32.IsClipboardFormatAvailable(cf_unicodetext):
            return None

        opened = False
        for attempt in range(2):
            if user32.OpenClipboard(None):
                opened = True
                break
            if attempt == 0:
                time.sleep(0.01)
        if not opened:
            return None

        try:
            handle = user32.GetClipboardData(cf_unicodetext)
            if not handle:
                return None
            byte_size = int(kernel32.GlobalSize(handle))
            if byte_size <= 0:
                return None
            # Cap UTF-16LE read to at most max_bytes * 2 bytes (2-byte aligned)
            read_len = min(byte_size, max(2, max_bytes * 2))
            read_len -= read_len % 2
            if read_len <= 0:
                return None
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return None
            try:
                raw_buf = ctypes.string_at(ptr, read_len)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()

        # Trim at first 2-byte aligned NUL terminator if present
        decoded = _read_utf16le_z(raw_buf, 0, len(raw_buf))
        if decoded is None:
            decoded = raw_buf.decode("utf-16-le", errors="ignore").split("\x00", 1)[0]
        return _cap_clipboard_text(decoded, max_bytes)
    except Exception:
        return None


def read_clipboard_text(
    *,
    platform_name: str | None = None,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] | None = None,
    run_cmd: Callable[..., object] | None = None,
    win32_reader: Callable[[], str | None] | None = None,
    timeout: float = 0.15,
    max_bytes: int = 4096,
) -> str | None:
    """Read bounded clipboard text cross-platform without blocking headless Linux sessions."""
    cap = max(0, int(max_bytes))
    if cap == 0:
        return None

    plat = (platform_name if platform_name is not None else sys.platform).strip().lower()
    env_map = os.environ if env is None else env
    which_fn = shutil.which if which is None else which
    run_fn = subprocess.run if run_cmd is None else run_cmd

    if _fs_platform(plat) == "nt":
        if win32_reader is not None:
            try:
                return _cap_clipboard_text(win32_reader(), cap)
            except Exception:
                return None
        return _read_win32_clipboard_text(cap)

    candidates: list[list[str]] = []
    if plat == "darwin":
        if which_fn("pbpaste"):
            candidates.append(["pbpaste"])
    else:
        has_wayland = bool(str(env_map.get("WAYLAND_DISPLAY", "")).strip())
        has_x11 = bool(str(env_map.get("DISPLAY", "")).strip())
        if not has_wayland and not has_x11:
            return None
        if has_wayland and which_fn("wl-paste"):
            candidates.append(["wl-paste", "-n"])
        if has_x11:
            if which_fn("xclip"):
                candidates.append(["xclip", "-o", "-selection", "clipboard"])
            if which_fn("xsel"):
                candidates.append(["xsel", "-ob"])

    bounded_timeout = max(0.01, float(timeout))
    for argv in candidates:
        try:
            proc = run_fn(
                argv,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=bounded_timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError):
            continue
        if getattr(proc, "returncode", 1) != 0:
            continue
        text = _cap_clipboard_text(getattr(proc, "stdout", None), cap)
        if text is not None:
            return text

    return None


def detect_clipboard_path(
    raw_text: str | None,
    *,
    health_cache: PathHealthCache | Mapping[str, AccessState] | None = None,
    platform_name: str | None = None,
) -> ClipboardPath | None:
    """Validate and classify a clipboard path without probing uncached remote shares."""
    if raw_text is None or not isinstance(raw_text, str):
        return None
    if "\x00" in raw_text or len(raw_text) > 4096:
        return None

    stripped = raw_text.strip()
    if not stripped or len(stripped) > _MAX_CLIPBOARD_PATH_LEN:
        return None
    if any(ch in stripped for ch in ("\n", "\r", "\x0b", "\x0c", "\x85", "\u2028", "\u2029")):
        return None

    cleaned = stripped
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
        cleaned = cleaned[1:-1].strip()
    if not is_valid_path_input(cleaned) or len(cleaned) > _MAX_CLIPBOARD_PATH_LEN:
        return None

    plat = platform_name if platform_name is not None else sys.platform
    if _is_remote_path(cleaned, platform_name=plat):
        state = _lookup_health(health_cache, cleaned, platform_name=plat)
        if state in {"denied", "offline"}:
            return None
        return ClipboardPath(path=cleaned, target_dir=cleaned, is_file=False, is_remote=True)

    try:
        expanded = Path(cleaned).expanduser()
    except (PermissionError, OSError, RuntimeError, ValueError):
        return None

    st = safe_stat(expanded, follow_symlinks=True)
    if st is None:
        return None
    resolved = safe_resolve(expanded)
    if not resolved:
        return None

    if stat.S_ISDIR(st.st_mode):
        if probe_dir_access(resolved) != "ok":
            return None
        return ClipboardPath(path=resolved, target_dir=resolved, is_file=False, is_remote=False)

    if stat.S_ISREG(st.st_mode):
        parent = str(Path(resolved).parent)
        if not is_valid_path_input(parent) or probe_dir_access(parent) != "ok":
            return None
        return ClipboardPath(path=resolved, target_dir=parent, is_file=True, is_remote=False)

    return None


def _is_absolute_prefix(raw: str) -> bool:
    return (
        raw.startswith("/")
        or raw.startswith("\\\\")
        or _is_win_drive_abs(raw)
        or _normalize_unc(raw) is not None
    )


def complete_path_prefix(
    prefix: str,
    *,
    base_dir: str = "",
    health_cache: PathHealthCache | Mapping[str, AccessState] | None = None,
    platform_name: str | None = None,
    limit: int = 30,
) -> list[str]:
    """Return sorted directory completions for prefix with trailing-sep and remote-parent guards."""
    if not isinstance(prefix, str) or not is_valid_path_input(prefix) or limit <= 0:
        return []

    plat = platform_name if platform_name is not None else sys.platform
    is_win = _fs_platform(plat) == "nt"
    raw = prefix

    # Tilde expansion preserving trailing separators
    if raw == "~":
        home_dir = _safe_home(None)
        if home_dir is None:
            return []
        home_str = str(home_dir)
        if _is_remote_path(home_str, platform_name=plat):
            if _lookup_health(health_cache, home_str, platform_name=plat) != "ok":
                return []
        if not safe_is_dir(home_str):
            return []
        if _lookup_health(health_cache, home_str, platform_name=plat) in {"denied", "offline"}:
            return []
        return [home_str]

    if raw.startswith(("~/", "~\\")):
        home_dir = _safe_home(None)
        if home_dir is None:
            return []
        home_str = str(home_dir)
        sep = "\\" if (is_win and "\\" in raw) else "/"
        expanded = home_str.rstrip("\\/") + sep + raw[2:]
    elif _is_absolute_prefix(raw):
        expanded = raw
    else:
        if not is_valid_path_input(base_dir):
            return []
        sep = "\\" if (is_win and "\\" in base_dir) else "/"
        expanded = base_dir.rstrip("\\/") + sep + raw

    # Incomplete UNC server prefix (e.g. "\\\\nas" or "//nas") has no share to list
    if (
        expanded.startswith(("\\\\", "//"))
        and (expanded.count("\\") + expanded.count("/")) <= 2
        and not expanded.endswith(("\\", "/"))
    ):
        return []

    # Split (parent, leaf) preserving trailing separators
    if expanded.endswith(("/", "\\")):
        parent = expanded
        leaf = ""
    else:
        last_sep = max(expanded.rfind("/"), expanded.rfind("\\"))
        if last_sep == -1:
            return []
        if last_sep == 0:
            parent = expanded[0]
            leaf = expanded[1:]
        else:
            parent = expanded[:last_sep]
            leaf = expanded[last_sep + 1 :]
            if (
                len(parent) == 2
                and parent[0].isascii()
                and parent[0].isalpha()
                and parent[1] == ":"
            ):
                parent = parent + expanded[last_sep]

    if not is_valid_path_input(parent):
        return []

    # Anti-hang remote-parent guard: never probe uncached or non-ok remote shares
    if _is_remote_path(parent, platform_name=plat):
        if _lookup_health(health_cache, parent, platform_name=plat) != "ok":
            return []

    if not safe_is_dir(parent):
        return []

    native_parent = to_native_path(parent)
    if not native_parent:
        return []

    leaf_cf = leaf.casefold()
    join_fn = ntpath.join if is_win else os.path.join
    matches: list[str] = []

    try:
        with os.scandir(native_parent) as it:
            for entry in it:
                name = entry.name
                if leaf_cf and not name.casefold().startswith(leaf_cf):
                    continue
                try:
                    if entry.is_symlink():
                        try:
                            link_target = os.readlink(entry.path)
                            if _is_remote_path(link_target, platform_name=plat):
                                continue
                        except (PermissionError, OSError, RuntimeError, ValueError):
                            continue
                    if not entry.is_dir(follow_symlinks=True):
                        continue
                except (PermissionError, OSError, RuntimeError, ValueError):
                    continue

                child_path = join_fn(parent, name)
                if _lookup_health(health_cache, child_path, platform_name=plat) in {"denied", "offline"}:
                    continue
                matches.append(child_path)
    except (PermissionError, OSError, RuntimeError, ValueError):
        return []

    matches.sort(key=lambda p: (p.casefold(), p))
    return matches[:limit]
