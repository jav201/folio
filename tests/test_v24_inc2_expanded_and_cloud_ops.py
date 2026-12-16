"""Independent blind core test suite for folio v2.4 increment 2 (Group `core`).

Covers R-CLD-010 through R-FOLD-005 against `.dev-flow/v2.4/inc-2/`
(`01-requirements.md`, `interfaces.md`, `graph.md`, `03-rulings.md`) without
reading the `inc-2` implementation.

All operator state (home directory, bookmarks, clipboard, environment,
entry-point discovery) is isolated by an autouse fixture. New `inc-2` symbols
are resolved inside test bodies via `getattr(...)` so pytest collects every
test cleanly on base commit `ca56add` without collection-time ImportError.
"""
from __future__ import annotations

import builtins
import errno
import importlib.metadata
import io
import os
import shutil
import stat
import time
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from rich.text import Text
from textual.screen import Screen
from textual.widgets import Static

import folio.app as app_mod
import folio.fileops as fileops_mod
import folio.fs_safe as fs_safe_mod
import folio.preview as preview_mod
from folio.actions import ActionResult
from folio.app import (
    FolioApp,
    FolioCommands,
    ScanMessage,
    _classify_compare_target,
    _probe_local_regular_file,
)
from folio.fileops import (
    ExtractPlan,
    _is_safe_zip_member,
    execute_extract,
    plan_extract,
    plan_transfer,
    plan_zip,
)
from folio.fs_safe import (
    FILE_ATTRIBUTE_DIRECTORY,
    FILE_ATTRIBUTE_OFFLINE,
    FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
    FILE_ATTRIBUTE_RECALL_ON_OPEN,
    FILE_ATTRIBUTE_REPARSE_POINT,
    IO_REPARSE_TAG_CLOUD_BASE,
    IO_REPARSE_TAG_MOUNT_POINT,
    IO_REPARSE_TAG_ONEDRIVE,
    IO_REPARSE_TAG_SYMLINK,
)
from folio.models import Entry, norm_key
from folio.plugins import (
    LoadedPlugin,
    PLUGIN_API_VERSION,
    PLUGIN_DISABLE_ENV,
    PLUGIN_ENTRY_POINT_GROUP,
    PluginRegistry,
)
from folio.preview import FilePreview, _read_zip_preview, read_file_preview
from folio.scanner import DirectoryMetadata, EntryMetadata, ScanFinished, ScanUpdate
from folio.themes import PALETTES
from folio.widgets import DossierInspector, FolioTree


# ---------------------------------------------------------------------------
# Constants & Operator State Isolation (Rule 4 — never touch real state)
# ---------------------------------------------------------------------------

_CLOUD_TAG = 0x9000601A
_APPEXECLINK_TAG = 0x8000001B
_DENIED_WINERRORS = (5, 65, 1314, 1326)
_EXPECTED_CLOUD_NOTE = "Cloud-only file (OneDrive/SharePoint) · press e to open"


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate every test from real clipboard, home dir, env flags, and plugins."""
    folio_home = tmp_path / "_isolated_folio_home"
    user_home = tmp_path / "_isolated_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    (user_home / ".config").mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("FOLIO_HOME", str(folio_home))
    monkeypatch.setenv("HOME", str(user_home))
    monkeypatch.setenv("USERPROFILE", str(user_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(user_home / ".config"))
    monkeypatch.setenv("APPDATA", str(user_home / "AppData" / "Roaming"))
    monkeypatch.setenv("LOCALAPPDATA", str(user_home / "AppData" / "Local"))
    monkeypatch.delenv(PLUGIN_DISABLE_ENV, raising=False)
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for key in list(os.environ):
        if key.casefold().startswith("onedrive"):
            monkeypatch.delenv(key, raising=False)

    copied: list[str] = []

    def _safe_copy(text: str, **_kwargs: Any) -> ActionResult:
        copied.append(text)
        return ActionResult(True, "Copied (isolated)", backend="mock")

    if hasattr(app_mod, "copy_text_to_clipboard"):
        monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _safe_copy)

    orig_ep = importlib.metadata.entry_points

    def _isolated_entry_points(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP:
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _isolated_entry_points)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


# ---------------------------------------------------------------------------
# Reusable test doubles & helpers
# ---------------------------------------------------------------------------


class _WinOSError(OSError):
    """OSError carrying an explicit Windows winerror attribute on Linux/POSIX."""

    def __init__(self, winerror: int, message: str = "Windows error") -> None:
        super().__init__(0, message)
        self.winerror = winerror


def _strip_win_ext(p: Any) -> str:
    s = os.fspath(p)
    if s.startswith("\\\\?\\") and not s.upper().startswith("\\\\?\\UNC\\"):
        return s[4:]
    return s


def _same_path(a: Any, b: Any) -> bool:
    return os.path.normcase(os.path.normpath(_strip_win_ext(a))) == os.path.normcase(
        os.path.normpath(_strip_win_ext(b))
    )


def _make_stat(
    *,
    mode: Any = stat.S_IFREG | 0o644,
    size: Any = 128,
    mtime: float = 1700000000.0,
    ctime: float = 1700000000.0,
    attrs: Any = 0,
    tag: Any = 0,
    include_size: bool = True,
    include_mode: bool = True,
) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "st_mtime": mtime,
        "st_ctime": ctime,
        "st_file_attributes": attrs,
        "st_reparse_tag": tag,
    }
    if include_mode:
        fields["st_mode"] = mode
    if include_size:
        fields["st_size"] = size
    return SimpleNamespace(**fields)


def _cloud_dir_stat(tag: int = _CLOUD_TAG) -> SimpleNamespace:
    return _make_stat(
        mode=stat.S_IFDIR | 0o755,
        size=0,
        attrs=FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY,
        tag=tag,
    )


def _cloud_file_stat(
    *,
    size: int = 128,
    tag: int = _CLOUD_TAG,
    unhydrated_flag: int = 0,
) -> SimpleNamespace:
    return _make_stat(
        mode=stat.S_IFREG | 0o644,
        size=size,
        attrs=FILE_ATTRIBUTE_REPARSE_POINT | 0x20 | unhydrated_flag,
        tag=tag,
    )


def _junction_dir_stat() -> SimpleNamespace:
    return _make_stat(
        mode=stat.S_IFDIR | 0o755,
        size=0,
        attrs=FILE_ATTRIBUTE_REPARSE_POINT | FILE_ATTRIBUTE_DIRECTORY,
        tag=IO_REPARSE_TAG_MOUNT_POINT,
    )


def _untagged_reparse_stat(*, is_dir: bool = True, size: int = 64) -> SimpleNamespace:
    return _make_stat(
        mode=(stat.S_IFDIR | 0o755) if is_dir else (stat.S_IFREG | 0o644),
        size=0 if is_dir else size,
        attrs=FILE_ATTRIBUTE_REPARSE_POINT | (FILE_ATTRIBUTE_DIRECTORY if is_dir else 0x20),
        tag=0,
    )


class _TrackedScandir:
    """Fake os.scandir iterator tracking entry/exit and handle closure."""

    def __init__(self, entries: list[Any] | None = None) -> None:
        self._entries = list(entries or [])
        self._idx = 0
        self.closed = False

    def __enter__(self) -> _TrackedScandir:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.closed = True
        return False

    def close(self) -> None:
        self.closed = True

    def __iter__(self) -> _TrackedScandir:
        return self

    def __next__(self) -> Any:
        if self._idx >= len(self._entries):
            raise StopIteration
        item = self._entries[self._idx]
        self._idx += 1
        return item


class _FakeDirEntry:
    """Minimal os.DirEntry stand-in enforcing follow_symlinks=False."""

    def __init__(
        self,
        name: str,
        path: str,
        *,
        is_dir: bool = False,
        is_symlink: bool = False,
        is_junction: bool | None = None,
        stat_result: Any = None,
        stat_error: Exception | None = None,
    ) -> None:
        self.name = name
        self.path = path
        self._is_dir = is_dir
        self._is_symlink = is_symlink
        self._is_junction = is_junction
        self._stat_result = stat_result
        self._stat_error = stat_error

    def __fspath__(self) -> str:
        return self.path

    def is_symlink(self) -> bool:
        return self._is_symlink

    def is_dir(self, follow_symlinks: bool = True) -> bool:
        assert follow_symlinks is False, "is_dir must pass follow_symlinks=False"
        return self._is_dir

    def stat(self, follow_symlinks: bool = True) -> Any:
        assert follow_symlinks is False, "stat must pass follow_symlinks=False"
        if self._stat_error is not None:
            raise self._stat_error
        return self._stat_result

    def is_junction(self) -> bool:
        return bool(self._is_junction)


class _InspectScreen(Screen[Any]):
    """Minimal non-modal Textual Screen for plugin inspect checks."""

    def __init__(self, target_path: Path, pal: Mapping[str, str]) -> None:
        super().__init__()
        self.target_path = target_path
        self.received_pal = pal

    def compose(self) -> Any:
        yield Static(f"Inspect {self.target_path.name}", id="plugin-screen-body")


class _TrackingPlugin:
    """Compliant v1 FolioPlugin recording every host call."""

    def __init__(
        self,
        *,
        plugin_id: str = "s19",
        label: str = "S19 Inspector",
        extensions: tuple[str, ...] = (".s19",),
    ) -> None:
        self.id = plugin_id
        self.label = label
        self.api_version = PLUGIN_API_VERSION
        self.extensions = extensions
        self.match_calls: list[Path] = []
        self.dossier_calls: list[tuple[Path, int]] = []
        self.screen_calls: list[Path] = []

    def matches(self, path: Path) -> bool:
        self.match_calls.append(path)
        return path.suffix.lower() in self.extensions

    def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Text:
        self.dossier_calls.append((path, width))
        return Text(f"Plugin dossier for {path.name}")

    def open_screen(self, path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        self.screen_calls.append(path)
        return _InspectScreen(path, pal)


def _make_plugin_registry(plugin: _TrackingPlugin) -> PluginRegistry:
    loaded = LoadedPlugin(
        id=plugin.id,
        label=plugin.label,
        api_version=PLUGIN_API_VERSION,
        extensions=tuple(plugin.extensions),
        entry_point=f"test.{plugin.id}:Plugin",
        plugin=plugin,
    )
    return PluginRegistry(plugins=(loaded,), diagnostics=(), disabled=False)


def _make_zip(path: Path, members: Mapping[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def _make_app(
    tmp_path: Path,
    initial_path: Path | None = None,
    *,
    empty: bool = False,
    no_plugins: bool = True,
    plugin_registry: PluginRegistry | None = None,
    layout_mode: str | None = None,
) -> FolioApp:
    bm_file = tmp_path / "bookmarks.json"
    return FolioApp(
        initial_path=initial_path,
        empty=empty,
        bookmarks_path=bm_file,
        no_plugins=no_plugins,
        plugin_registry=plugin_registry,
        fs_watch_enabled=False,
        layout_mode=layout_mode,
    )


async def _wait_scan(app: FolioApp, pilot: Any) -> None:
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()
    await pilot.pause()


async def _focus_and_toggle_tree_folder(
    app: FolioApp,
    pilot: Any,
    folder_path: Path,
    *,
    expand: bool,
) -> None:
    tree = app.query_one("#tree", FolioTree)
    tree.focus()
    await pilot.pause()
    want = norm_key(str(folder_path))
    idx = next((i for i, (e, _, _) in enumerate(tree.rows) if e.uid == want), None)
    assert idx is not None, f"Folder {folder_path} not visible in tree.rows: {[e.path for e, _, _ in tree.rows]}"
    tree.cursor = idx
    await pilot.pause()
    await pilot.press("right" if expand else "left")
    await pilot.pause()


def _tree_row_names(app: FolioApp) -> list[str]:
    return [e.name for e, _, _ in app.query_one("#tree", FolioTree).rows]


def _styles_for_substring(text: Text, needle: str) -> list[str]:
    """Return every Rich span style overlapping `needle` inside `text`."""
    idx = text.plain.find(needle)
    assert idx >= 0, f"{needle!r} not found in rendered text: {text.plain!r}"
    end = idx + len(needle)
    styles: list[str] = []
    for sp in text.spans:
        if sp.start < end and sp.end > idx:
            styles.append(str(sp.style))
    return styles


# ===========================================================================
# R-CLD-010: Cloud-safe file preview and non-hydrating placeholder guard
# ===========================================================================


def test_r_exp_001_unhydrated_cloud_zero_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: unhydrated cloud files return kind='cloud' with 0 open() calls; invalid paths & is_link fail cleanly."""
    target = tmp_path / "cloud_report.txt"
    target.write_text("SHOULD NEVER BE OPENED\n", encoding="utf-8")
    target_str = str(target)

    open_calls: list[str] = []
    real_open = builtins.open

    def _forbid_target_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and _same_path(file, target_str):
            open_calls.append(os.fspath(file))
            raise AssertionError("Unhydrated cloud placeholder must never be opened")
        return real_open(file, *args, **kwargs)

    def _forbid_islink(p: Any) -> bool:
        raise AssertionError(f"Unguarded os.path.islink called on {p!r}")

    monkeypatch.setattr(builtins, "open", _forbid_target_open)
    monkeypatch.setattr(os.path, "islink", _forbid_islink)

    real_lstat = os.lstat
    for flag in (
        FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        FILE_ATTRIBUTE_RECALL_ON_OPEN,
        FILE_ATTRIBUTE_OFFLINE,
    ):
        st = _cloud_file_stat(size=4096, unhydrated_flag=flag)
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, target_str) else real_lstat(p, *a, **kw),
        )
        pv = read_file_preview(target)
        assert pv.kind == "cloud"
        assert pv.encoding == "Cloud"
        note_const = getattr(preview_mod, "CLOUD_ONLY_PREVIEW_NOTE", None)
        assert note_const == _EXPECTED_CLOUD_NOTE
        assert pv.note == note_const
        assert open_calls == []

    # is_link=True returns kind="link" with 0 lstat/open calls
    monkeypatch.setattr(os, "lstat", lambda p, *a, **kw: (_ for _ in ()).throw(AssertionError("lstat called on is_link=True")))
    pv_link = read_file_preview(target, is_link=True)
    assert pv_link.kind == "link"

    # Invalid inputs (empty, whitespace, NUL) return kind="error" with 0 lstat/open calls
    for bad in ("", "   ", f"{target_str}\x00bad"):
        pv_bad = read_file_preview(bad)
        assert pv_bad.kind == "error"
    assert open_calls == []


def test_r_exp_001_zero_byte_unhydrated_cloud_not_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: 0-byte unhydrated cloud file returns kind='cloud' (not 'empty') with 0 opens; real empty local file stays 'empty'."""
    cloud_zero = tmp_path / "placeholder_zero.docx"
    cloud_zero.write_bytes(b"")
    cloud_str = str(cloud_zero)

    local_zero = tmp_path / "real_empty.txt"
    local_zero.write_bytes(b"")

    open_calls: list[str] = []
    real_open = builtins.open
    real_lstat = os.lstat

    def _spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and _same_path(file, cloud_str):
            open_calls.append(os.fspath(file))
        return real_open(file, *args, **kwargs)

    st_zero_cloud = _cloud_file_stat(size=0, unhydrated_flag=FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
    monkeypatch.setattr(builtins, "open", _spy_open)
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: st_zero_cloud if _same_path(p, cloud_str) else real_lstat(p, *a, **kw),
    )

    pv_cloud = read_file_preview(cloud_zero)
    assert pv_cloud.kind == "cloud"
    assert pv_cloud.encoding == "Cloud"
    note_const = getattr(preview_mod, "CLOUD_ONLY_PREVIEW_NOTE", None)
    assert note_const == _EXPECTED_CLOUD_NOTE
    assert pv_cloud.note == note_const
    assert open_calls == []

    pv_local = read_file_preview(local_zero)
    assert pv_local.kind == "empty"


def test_r_exp_001_hydrated_cloud_file_previewed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: hydrated cloud regular files (0x9000601A and 0x80000021) preview as text without unguarded os.path.islink."""
    doc = tmp_path / "hydrated_notes.txt"
    doc.write_text("Line 1: hydrated SharePoint content\nLine 2: ready\n", encoding="utf-8")
    doc_str = str(doc)
    real_size = doc.stat().st_size
    real_lstat = os.lstat

    # Simulate broken Windows Python where os.path.islink misclassifies reparse points or must not be called
    islink_calls: list[str] = []

    def _trap_islink(p: Any) -> bool:
        islink_calls.append(os.fspath(p))
        return True

    monkeypatch.setattr(os.path, "islink", _trap_islink)

    for tag in (_CLOUD_TAG, IO_REPARSE_TAG_ONEDRIVE, IO_REPARSE_TAG_CLOUD_BASE):
        st = _cloud_file_stat(size=real_size, tag=tag, unhydrated_flag=0)
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, doc_str) else real_lstat(p, *a, **kw),
        )
        pv = read_file_preview(doc)
        assert pv.kind == "text"
        assert any("hydrated SharePoint content" in ln for ln in pv.head_lines)
        assert islink_calls == [], "read_file_preview must not call unguarded os.path.islink"


def test_r_exp_001_zip_reuses_opened_handle_no_second_open(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: ZIP preview reuses the already-opened binary file handle with 0 second path opens."""
    zp = _make_zip(
        tmp_path / "bundle.zip",
        {
            "alpha.txt": b"hello zip world\n",
            "nested/beta.bin": b"\x00\x01\x02\x03" * 8,
        },
    )
    zp_str = str(zp)

    open_paths: list[str] = []
    zip_sources: list[tuple[Any, int | None]] = []
    real_open = builtins.open
    real_io_open = io.open
    real_zipfile = zipfile.ZipFile

    def _spy_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and _same_path(file, zp_str):
            open_paths.append(os.fspath(file))
        return real_open(file, *args, **kwargs)

    def _spy_io_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and _same_path(file, zp_str):
            open_paths.append(os.fspath(file))
        return real_io_open(file, *args, **kwargs)

    def _spy_zipfile(file: Any, *args: Any, **kwargs: Any) -> zipfile.ZipFile:
        pos = file.tell() if hasattr(file, "tell") else None
        zip_sources.append((file, pos))
        return real_zipfile(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _spy_open)
    monkeypatch.setattr(io, "open", _spy_io_open)
    monkeypatch.setattr(zipfile, "ZipFile", _spy_zipfile)

    pv = read_file_preview(zp)
    assert pv.kind == "text"
    assert pv.encoding == "ZIP"
    joined = "\n".join(pv.head_lines)
    assert "alpha.txt" in joined
    assert "nested/beta.bin" in joined

    # Exactly 1 open on the path, and ZipFile received the already-open file object at offset 0
    assert len(open_paths) == 1, f"Expected 1 path open, got {len(open_paths)}: {open_paths}"
    assert len(zip_sources) == 1
    src_obj, pos_before_zip = zip_sources[0]
    assert not isinstance(src_obj, (str, os.PathLike)), (
        f"ZipFile must receive already-open handle, got path {src_obj!r}"
    )
    assert hasattr(src_obj, "read") and hasattr(src_obj, "seek")
    assert pos_before_zip == 0

    # Direct _read_zip_preview(fh, size) also works on an open BinaryIO handle
    with real_open(zp, "rb") as fh:
        direct_pv = _read_zip_preview(fh, zp.stat().st_size)
    assert direct_pv.kind == "text"
    assert direct_pv.encoding == "ZIP"
    assert any("alpha.txt" in ln for ln in direct_pv.head_lines)


def test_r_exp_001_junction_and_untagged_reparse_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: junctions, symlinks, AppExecLink, and untagged 0x0400 reparse points return kind='link' with 0 opens."""
    target = tmp_path / "reparse_entry.txt"
    target.write_text("MUST NOT READ\n", encoding="utf-8")
    target_str = str(target)

    open_calls: list[str] = []
    real_open = builtins.open
    real_lstat = os.lstat

    def _forbid_open(file: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and _same_path(file, target_str):
            open_calls.append(os.fspath(file))
            raise AssertionError("Link/reparse entry must never be opened")
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _forbid_open)
    # Even when os.path.islink returns False (as on Windows NTFS junctions / untagged reparse)
    monkeypatch.setattr(os.path, "islink", lambda _p: False)

    blocked_stats = (
        _make_stat(mode=stat.S_IFLNK | 0o777, size=10, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFREG | 0o644, size=10, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_MOUNT_POINT),
        _make_stat(mode=stat.S_IFREG | 0o644, size=10, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_SYMLINK),
        _make_stat(mode=stat.S_IFREG | 0o644, size=10, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=_APPEXECLINK_TAG),
        _untagged_reparse_stat(is_dir=False, size=10),
    )
    for st in blocked_stats:
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, target_str) else real_lstat(p, *a, **kw),
        )
        pv = read_file_preview(target)
        assert pv.kind == "link", f"Expected kind='link' for stat {st}, got {pv}"
    assert open_calls == []


def test_r_exp_001_extended_lstat_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: extended-length local drive lstat retries once via unprefixed path; UNC/reserved paths never retry."""
    ext_path = r"\\?\C:\Users\op\SP\doc.txt"
    plain_path = r"C:\Users\op\SP\doc.txt"
    payload = b"recovered via unprefixed lstat\n"
    hydrated_st = _cloud_file_stat(size=len(payload), unhydrated_flag=0)

    monkeypatch.setattr(preview_mod, "native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))
    if hasattr(preview_mod, "to_native_path"):
        monkeypatch.setattr(preview_mod, "to_native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))

    lstat_calls: list[str] = []
    open_calls: list[str] = []
    real_lstat = os.lstat
    real_open = builtins.open

    def _fake_lstat(p: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(p)
        if s in (ext_path, plain_path):
            lstat_calls.append(s)
            if s == ext_path:
                raise OSError(errno.EINVAL, "provider rejects extended prefix")
            return hydrated_st
        return real_lstat(p, *a, **kw)

    def _fake_open(file: Any, *a: Any, **kw: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_path, plain_path):
            open_calls.append(os.fspath(file))
            return io.BytesIO(payload)
        return real_open(file, *a, **kw)

    monkeypatch.setattr(os, "lstat", _fake_lstat)
    monkeypatch.setattr(builtins, "open", _fake_open)

    pv = read_file_preview(plain_path)
    assert pv.kind == "text"
    assert any("recovered via unprefixed lstat" in ln for ln in pv.head_lines)
    assert lstat_calls == [ext_path, plain_path]
    assert open_calls == [plain_path]

    # Guarded negatives: UNC and reserved device names must NOT retry lstat
    for guarded_ext in (r"\\?\UNC\srv\sh\doc.txt", r"\\?\C:\dir\CON"):
        attempts: list[str] = []
        monkeypatch.setattr(preview_mod, "native_path", lambda p, _g=guarded_ext, **kw: _g)
        if hasattr(preview_mod, "to_native_path"):
            monkeypatch.setattr(preview_mod, "to_native_path", lambda p, _g=guarded_ext, **kw: _g)

        def _fail_lstat(p: Any, *a: Any, _att=attempts, **kw: Any) -> Any:
            _att.append(os.fspath(p))
            raise OSError(errno.EINVAL, "bad path")

        monkeypatch.setattr(os, "lstat", _fail_lstat)
        pv_guarded = read_file_preview(guarded_ext)
        assert pv_guarded.kind == "error"
        assert attempts == [guarded_ext], f"Guarded path {guarded_ext} must not retry: {attempts}"


def test_r_exp_001_extended_open_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: extended-length local drive open retries once on non-denied OSError and never retries denied errors."""
    ext_path = r"\\?\C:\Users\op\SP\doc.txt"
    plain_path = r"C:\Users\op\SP\doc.txt"
    payload = b"recovered via unprefixed open\n"
    hydrated_st = _cloud_file_stat(size=len(payload), unhydrated_flag=0)

    monkeypatch.setattr(preview_mod, "native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))
    if hasattr(preview_mod, "to_native_path"):
        monkeypatch.setattr(preview_mod, "to_native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))

    real_lstat = os.lstat
    real_open = builtins.open
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: hydrated_st if os.fspath(p) == ext_path else real_lstat(p, *a, **kw),
    )

    open_calls: list[str] = []

    def _retry_open(file: Any, *a: Any, **kw: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_path, plain_path):
            s = os.fspath(file)
            open_calls.append(s)
            if s == ext_path:
                raise OSError(errno.ENOENT, "provider open quirk")
            return io.BytesIO(payload)
        return real_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", _retry_open)
    pv = read_file_preview(plain_path)
    assert pv.kind == "text"
    assert any("recovered via unprefixed open" in ln for ln in pv.head_lines)
    assert open_calls == [ext_path, plain_path]

    # Denied winerror on open must NOT retry and must classify as Access denied
    denied_open_calls: list[str] = []

    def _denied_open(file: Any, *a: Any, **kw: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_path, plain_path):
            denied_open_calls.append(os.fspath(file))
            raise _WinOSError(5, "Access is denied")
        return real_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", _denied_open)
    pv_denied = read_file_preview(plain_path)
    assert pv_denied.kind == "error"
    assert "access denied" in pv_denied.note.lower()
    assert denied_open_calls == [ext_path]


def test_r_exp_001_denied_winerror_no_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: denied winerrors {5, 65, 1314, 1326} on lstat do not retry and classify as 'Access denied'."""
    ext_path = r"\\?\C:\Users\op\SP\secret.txt"
    plain_path = r"C:\Users\op\SP\secret.txt"

    monkeypatch.setattr(preview_mod, "native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))
    if hasattr(preview_mod, "to_native_path"):
        monkeypatch.setattr(preview_mod, "to_native_path", lambda p, **kw: ext_path if str(p) == plain_path else str(p))

    real_open = builtins.open
    open_calls: list[str] = []

    def _forbid_open(file: Any, *a: Any, **kw: Any) -> Any:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_path, plain_path):
            open_calls.append(os.fspath(file))
        return real_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", _forbid_open)

    for code in _DENIED_WINERRORS:
        attempts: list[str] = []

        def _denied_lstat(p: Any, *a: Any, _c=code, _att=attempts, **kw: Any) -> Any:
            _att.append(os.fspath(p))
            raise _WinOSError(_c, f"denied winerror {_c}")

        monkeypatch.setattr(os, "lstat", _denied_lstat)
        pv = read_file_preview(plain_path)
        assert pv.kind == "error"
        assert "access denied" in pv.note.lower(), f"winerror {code} must report Access denied, got {pv.note!r}"
        assert attempts == [ext_path], f"winerror {code} must not retry lstat: {attempts}"
    assert open_calls == []


@pytest.mark.asyncio
async def test_r_exp_001_cloud_preview_not_cached_workbench_and_explorer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-010: cloud previews are never stored in _preview_cache in Workbench or Explorer; hydrated text previews cache."""
    note_const = getattr(preview_mod, "CLOUD_ONLY_PREVIEW_NOTE", _EXPECTED_CLOUD_NOTE)

    proj = tmp_path / "SP_MIRROR"
    proj.mkdir()
    sample = proj / "firmware.s19"
    sample.write_text("S0030000FC\n", encoding="utf-8")
    sample_str = str(sample)

    plugin = _TrackingPlugin(plugin_id="s19", extensions=(".s19",))
    reg = _make_plugin_registry(plugin)

    app = _make_app(tmp_path, initial_path=proj, no_plugins=False, plugin_registry=reg, layout_mode="big")
    async with app.run_test(size=(160, 42), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        app._preview_cache.clear()

        # Phase 1 (Workbench): unhydrated cloud -> returned, NOT cached
        hydrated = {"flag": False}
        cloud_pv = FilePreview(kind="cloud", encoding="Cloud", note=note_const)
        text_pv = FilePreview(kind="text", encoding="UTF-8", head_lines=("   1  S0030000FC",), note="UTF-8 · 11 B")

        def _fake_read_preview(path: Any, **_kw: Any) -> FilePreview:
            if str(path) == sample_str:
                return text_pv if hydrated["flag"] else cloud_pv
            return read_file_preview(path, **_kw)

        monkeypatch.setattr(app_mod, "read_file_preview", _fake_read_preview)

        pv1 = app._preview_for_path(sample_str, 1700000000.0, 11)
        assert pv1.kind == "cloud"
        assert not any(k[0] == sample_str for k in app._preview_cache), (
            "Workbench _preview_for_path must not cache cloud placeholder previews"
        )

        # File hydrates immediately -> next call sees hydrated text preview AND caches it
        hydrated["flag"] = True
        pv2 = app._preview_for_path(sample_str, 1700000000.0, 11)
        assert pv2.kind == "text"
        assert any(k[0] == sample_str for k in app._preview_cache)

        # Phase 2 (Explorer): unhydrated cloud -> worker returns cloud preview, 0 plugin calls, 0 cache writes
        app._preview_cache.clear()
        hydrated["flag"] = False
        plugin.match_calls.clear()
        plugin.dossier_calls.clear()
        plugin.screen_calls.clear()

        unhydrated_st = _cloud_file_stat(size=11, unhydrated_flag=FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
        real_lstat = os.lstat
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, **kw: unhydrated_st if _same_path(p, sample_str) else real_lstat(p, *a, **kw),
        )

        await pilot.press("f")
        await _wait_scan(app, pilot)
        assert app.view_mode == "explorer"
        assert app.is_big_screen

        gen = app._explorer_preview_gen + 1
        app._explorer_preview_gen = gen
        app._spawn_explorer_preview_worker(gen, sample_str, False, 1700000000.0, 11, False)
        await _wait_scan(app, pilot)

        assert not any(k[0] == sample_str for k in app._preview_cache), (
            "Explorer preview worker must not cache cloud placeholder previews"
        )
        assert plugin.match_calls == []
        assert plugin.dossier_calls == []
        assert plugin.screen_calls == []


# ===========================================================================
# R-CLD-011: Non-alert cloud placeholder rendering in Dossier
# ===========================================================================


def test_r_exp_002_cloud_note_rendered() -> None:
    """R-CLD-011: DossierInspector._append_preview_body renders cloud note cleanly without HEAD PREVIEW or error banners."""
    note_const = getattr(preview_mod, "CLOUD_ONLY_PREVIEW_NOTE", _EXPECTED_CLOUD_NOTE)

    inspector = DossierInspector()
    out = Text()
    pal = PALETTES["corgi"].tokens
    pv = FilePreview(kind="cloud", encoding="Cloud", note=note_const)

    inspector._append_preview_body(out, pv, 64, pal, False)

    assert note_const in out.plain
    assert "HEAD PREVIEW" not in out.plain
    assert "ZIP ARCHIVE MANIFEST" not in out.plain
    assert "Unavailable" not in out.plain


def test_r_exp_002_cloud_uses_non_alert_source_style() -> None:
    """R-CLD-011: cloud preview note is styled with pal['source'] and never pal['alert'] or pal['warn'] across all palettes."""
    note_const = getattr(preview_mod, "CLOUD_ONLY_PREVIEW_NOTE", _EXPECTED_CLOUD_NOTE)

    inspector = DossierInspector()
    pv = FilePreview(kind="cloud", encoding="Cloud", note=note_const)

    for pal_name, palette in PALETTES.items():
        pal = palette.tokens
        out = Text()
        inspector._append_preview_body(out, pv, 64, pal, False)
        styles = _styles_for_substring(out, note_const)
        assert styles, f"No style span found on cloud note for palette {pal_name}"
        assert any(pal["source"] in st for st in styles), (
            f"Palette {pal_name}: expected source color {pal['source']} in {styles}"
        )
        assert all(pal["alert"] not in st for st in styles), (
            f"Palette {pal_name}: cloud preview must not use alert color {pal['alert']}: {styles}"
        )
        assert all(pal["warn"] not in st for st in styles), (
            f"Palette {pal_name}: cloud preview must not use warn color {pal['warn']}: {styles}"
        )


def test_r_exp_002_error_and_encrypted_still_use_alert_style() -> None:
    """R-CLD-011: error and encrypted previews keep pal['alert'], link keeps pal['warn'], empty keeps pal['dim']."""
    inspector = DossierInspector()
    pal = PALETTES["corgi"].tokens

    for kind, enc, note, expected_token in (
        ("error", "—", "Unavailable: disk offline", "alert"),
        ("encrypted", "PDF", "Encrypted PDF · password required", "alert"),
        ("link", "—", "Symbolic link / reparse point · not followed", "warn"),
        ("empty", "UTF-8", "Empty file (0 bytes)", "dim"),
    ):
        out = Text()
        inspector._append_preview_body(out, FilePreview(kind=kind, encoding=enc, note=note), 64, pal, False)
        styles = _styles_for_substring(out, note)
        assert any(pal[expected_token] in st for st in styles), (
            f"kind={kind}: expected {expected_token}={pal[expected_token]} in {styles}"
        )
        if expected_token == "alert":
            assert all(pal["source"] not in st for st in styles)


# ===========================================================================
# R-CLD-012: Cloud-safe archive and transfer link containment
# ===========================================================================


def test_r_exp_003_zip_member_cloud_dir_allowed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: _is_safe_zip_member allows existing subdirs with Microsoft cloud reparse tags."""
    dest = tmp_path / "extract_root"
    sub = dest / "synced_sub"
    sub.mkdir(parents=True)
    sub_resolved = str(sub.resolve())
    real_safe_stat = fileops_mod.safe_stat

    for tag in (_CLOUD_TAG, IO_REPARSE_TAG_ONEDRIVE, IO_REPARSE_TAG_CLOUD_BASE):
        st = _cloud_dir_stat(tag=tag)

        def _fake_safe_stat(p: Any, *, follow_symlinks: bool = False, _st=st) -> Any:
            if str(Path(p)) == sub_resolved:
                return _st
            return real_safe_stat(p, follow_symlinks=follow_symlinks)

        monkeypatch.setattr(fileops_mod, "safe_stat", _fake_safe_stat)
        ok, candidate = _is_safe_zip_member(dest, "synced_sub/payload.txt")
        assert ok is True, f"Cloud tag {hex(tag)} must be permitted in _is_safe_zip_member"
        assert candidate == (dest / "synced_sub" / "payload.txt").resolve()


def test_r_exp_003_zip_member_junction_untagged_symlink_dotdot_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: _is_safe_zip_member rejects junctions, untagged 0x0400, AppExecLink, malformed stat, symlinks, and traversal."""
    dest = tmp_path / "extract_root"
    sub = dest / "sub"
    sub.mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    sym = dest / "sym_escape"
    sym.symlink_to(outside)

    # Real symlink & traversal / absolute / NUL checks
    for bad_member in (
        "sym_escape/pwn.txt",
        "../outside/pwn.txt",
        "sub/../../outside/pwn.txt",
        "/etc/passwd",
        "C:/Windows/win.ini",
        "sub/bad\x00name.txt",
        "",
    ):
        ok, _ = _is_safe_zip_member(dest, bad_member)
        assert ok is False, f"Expected unsafe member {bad_member!r} to be rejected"

    sub_resolved = str(sub.resolve())
    real_safe_stat = fileops_mod.safe_stat
    bad_stats = (
        _junction_dir_stat(),
        _untagged_reparse_stat(is_dir=True),
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=_APPEXECLINK_TAG),
        _make_stat(mode=-1, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_SYMLINK),
    )
    for st in bad_stats:
        monkeypatch.setattr(
            fileops_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=st: _st if str(Path(p)) == sub_resolved else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        ok, _ = _is_safe_zip_member(dest, "sub/file.txt")
        assert ok is False, f"Expected bad stat {st} to be rejected by _is_safe_zip_member"


def test_r_exp_003_plan_extract_cloud_dest_allowed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_extract permits cloud-tagged destination directory and cloud-tagged member subdirectory."""
    dest = tmp_path / "sp_dest"
    (dest / "sub").mkdir(parents=True)
    arch = _make_zip(tmp_path / "pkg.zip", {"sub/hello.txt": b"cloud extract ok\n"})

    dest_str = str(dest)
    sub_resolved = str((dest / "sub").resolve())
    real_lstat = os.lstat
    real_safe_stat = fileops_mod.safe_stat
    cloud_st = _cloud_dir_stat(_CLOUD_TAG)

    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: cloud_st if _same_path(p, dest_str) else real_lstat(p, *a, **kw),
    )
    monkeypatch.setattr(
        fileops_mod,
        "safe_stat",
        lambda p, *, follow_symlinks=False: cloud_st if str(Path(p)) == sub_resolved else real_safe_stat(p, follow_symlinks=follow_symlinks),
    )

    plan = plan_extract(str(arch), str(dest))
    assert plan.destination_error == ""
    assert plan.archive_error == ""
    assert plan.unsafe_entries == ()
    assert plan.entry_count == 1
    assert plan.can_commit is True


def test_r_exp_003_plan_extract_junction_and_untagged_dest_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_extract rejects NTFS junction and untagged 0x0400 destination directories."""
    dest = tmp_path / "junc_dest"
    dest.mkdir()
    arch = _make_zip(tmp_path / "pkg.zip", {"hello.txt": b"abc"})

    dest_str = str(dest)
    real_lstat = os.lstat

    for bad_st in (_junction_dir_stat(), _untagged_reparse_stat(is_dir=True)):
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=bad_st, **kw: _st if _same_path(p, dest_str) else real_lstat(p, *a, **kw),
        )
        plan = plan_extract(str(arch), str(dest))
        assert plan.destination_error, f"Expected destination_error for {bad_st}, got {plan}"
        assert plan.can_commit is False


def test_r_exp_003_plan_extract_extended_fallback_and_denied_no_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_extract retries local extended prefix once for dest lstat and archive open; preserves ENOENT and never retries denied."""
    dest = tmp_path / "dest"
    dest.mkdir()
    arch = _make_zip(tmp_path / "pack.zip", {"doc.txt": b"fallback extract ok"})
    missing_dest = tmp_path / "will_create_me"

    ext_dest = r"\\?\C:\SP\dest"
    plain_dest = r"C:\SP\dest"
    ext_arch = r"\\?\C:\SP\pack.zip"
    plain_arch = r"C:\SP\pack.zip"
    ext_missing = r"\\?\C:\SP\will_create_me"

    real_to_native = fileops_mod.to_native_path
    real_lstat = os.lstat
    real_stat = os.stat
    real_zipfile = zipfile.ZipFile

    def _fake_to_native(p: Any, **kw: Any) -> str:
        s = str(p)
        if s == str(dest):
            return ext_dest
        if s == str(arch):
            return ext_arch
        if s == str(missing_dest):
            return ext_missing
        return real_to_native(p, **kw)

    monkeypatch.setattr(fileops_mod, "to_native_path", _fake_to_native)
    monkeypatch.setattr(
        os,
        "stat",
        lambda p, *a, **kw: real_stat(arch) if os.fspath(p) in (ext_arch, plain_arch) else real_stat(p, *a, **kw),
    )

    # Case 1: non-denied OSError on extended dest lstat AND extended archive open -> both retry once and succeed
    lstat_calls: list[str] = []
    zip_calls: list[str] = []

    def _fallback_lstat(p: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(p)
        if s in (ext_dest, plain_dest):
            lstat_calls.append(s)
            if s == ext_dest:
                raise OSError(errno.EINVAL, "provider lstat quirk")
            return _cloud_dir_stat(_CLOUD_TAG)
        if s == ext_missing:
            lstat_calls.append(s)
            raise FileNotFoundError(errno.ENOENT, "not found")
        return real_lstat(p, *a, **kw)

    def _fallback_zip(file: Any, *a: Any, **kw: Any) -> zipfile.ZipFile:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_arch, plain_arch):
            s = os.fspath(file)
            zip_calls.append(s)
            if s == ext_arch:
                raise OSError(errno.EINVAL, "provider open quirk")
            return real_zipfile(arch, *a, **kw)
        return real_zipfile(file, *a, **kw)

    monkeypatch.setattr(os, "lstat", _fallback_lstat)
    monkeypatch.setattr(zipfile, "ZipFile", _fallback_zip)

    plan = plan_extract(str(arch), str(dest))
    assert plan.destination_error == ""
    assert plan.archive_error == ""
    assert plan.can_commit is True
    assert lstat_calls == [ext_dest, plain_dest]
    assert zip_calls == [ext_arch, plain_arch]

    # Case 2: FileNotFoundError preserves will_create_dir=True without retrying dest lstat
    lstat_calls.clear()
    zip_calls.clear()
    plan_create = plan_extract(str(arch), str(missing_dest))
    assert plan_create.destination_error == ""
    assert plan_create.will_create_dir is True
    assert plan_create.can_commit is True
    assert lstat_calls == [ext_missing]

    # Case 3: Denied winerror 5 on dest lstat must NOT retry
    denied_calls: list[str] = []

    def _denied_lstat(p: Any, *a: Any, **kw: Any) -> Any:
        s = os.fspath(p)
        if s in (ext_dest, plain_dest):
            denied_calls.append(s)
            raise _WinOSError(5, "Access is denied")
        return real_lstat(p, *a, **kw)

    monkeypatch.setattr(os, "lstat", _denied_lstat)
    plan_denied = plan_extract(str(arch), str(dest))
    assert plan_denied.destination_error
    assert plan_denied.can_commit is False
    assert denied_calls == [ext_dest]


def test_r_exp_003_plan_transfer_cloud_source_and_dest_allowed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_transfer (COPY/MOVE) and plan_zip allow Microsoft cloud-tagged sources and destinations."""
    src_dir = tmp_path / "cloud_src"
    src_dir.mkdir()
    (src_dir / "item.txt").write_text("payload\n", encoding="utf-8")
    dest_dir = tmp_path / "cloud_dest"
    dest_dir.mkdir()

    src_str = str(src_dir)
    dest_str = str(dest_dir)
    real_safe_stat = fileops_mod.safe_stat

    def _cloud_safe_stat(p: Any, *, follow_symlinks: bool = False) -> Any:
        s = str(Path(p))
        if s == src_str:
            return _cloud_dir_stat(IO_REPARSE_TAG_ONEDRIVE)
        if s == dest_str:
            return _cloud_dir_stat(_CLOUD_TAG)
        return real_safe_stat(p, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(fileops_mod, "safe_stat", _cloud_safe_stat)

    for verb in ("COPY", "MOVE"):
        plan = plan_transfer(verb, [src_str], dest_str)
        assert plan.destination_error == ""
        assert plan.blocked_count == 0
        assert plan.can_commit is True

    zplan = plan_zip([src_str], dest_str, "bundle.zip")
    assert zplan.destination_error == ""
    assert zplan.blocked_reason == ""
    assert zplan.can_commit is True


def test_r_exp_003_plan_transfer_junction_and_untagged_source_and_dest_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_transfer blocks NTFS junction and untagged 0x0400 destinations and non-symlink link-reparse sources."""
    src_dir = tmp_path / "src_folder"
    src_dir.mkdir()
    (src_dir / "f.txt").write_text("data", encoding="utf-8")
    dest_dir = tmp_path / "dest_folder"
    dest_dir.mkdir()

    src_str = str(src_dir)
    dest_str = str(dest_dir)
    real_safe_stat = fileops_mod.safe_stat

    # Blocked destination (junction and untagged reparse)
    for bad_st in (_junction_dir_stat(), _untagged_reparse_stat(is_dir=True)):
        monkeypatch.setattr(
            fileops_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=bad_st: _st if str(Path(p)) == dest_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        plan = plan_transfer("COPY", [src_str], dest_str)
        assert plan.destination_error, f"Junction/untagged dest must be rejected: {bad_st}"
        assert plan.can_commit is False

    # Blocked source (NTFS junction and untagged 0x0400 directory)
    for bad_st in (_junction_dir_stat(), _untagged_reparse_stat(is_dir=True)):
        monkeypatch.setattr(
            fileops_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=bad_st: _st if str(Path(p)) == src_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        plan = plan_transfer("COPY", [src_str], dest_str)
        assert plan.blocked_count == 1, f"Junction/untagged source must be blocked: {plan}"
        assert plan.items[0].blocked_reason
        assert plan.can_commit is False


def test_r_exp_003_plan_zip_junction_and_untagged_source_and_dest_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: plan_zip blocks NTFS junction and untagged 0x0400 destinations and sources."""
    src_dir = tmp_path / "src_folder"
    src_dir.mkdir()
    (src_dir / "f.txt").write_text("data", encoding="utf-8")
    dest_dir = tmp_path / "dest_folder"
    dest_dir.mkdir()

    src_str = str(src_dir)
    dest_str = str(dest_dir)
    real_safe_stat = fileops_mod.safe_stat

    for bad_st in (_junction_dir_stat(), _untagged_reparse_stat(is_dir=True)):
        monkeypatch.setattr(
            fileops_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=bad_st: _st if str(Path(p)) == dest_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        zplan = plan_zip([src_str], dest_str, "out.zip")
        assert zplan.destination_error
        assert zplan.can_commit is False

    for bad_st in (_junction_dir_stat(), _untagged_reparse_stat(is_dir=True)):
        monkeypatch.setattr(
            fileops_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=bad_st: _st if str(Path(p)) == src_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        zplan = plan_zip([src_str], dest_str, "out.zip")
        assert zplan.blocked_reason, f"Junction/untagged zip source must be blocked: {zplan}"
        assert zplan.can_commit is False


def test_r_exp_003_execute_extract_extended_archive_fallback_and_cloud_dest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-012: execute_extract retries extended-length local archive open once, extracts into cloud dirs, and does not retry denied."""
    dest = tmp_path / "cloud_out"
    sub = dest / "synced"
    sub.mkdir(parents=True)
    real_zip = _make_zip(tmp_path / "real.zip", {"synced/hello.txt": b"extracted ok!"})

    ext_arch = r"\\?\C:\SP\real.zip"
    plain_arch = r"C:\SP\real.zip"
    sub_resolved = str(sub.resolve())

    real_zipfile = zipfile.ZipFile
    real_safe_stat = fileops_mod.safe_stat
    zip_attempts: list[str] = []

    def _fallback_zip(file: Any, *a: Any, **kw: Any) -> zipfile.ZipFile:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_arch, plain_arch):
            s = os.fspath(file)
            zip_attempts.append(s)
            if s == ext_arch:
                raise OSError(errno.EINVAL, "extended open quirk")
            return real_zipfile(real_zip, *a, **kw)
        return real_zipfile(file, *a, **kw)

    monkeypatch.setattr(zipfile, "ZipFile", _fallback_zip)
    monkeypatch.setattr(
        fileops_mod,
        "safe_stat",
        lambda p, *, follow_symlinks=False: _cloud_dir_stat(_CLOUD_TAG) if str(Path(p)) == sub_resolved else real_safe_stat(p, follow_symlinks=follow_symlinks),
    )

    plan = ExtractPlan(
        archive_path=ext_arch,
        destination_dir=str(dest),
        policy="overwrite",
        entry_count=1,
        total_uncompressed=13,
        encrypted_count=0,
        unsafe_entries=(),
        free_bytes=1024 * 1024,
    )
    outcome = execute_extract(plan)
    assert outcome.failed == ()
    assert len(outcome.extracted) == 1
    assert (sub / "hello.txt").read_bytes() == b"extracted ok!"
    assert zip_attempts == [ext_arch, plain_arch]

    # Denied winerror 5 must NOT retry
    denied_attempts: list[str] = []

    def _denied_zip(file: Any, *a: Any, **kw: Any) -> zipfile.ZipFile:
        if isinstance(file, (str, os.PathLike)) and os.fspath(file) in (ext_arch, plain_arch):
            denied_attempts.append(os.fspath(file))
            raise _WinOSError(5, "Access is denied")
        return real_zipfile(file, *a, **kw)

    monkeypatch.setattr(zipfile, "ZipFile", _denied_zip)
    denied_outcome = execute_extract(plan)
    assert len(denied_outcome.failed) == 1
    assert denied_attempts == [ext_arch]


# ===========================================================================
# R-CLD-013: Cloud-safe single-directory refresh, compare-target, and plugin probing
# ===========================================================================


def test_r_exp_004_single_dir_cloud_root_and_child(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _scan_single_dir_metadata traverses cloud-tagged root and emits cloud/OneDrive child dirs as is_dir=True, is_link=False."""
    root_dir = tmp_path / "SP_Root"
    root_dir.mkdir()
    root_str = str(root_dir)

    app = _make_app(tmp_path, empty=True)
    real_safe_stat = app_mod.safe_stat
    real_scandir = os.scandir

    entries = [
        _FakeDirEntry(
            "sp_sub",
            os.path.join(root_str, "sp_sub"),
            is_dir=True,
            stat_result=_cloud_dir_stat(_CLOUD_TAG),
        ),
        _FakeDirEntry(
            "od_sub",
            os.path.join(root_str, "od_sub"),
            is_dir=True,
            stat_result=_cloud_dir_stat(IO_REPARSE_TAG_ONEDRIVE),
        ),
        _FakeDirEntry(
            "readme.txt",
            os.path.join(root_str, "readme.txt"),
            is_dir=False,
            stat_result=_cloud_file_stat(size=256, tag=_CLOUD_TAG, unhydrated_flag=0),
        ),
    ]

    monkeypatch.setattr(
        app_mod,
        "safe_stat",
        lambda p, *, follow_symlinks=False: _cloud_dir_stat(_CLOUD_TAG) if str(p) == root_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
    )
    monkeypatch.setattr(
        os,
        "scandir",
        lambda p: _TrackedScandir(entries) if _same_path(p, root_str) else real_scandir(p),
    )

    meta = app._scan_single_dir_metadata(root_str)
    assert meta is not None
    assert meta.issues == 0
    assert meta.discovered_directories == 3  # root + sp_sub + od_sub
    assert meta.direct_files == 1
    assert meta.direct_bytes == 256

    by_name = {e.name: e for e in meta.entries}
    assert by_name["sp_sub"].is_dir is True and by_name["sp_sub"].is_link is False
    assert by_name["od_sub"].is_dir is True and by_name["od_sub"].is_link is False
    assert by_name["readme.txt"].is_dir is False and by_name["readme.txt"].is_link is False
    assert by_name["readme.txt"].size == 256


def test_r_exp_004_single_dir_extended_open_fallback_and_denied_no_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _scan_single_dir_metadata retries scandir once via unprefixed path, recovers entry stat via safe_stat, never retries denied."""
    plain_dir = r"C:\SP\Proj"
    ext_dir = r"\\?\C:\SP\Proj"
    app = _make_app(tmp_path, empty=True)

    recovered_child_path = os.path.join(plain_dir, "recovered_cloud")
    denied_child_path = os.path.join(plain_dir, "denied_entry")

    entries = [
        _FakeDirEntry(
            "recovered_cloud",
            recovered_child_path,
            is_dir=True,
            stat_error=OSError(errno.EINVAL, "DirEntry stat quirk"),
        ),
        _FakeDirEntry(
            "denied_entry",
            denied_child_path,
            is_dir=True,
            stat_error=_WinOSError(1314, "privilege not held"),
        ),
    ]

    safe_stat_calls: list[str] = []
    real_safe_stat = app_mod.safe_stat

    def _fake_safe_stat(p: Any, *, follow_symlinks: bool = False) -> Any:
        s = str(p)
        if s == plain_dir:
            return _cloud_dir_stat(_CLOUD_TAG)
        if s in (recovered_child_path, denied_child_path):
            safe_stat_calls.append(s)
            if s == recovered_child_path:
                return _cloud_dir_stat(_CLOUD_TAG)
            return None
        return real_safe_stat(p, follow_symlinks=follow_symlinks)

    monkeypatch.setattr(app_mod, "safe_stat", _fake_safe_stat)
    monkeypatch.setattr(
        app_mod,
        "to_native_path",
        lambda p, **kw: ext_dir if str(p) == plain_dir else fs_safe_mod.to_native_path(p, **kw),
    )

    scandir_calls: list[str] = []
    real_scandir = os.scandir

    def _fallback_scandir(p: Any) -> Any:
        s = os.fspath(p)
        if s in (ext_dir, plain_dir):
            scandir_calls.append(s)
            if s == ext_dir:
                raise OSError(errno.EINVAL, "extended scandir quirk")
            return _TrackedScandir(entries)
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", _fallback_scandir)

    meta = app._scan_single_dir_metadata(plain_dir)
    assert meta is not None
    assert scandir_calls == [ext_dir, plain_dir]
    # recovered_cloud recovered via safe_stat; denied_entry did NOT trigger safe_stat retry
    assert safe_stat_calls == [recovered_child_path]
    by_name = {e.name: e for e in meta.entries}
    assert by_name["recovered_cloud"].is_dir is True
    assert by_name["recovered_cloud"].is_link is False
    assert by_name["recovered_cloud"].error is None
    assert by_name["denied_entry"].is_dir is False
    assert by_name["denied_entry"].error is not None
    assert "access denied" in by_name["denied_entry"].error.lower()
    assert meta.issues == 1

    # Denied winerror 5 on scandir(ext_dir) must NOT retry plain_dir
    denied_scandir_calls: list[str] = []

    def _denied_scandir(p: Any) -> Any:
        s = os.fspath(p)
        if s in (ext_dir, plain_dir):
            denied_scandir_calls.append(s)
            raise _WinOSError(5, "Access is denied")
        return real_scandir(p)

    monkeypatch.setattr(os, "scandir", _denied_scandir)
    assert app._scan_single_dir_metadata(plain_dir) is None
    assert denied_scandir_calls == [ext_dir]


def test_r_exp_004_single_dir_unrecovered_stat_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _scan_single_dir_metadata fails closed on unrecovered stat, preserves is_link on symlink error, tolerates missing st_size."""
    root_dir = tmp_path / "root"
    root_dir.mkdir()
    root_str = str(root_dir)
    app = _make_app(tmp_path, empty=True)

    unrecovered_dir = os.path.join(root_str, "mystery_dir")
    broken_sym = os.path.join(root_str, "broken_sym")
    sizeless_file = os.path.join(root_str, "no_size.dat")

    entries = [
        _FakeDirEntry(
            "mystery_dir",
            unrecovered_dir,
            is_dir=True,
            stat_error=OSError(errno.EIO, "transient i/o failure"),
        ),
        _FakeDirEntry(
            "broken_sym",
            broken_sym,
            is_dir=False,
            is_symlink=True,
            stat_error=OSError(errno.ENOENT, "dangling"),
        ),
        _FakeDirEntry(
            "no_size.dat",
            sizeless_file,
            is_dir=False,
            stat_result=_make_stat(mode=stat.S_IFREG | 0o644, include_size=False),
        ),
    ]

    real_safe_stat = app_mod.safe_stat

    def _fake_safe_stat(p: Any, *, follow_symlinks: bool = False) -> Any:
        s = str(p)
        if s == root_str:
            return _cloud_dir_stat(_CLOUD_TAG)
        if s in (unrecovered_dir, broken_sym):
            return None
        return real_safe_stat(p, follow_symlinks=follow_symlinks)

    real_scandir = os.scandir
    monkeypatch.setattr(app_mod, "safe_stat", _fake_safe_stat)
    monkeypatch.setattr(
        os,
        "scandir",
        lambda p: _TrackedScandir(entries) if _same_path(p, root_str) else real_scandir(p),
    )

    meta = app._scan_single_dir_metadata(root_str)
    assert meta is not None
    by_name = {e.name: e for e in meta.entries}

    # Unrecovered stat on directory-like entry MUST fail closed (not traversable dir, issue counted)
    assert by_name["mystery_dir"].is_dir is False
    assert by_name["mystery_dir"].error is not None
    # Confirmed symlink preserves is_link=True even when stat fails
    assert by_name["broken_sym"].is_link is True
    assert by_name["broken_sym"].is_dir is False
    assert by_name["broken_sym"].error is not None
    # Missing st_size did not crash direct_bytes accumulation
    assert by_name["no_size.dat"].is_dir is False
    assert by_name["no_size.dat"].size is None
    assert meta.discovered_directories == 1
    assert meta.issues == 2


def test_r_exp_004_single_dir_untagged_and_junction_reparse_link(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _scan_single_dir_metadata refuses junction/untagged/malformed roots and marks junction/untagged children as links."""
    root_dir = tmp_path / "root"
    root_dir.mkdir()
    root_str = str(root_dir)
    app = _make_app(tmp_path, empty=True)
    real_safe_stat = app_mod.safe_stat

    # Unhealthy roots refused cleanly (return None without raising)
    for bad_root_st in (
        _junction_dir_stat(),
        _untagged_reparse_stat(is_dir=True),
        _make_stat(mode=-1, attrs=0, tag=0),
    ):
        monkeypatch.setattr(
            app_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=bad_root_st: _st if str(p) == root_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        assert app._scan_single_dir_metadata(root_str) is None

    # Healthy root with junction, untagged reparse, and is_junction() children
    entries = [
        _FakeDirEntry("junc_tag", os.path.join(root_str, "junc_tag"), is_dir=True, stat_result=_junction_dir_stat()),
        _FakeDirEntry("untagged", os.path.join(root_str, "untagged"), is_dir=True, stat_result=_untagged_reparse_stat(is_dir=True)),
        _FakeDirEntry("py312_junc", os.path.join(root_str, "py312_junc"), is_dir=True, is_junction=True, stat_result=_make_stat(mode=stat.S_IFDIR | 0o755)),
        _FakeDirEntry("bad_mode", os.path.join(root_str, "bad_mode"), is_dir=True, stat_result=_make_stat(mode=-1)),
    ]
    real_scandir = os.scandir
    monkeypatch.setattr(
        app_mod,
        "safe_stat",
        lambda p, *, follow_symlinks=False: _cloud_dir_stat(_CLOUD_TAG) if str(p) == root_str else real_safe_stat(p, follow_symlinks=follow_symlinks),
    )
    monkeypatch.setattr(
        os,
        "scandir",
        lambda p: _TrackedScandir(entries) if _same_path(p, root_str) else real_scandir(p),
    )

    meta = app._scan_single_dir_metadata(root_str)
    assert meta is not None
    assert meta.discovered_directories == 1  # none of the 4 blocked entries counted as traversable dir
    for e in meta.entries:
        assert e.is_dir is False, f"{e.name} must not be traversable dir"
        assert e.is_link is True, f"{e.name} must be classified as link"


def test_r_exp_004_compare_target_cloud_folder_and_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _classify_compare_target returns 'folder' for cloud dirs and 'file' for cloud files."""
    target = str(tmp_path / "cloud_entry")
    real_safe_stat = app_mod.safe_stat

    for tag in (_CLOUD_TAG, IO_REPARSE_TAG_ONEDRIVE, IO_REPARSE_TAG_CLOUD_BASE):
        monkeypatch.setattr(
            app_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _t=tag: _cloud_dir_stat(_t) if str(p) == target else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        assert _classify_compare_target(target) == "folder"

        monkeypatch.setattr(
            app_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _t=tag: _cloud_file_stat(tag=_t) if str(p) == target else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        assert _classify_compare_target(target) == "file"


def test_r_exp_004_compare_target_junction_and_untagged_none(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _classify_compare_target returns None for junctions (with or without 0x0400), symlinks, untagged 0x0400, AppExecLink, and malformed stats."""
    target = str(tmp_path / "bad_target")
    real_safe_stat = app_mod.safe_stat

    rejected_stats = (
        _junction_dir_stat(),
        # Junction tag even without 0x0400 attribute bit set
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs=FILE_ATTRIBUTE_DIRECTORY, tag=IO_REPARSE_TAG_MOUNT_POINT),
        _make_stat(mode=stat.S_IFLNK | 0o777, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_SYMLINK),
        _untagged_reparse_stat(is_dir=True),
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=_APPEXECLINK_TAG),
        _make_stat(mode=-1, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFDIR | 0o755, attrs="corrupt", tag=_CLOUD_TAG),
    )
    for st in rejected_stats:
        monkeypatch.setattr(
            app_mod,
            "safe_stat",
            lambda p, *, follow_symlinks=False, _st=st: _st if str(p) == target else real_safe_stat(p, follow_symlinks=follow_symlinks),
        )
        assert _classify_compare_target(target) is None, f"Expected None for {st}"


def test_r_exp_004_plugin_probe_hydrated_cloud_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _probe_local_regular_file returns 'ok' for hydrated cloud files (with extended-length fallback) and 'remote' for UNC with 0 stats."""
    plain_file = r"C:\SP\fw.s19"
    ext_file = r"\\?\C:\SP\fw.s19"
    unc_file = r"\\fileserver\share\fw.s19"

    # Patch to_native_path in both fs_safe and app_mod so safe_stat exercises extended prefix
    real_fs_to_native = fs_safe_mod.to_native_path
    monkeypatch.setattr(
        fs_safe_mod,
        "to_native_path",
        lambda p, **kw: ext_file if str(p) == plain_file else real_fs_to_native(p, **kw),
    )
    monkeypatch.setattr(
        app_mod,
        "to_native_path",
        lambda p, **kw: ext_file if str(p) == plain_file else real_fs_to_native(p, **kw),
    )
    # Unguarded os.path.islink must not block hydrated cloud files
    monkeypatch.setattr(os.path, "islink", lambda _p: True)

    lstat_calls: list[str] = []
    real_lstat = os.lstat

    for tag in (_CLOUD_TAG, IO_REPARSE_TAG_ONEDRIVE):
        lstat_calls.clear()
        st = _cloud_file_stat(size=512, tag=tag, unhydrated_flag=0)

        def _fallback_lstat(p: Any, *a: Any, _st=st, **kw: Any) -> Any:
            s = os.fspath(p)
            if s in (ext_file, plain_file):
                lstat_calls.append(s)
                if s == ext_file:
                    raise OSError(errno.EINVAL, "provider extended prefix quirk")
                return _st
            if s == unc_file:
                raise AssertionError("Remote UNC path must never be statted by _probe_local_regular_file")
            return real_lstat(p, *a, **kw)

        monkeypatch.setattr(os, "lstat", _fallback_lstat)
        assert _probe_local_regular_file(plain_file) == "ok"
        assert lstat_calls == [ext_file, plain_file]

    # Remote UNC path returns "remote" with 0 lstat calls
    assert _probe_local_regular_file(unc_file) == "remote"


@pytest.mark.asyncio
async def test_r_exp_004_plugin_probe_unhydrated_cloud_zero_plugin_calls(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: unhydrated cloud files probe as 'cloud' and produce 0 plugin calls across Workbench, Explorer, and Command Palette."""
    proj = tmp_path / "SP_FW"
    proj.mkdir()
    fw = proj / "ecu_cloud.s19"
    fw.write_text("S0030000FC\nS9030000FC\n", encoding="utf-8")
    fw_str = str(fw)

    real_lstat = os.lstat

    # Direct probe checks across all three unhydrated flags
    for flag in (
        FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS,
        FILE_ATTRIBUTE_RECALL_ON_OPEN,
        FILE_ATTRIBUTE_OFFLINE,
    ):
        st = _cloud_file_stat(size=22, unhydrated_flag=flag)
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, fw_str) else real_lstat(p, *a, **kw),
        )
        assert _probe_local_regular_file(fw_str) == "cloud"

    # Full app verification across Workbench, Explorer, Command Palette, and explicit inspect
    unhydrated_st = _cloud_file_stat(size=22, unhydrated_flag=FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: unhydrated_st if _same_path(p, fw_str) else real_lstat(p, *a, **kw),
    )

    plugin = _TrackingPlugin(plugin_id="s19", extensions=(".s19",))
    reg = _make_plugin_registry(plugin)
    app = _make_app(tmp_path, initial_path=proj, no_plugins=False, plugin_registry=reg, layout_mode="big")

    async with app.run_test(size=(160, 42), notifications=False) as pilot:
        await _wait_scan(app, pilot)

        # Select ecu_cloud.s19 in Workbench
        tree = app.query_one("#tree", FolioTree)
        fw_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "ecu_cloud.s19")
        tree.cursor = fw_idx
        await pilot.pause()

        # Workbench plugin matcher + dossier
        assert app._sync_active_plugin_match() is None
        res, matched = app._plugin_dossier_for_path(fw_str, 1700000000.0, 22)
        assert res is None and matched is None

        # Command Palette provider (_items)
        cmd_items = FolioCommands(app.screen)._items()
        assert not any("Inspect with S19 Inspector" in label for label, _, _ in cmd_items)

        # Direct inspect (both auto-match and explicit plugin_id)
        app.action_plugin_inspect()
        app.action_plugin_inspect(plugin_id="s19")
        await pilot.pause()

        # Explorer hover + background preview worker
        await pilot.press("f")
        await _wait_scan(app, pilot)
        gen = app._explorer_preview_gen + 1
        app._explorer_preview_gen = gen
        app._spawn_explorer_preview_worker(gen, fw_str, False, 1700000000.0, 22, False)
        await _wait_scan(app, pilot)

        assert plugin.match_calls == [], f"Plugin matches() called on unhydrated cloud file: {plugin.match_calls}"
        assert plugin.dossier_calls == [], f"Plugin render_dossier() called on unhydrated cloud file: {plugin.dossier_calls}"
        assert plugin.screen_calls == [], f"Plugin open_screen() called on unhydrated cloud file: {plugin.screen_calls}"


@pytest.mark.asyncio
async def test_r_exp_004_plugin_inspect_cloud_calm_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: action_plugin_inspect logs a calm informational notice on 'cloud' and fails closed on unknown probe statuses."""
    proj = tmp_path / "SP_FW"
    proj.mkdir()
    fw = proj / "flash_cloud.s19"
    fw.write_text("S0030000FC\n", encoding="utf-8")
    fw_str = str(fw)

    unhydrated_st = _cloud_file_stat(size=11, unhydrated_flag=FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS)
    real_lstat = os.lstat
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: unhydrated_st if _same_path(p, fw_str) else real_lstat(p, *a, **kw),
    )

    plugin = _TrackingPlugin(plugin_id="s19", extensions=(".s19",))
    reg = _make_plugin_registry(plugin)
    app = _make_app(tmp_path, initial_path=proj, no_plugins=False, plugin_registry=reg)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        fw_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "flash_cloud.s19")
        tree.cursor = fw_idx
        await pilot.pause()

        before_count = len(app.event_log.entries)
        app.action_plugin_inspect()
        await pilot.pause()

        assert len(app.screen_stack) == 1
        assert plugin.match_calls == []
        assert plugin.screen_calls == []
        assert len(app.event_log.entries) > before_count
        _ts, severity, msg = app.event_log.entries[-1]
        assert severity == "information", f"Expected calm information notice, got {severity!r}: {msg!r}"
        assert "cloud" in msg.lower(), f"Expected cloud notice message, got {msg!r}"

        # Fail-closed guard: unexpected probe status must NOT proceed to plugin match/open
        monkeypatch.setattr(app_mod, "_probe_local_regular_file", lambda *a, **kw: "unknown_future_status")
        app.action_plugin_inspect()
        await pilot.pause()
        assert len(app.screen_stack) == 1
        assert plugin.match_calls == []
        assert plugin.screen_calls == []


def test_r_exp_004_plugin_probe_junction_untagged_and_malformed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLD-013: _probe_local_regular_file returns 'link' for junctions/untagged/symlinks/AppExecLink, 'dir' for dirs, 'nonregular' for missing mode or FIFO."""
    target = str(tmp_path / "probe_target.s19")
    real_lstat = os.lstat

    for st in (
        _make_stat(mode=stat.S_IFREG | 0o644, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_MOUNT_POINT),
        _untagged_reparse_stat(is_dir=False),
        _make_stat(mode=stat.S_IFLNK | 0o777, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFREG | 0o644, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=IO_REPARSE_TAG_SYMLINK),
        _make_stat(mode=stat.S_IFREG | 0o644, attrs=FILE_ATTRIBUTE_REPARSE_POINT, tag=_APPEXECLINK_TAG),
    ):
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, target) else real_lstat(p, *a, **kw),
        )
        assert _probe_local_regular_file(target) == "link", f"Expected 'link' for {st}"

    # Cloud directory returns "dir"
    monkeypatch.setattr(
        os,
        "lstat",
        lambda p, *a, **kw: _cloud_dir_stat(_CLOUD_TAG) if _same_path(p, target) else real_lstat(p, *a, **kw),
    )
    assert _probe_local_regular_file(target) == "dir"

    # Missing st_mode and FIFO return "nonregular"
    for st in (
        _make_stat(include_mode=False, attrs=0, tag=0),
        _make_stat(mode=stat.S_IFIFO | 0o644, attrs=0, tag=0),
    ):
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, target) else real_lstat(p, *a, **kw),
        )
        assert _probe_local_regular_file(target) == "nonregular", f"Expected 'nonregular' for {st}"

    # Malformed st_mode values fail closed without raising (never "ok")
    for bad_mode in (-1, True, 0x1_0000_0000, "not-an-int"):
        st = _make_stat(mode=bad_mode, attrs=0, tag=0)
        monkeypatch.setattr(
            os,
            "lstat",
            lambda p, *a, _st=st, **kw: _st if _same_path(p, target) else real_lstat(p, *a, **kw),
        )
        res = _probe_local_regular_file(target)
        assert res in {"link", "nonregular"}, f"Malformed mode {bad_mode!r} returned {res!r}"


# ===========================================================================
# R-FOLD-001: Bounded per-root expanded folder preservation across root switches
# ===========================================================================


@pytest.mark.asyncio
async def test_r_exp_005_switch_a_to_b_and_back_restores(tmp_path: Path) -> None:
    """R-FOLD-001: switching root A -> B -> A -> B restores each root's expanded folders and tree rows."""
    proj_a = tmp_path / "PROJ_A"
    sub1 = proj_a / "sub1"
    deep = sub1 / "deep"
    sub2 = proj_a / "sub2"
    deep.mkdir(parents=True)
    sub2.mkdir(parents=True)
    (deep / "leaf_a.txt").write_text("deep a\n", encoding="utf-8")
    (sub2 / "hidden_a.txt").write_text("sub2 a\n", encoding="utf-8")

    proj_b = tmp_path / "PROJ_B"
    other = proj_b / "other"
    other.mkdir(parents=True)
    (other / "leaf_b.txt").write_text("other b\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)

        # Expand sub1 and sub1/deep in proj_a via real tree keyboard navigation
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep, expand=True)
        assert "leaf_a.txt" in _tree_row_names(app)
        assert "hidden_a.txt" not in _tree_row_names(app)

        # Switch to proj_b and expand proj_b/other
        app.load_folder(str(proj_b))
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, other, expand=True)
        assert "leaf_b.txt" in _tree_row_names(app)

        # Return to proj_a -> sub1 and deep restored, sub2 stays collapsed
        app.load_folder(str(proj_a))
        await _wait_scan(app, pilot)
        assert norm_key(str(proj_a)) in app.expanded
        assert norm_key(str(sub1)) in app.expanded
        assert norm_key(str(deep)) in app.expanded
        assert norm_key(str(sub2)) not in app.expanded
        names_a = _tree_row_names(app)
        assert "leaf_a.txt" in names_a
        assert "hidden_a.txt" not in names_a

        # Return to proj_b -> other restored too
        app.load_folder(str(proj_b))
        await _wait_scan(app, pilot)
        assert norm_key(str(other)) in app.expanded
        assert "leaf_b.txt" in _tree_row_names(app)


def test_r_exp_005_root_always_expanded_in_512_cap(tmp_path: Path) -> None:
    """R-FOLD-001: MAX_EXPANDED_ROOTS=64, MAX_EXPANDED_PER_ROOT=512; cap always reserves 1 slot for root_key."""
    max_roots = getattr(app_mod, "MAX_EXPANDED_ROOTS", None)
    max_per_root = getattr(app_mod, "MAX_EXPANDED_PER_ROOT", None)
    assert max_roots == 64
    assert max_per_root == 512

    app = _make_app(tmp_path, empty=True)
    save_fn = getattr(app, "_save_expanded_state", None)
    restore_fn = getattr(app, "_restore_expanded_state", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(save_fn) and callable(restore_fn) and isinstance(cache, dict)

    root_path = tmp_path / "big_root"
    root_path.mkdir()
    root_key = norm_key(str(root_path))
    app.root = Entry(uid=root_key, name="big_root", kind="folder", path=str(root_path))

    # Deliberately omit root_key and put 600 non-root descendant keys in app.expanded
    descendants = [norm_key(str(root_path / f"dir_{i:04d}")) for i in range(600)]
    app.expanded = set(descendants)
    save_fn()

    saved = cache[root_key]
    assert len(saved) == max_per_root
    assert root_key in saved, "Root key slot must always be reserved inside 512 cap"
    expected_rest = set(sorted(descendants)[: max_per_root - 1])
    assert saved == ({root_key} | expected_rest)

    # Restore path also enforces reserved-root 512 cap when merging prev_expanded
    restored = restore_fn(root_key, None, set(descendants))
    assert len(restored) == max_per_root
    assert root_key in restored
    assert restored == ({root_key} | expected_rest)


def test_r_exp_005_lru_64_root_eviction_with_restore_touch(tmp_path: Path) -> None:
    """R-FOLD-001: _expanded_by_root evicts LRU oldest past 64 roots and _restore_expanded_state refreshes recency."""
    max_roots = getattr(app_mod, "MAX_EXPANDED_ROOTS", None)
    assert max_roots == 64

    app = _make_app(tmp_path, empty=True)
    save_fn = getattr(app, "_save_expanded_state", None)
    restore_fn = getattr(app, "_restore_expanded_state", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(save_fn) and callable(restore_fn) and isinstance(cache, dict)

    root_keys: list[str] = []
    for i in range(max_roots):
        rp = tmp_path / f"root_{i:03d}"
        rk = norm_key(str(rp))
        ck = norm_key(str(rp / "child"))
        root_keys.append(rk)
        app.root = Entry(uid=rk, name=rp.name, kind="folder", path=str(rp))
        app.expanded = {rk, ck}
        save_fn()

    assert len(cache) == max_roots

    # Touch root 0 via _restore_expanded_state -> refreshes its LRU recency
    restored_0 = restore_fn(root_keys[0], root_keys[-1], {root_keys[-1]})
    assert norm_key(str(tmp_path / "root_000" / "child")) in restored_0

    # Save a 65th root -> root 1 (now oldest) must be evicted while root 0 survives
    r64 = tmp_path / "root_064"
    rk64 = norm_key(str(r64))
    app.root = Entry(uid=rk64, name=r64.name, kind="folder", path=str(r64))
    app.expanded = {rk64}
    save_fn()

    assert len(cache) == max_roots
    assert root_keys[0] in cache, "Restoring root 0 must refresh its LRU recency"
    assert root_keys[1] not in cache, "Oldest unreferenced root 1 must be evicted past 64"
    assert rk64 in cache


def test_r_exp_005_non_descendant_keys_filtered_on_save(tmp_path: Path) -> None:
    """R-FOLD-001: _save_expanded_state filters out foreign roots, sibling prefixes, empty, whitespace, and NUL keys."""
    app = _make_app(tmp_path, empty=True)
    save_fn = getattr(app, "_save_expanded_state", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(save_fn) and isinstance(cache, dict)

    root_a = tmp_path / "proj"
    sub_a = root_a / "sub1"
    sibling_lookalike = tmp_path / "proj2" / "sub"
    foreign = tmp_path / "other" / "dir"

    rk_a = norm_key(str(root_a))
    sk_a = norm_key(str(sub_a))
    app.root = Entry(uid=rk_a, name="proj", kind="folder", path=str(root_a))
    app.expanded = {
        rk_a,
        sk_a,
        norm_key(str(sibling_lookalike)),
        norm_key(str(foreign)),
        "",
        "   ",
        f"{rk_a}\x00evil",
    }
    save_fn()

    assert cache[rk_a] == {rk_a, sk_a}


@pytest.mark.asyncio
async def test_r_exp_005_reload_same_root_preserves(tmp_path: Path) -> None:
    """R-FOLD-001: calling load_folder on the currently open root preserves expanded folders."""
    proj_a = tmp_path / "SAME_ROOT"
    sub1 = proj_a / "sub1"
    sub1.mkdir(parents=True)
    (sub1 / "kept.txt").write_text("still visible\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        assert "kept.txt" in _tree_row_names(app)

        app.load_folder(str(proj_a))
        await _wait_scan(app, pilot)
        assert norm_key(str(proj_a)) in app.expanded
        assert norm_key(str(sub1)) in app.expanded
        assert "kept.txt" in _tree_row_names(app)


@pytest.mark.asyncio
async def test_r_exp_005_empty_initial_root_safe(tmp_path: Path) -> None:
    """R-FOLD-001: starting with empty=True makes _save_expanded_state a safe no-op and first load_folder expands root."""
    proj_a = tmp_path / "FIRST_OPEN"
    (proj_a / "sub").mkdir(parents=True)
    (proj_a / "sub" / "a.txt").write_text("hi\n", encoding="utf-8")

    app = _make_app(tmp_path, empty=True)
    save_fn = getattr(app, "_save_expanded_state", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(save_fn) and isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.root is None
        save_fn()
        assert cache == {}

        app.load_folder(str(proj_a))
        await _wait_scan(app, pilot)
        assert app.expanded == {norm_key(str(proj_a))}


# ===========================================================================
# R-FOLD-002: Ancestor and descendant expanded subtree continuity
# ===========================================================================


@pytest.mark.asyncio
async def test_r_exp_006_step_down_keeps_expanded_descendants(tmp_path: Path) -> None:
    """R-FOLD-002: stepping down A -> A/sub1 carries forward expanded descendants and excludes out-of-subtree keys."""
    root_a = tmp_path / "A"
    sub1 = root_a / "sub1"
    deep1 = sub1 / "deep1"
    sub2 = root_a / "sub2"
    deep1.mkdir(parents=True)
    sub2.mkdir(parents=True)
    (deep1 / "leaf.txt").write_text("deep leaf\n", encoding="utf-8")
    (sub2 / "sib.txt").write_text("sib leaf\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, sub2, expand=True)

        app.load_folder(str(sub1))
        await _wait_scan(app, pilot)

        assert norm_key(str(sub1)) in app.expanded
        assert norm_key(str(deep1)) in app.expanded
        assert norm_key(str(root_a)) not in app.expanded
        assert norm_key(str(sub2)) not in app.expanded
        assert "leaf.txt" in _tree_row_names(app)


@pytest.mark.asyncio
async def test_r_exp_006_step_down_preserves_child_own_cache(tmp_path: Path) -> None:
    """R-FOLD-002: stepping down A -> A/sub1 preserves A/sub1's own cached expansions AND merges A's carried descendants (F-3)."""
    root_a = tmp_path / "A"
    sub1 = root_a / "sub1"
    deep1 = sub1 / "deep1"
    deep2 = sub1 / "deep2"
    deep1.mkdir(parents=True)
    deep2.mkdir(parents=True)
    (deep1 / "from_child_cache.txt").write_text("c1\n", encoding="utf-8")
    (deep2 / "from_parent_carry.txt").write_text("c2\n", encoding="utf-8")

    root_b = tmp_path / "B"
    root_b.mkdir()
    (root_b / "b.txt").write_text("b\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=sub1)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        # Cache {sub1, deep1} on sub1
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=True)
        assert norm_key(str(deep1)) in app.expanded

        # Leave to unrelated root B (so sub1's cache stays intact)
        app.load_folder(str(root_b))
        await _wait_scan(app, pilot)

        # Open ancestor A and expand sub1 + deep2 (leaving deep1 unexpanded in A)
        app.load_folder(str(root_a))
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep2, expand=True)
        assert norm_key(str(deep1)) not in app.expanded

        # Jump down from A -> A/sub1: MUST preserve deep1 (own cache) AND carry deep2 (from A)
        app.load_folder(str(sub1))
        await _wait_scan(app, pilot)
        assert norm_key(str(deep1)) in app.expanded, "Ancestor-to-descendant jump wiped child's own cached expansion"
        assert norm_key(str(deep2)) in app.expanded, "Ancestor-to-descendant jump dropped carried descendant expansion"
        names = _tree_row_names(app)
        assert "from_child_cache.txt" in names
        assert "from_parent_carry.txt" in names


@pytest.mark.asyncio
async def test_r_exp_006_step_up_keeps_child_and_grandchild_expanded(tmp_path: Path) -> None:
    """R-FOLD-002: stepping up A/sub1 -> A keeps A, A/sub1, and A/sub1/deep1 expanded."""
    root_a = tmp_path / "A"
    sub1 = root_a / "sub1"
    deep1 = sub1 / "deep1"
    deep1.mkdir(parents=True)
    (deep1 / "leaf.txt").write_text("hello\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=sub1)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=True)

        app.load_folder(str(root_a))
        await _wait_scan(app, pilot)

        assert norm_key(str(root_a)) in app.expanded
        assert norm_key(str(sub1)) in app.expanded
        assert norm_key(str(deep1)) in app.expanded
        assert "leaf.txt" in _tree_row_names(app)


@pytest.mark.asyncio
async def test_r_exp_006_collapse_in_child_overrides_parent_cache(tmp_path: Path) -> None:
    """R-FOLD-002: collapsing a folder in child root A/sub1 overrides stale parent cache on stepping back up to A."""
    root_a = tmp_path / "A"
    sub1 = root_a / "sub1"
    deep1 = sub1 / "deep1"
    deep2 = sub1 / "deep2"
    deep1.mkdir(parents=True)
    deep2.mkdir(parents=True)
    (deep1 / "collapsed.txt").write_text("d1\n", encoding="utf-8")
    (deep2 / "kept.txt").write_text("d2\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep2, expand=True)

        # Step down to A/sub1, explicitly collapse deep1 while keeping deep2 expanded
        app.load_folder(str(sub1))
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=False)
        assert norm_key(str(deep1)) not in app.expanded
        assert norm_key(str(deep2)) in app.expanded

        # Step back up to A -> deep1 MUST stay collapsed, deep2 stays expanded
        app.load_folder(str(root_a))
        await _wait_scan(app, pilot)
        assert norm_key(str(deep1)) not in app.expanded, "Explicit collapse in child was overwritten by stale parent cache"
        assert norm_key(str(sub1)) in app.expanded
        assert norm_key(str(deep2)) in app.expanded
        names = _tree_row_names(app)
        assert "collapsed.txt" not in names
        assert "kept.txt" in names


@pytest.mark.asyncio
async def test_r_exp_006_sibling_subtrees_in_parent_still_restored(tmp_path: Path) -> None:
    """R-FOLD-002: stepping up from A/sub1 after collapsing deep1 still restores unrelated sibling subtrees (A/sub2/sib_deep)."""
    root_a = tmp_path / "A"
    sub1 = root_a / "sub1"
    deep1 = sub1 / "deep1"
    sub2 = root_a / "sub2"
    sib_deep = sub2 / "sib_deep"
    deep1.mkdir(parents=True)
    sib_deep.mkdir(parents=True)
    (deep1 / "x.txt").write_text("x\n", encoding="utf-8")
    (sib_deep / "y.txt").write_text("y\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, sub2, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, sib_deep, expand=True)

        app.load_folder(str(sub1))
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, deep1, expand=False)

        app.load_folder(str(root_a))
        await _wait_scan(app, pilot)

        assert norm_key(str(deep1)) not in app.expanded
        assert norm_key(str(sub2)) in app.expanded
        assert norm_key(str(sib_deep)) in app.expanded
        names = _tree_row_names(app)
        assert "x.txt" not in names
        assert "y.txt" in names


# ===========================================================================
# R-FOLD-003: Expanded state across Explorer toggles, rescans, and pending selection
# ===========================================================================


@pytest.mark.asyncio
async def test_r_exp_007_workbench_explorer_workbench_roundtrip(tmp_path: Path) -> None:
    """R-FOLD-003: Workbench -> Explorer (f) -> Workbench (f) saves and preserves expanded folders."""
    proj_a = tmp_path / "EXP_ROUNDTRIP"
    sub1 = proj_a / "sub1"
    sub1.mkdir(parents=True)
    (sub1 / "deep.txt").write_text("deep\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    cache = getattr(app, "_expanded_by_root", None)
    assert isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)
        assert "deep.txt" in _tree_row_names(app)

        # Toggle Workbench -> Explorer (must save Workbench expanded state)
        await pilot.press("f")
        await _wait_scan(app, pilot)
        assert app.view_mode == "explorer"
        root_key = norm_key(str(proj_a))
        sub1_key = norm_key(str(sub1))
        assert root_key in cache and sub1_key in cache[root_key]

        # Toggle Explorer -> Workbench (must preserve expanded folders & visible rows)
        await pilot.press("f")
        await _wait_scan(app, pilot)
        assert app.view_mode == "workbench"
        assert sub1_key in app.expanded
        assert "deep.txt" in _tree_row_names(app)


@pytest.mark.asyncio
async def test_r_exp_007_explorer_open_in_workbench_restores_saved(tmp_path: Path) -> None:
    """R-FOLD-003: opening a previously visited folder from Explorer into Workbench restores its saved expanded folders."""
    proj_a = tmp_path / "ALPHA"
    sub1 = proj_a / "sub1"
    sub1.mkdir(parents=True)
    (sub1 / "deep.txt").write_text("alpha deep\n", encoding="utf-8")

    proj_b = tmp_path / "BETA"
    proj_b.mkdir()
    (proj_b / "other.txt").write_text("beta\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)

        # Switch Workbench to proj_b so proj_a is saved in _expanded_by_root
        app.load_folder(str(proj_b))
        await _wait_scan(app, pilot)
        assert app.root is not None and app.root.uid == norm_key(str(proj_b))

        # Toggle into Explorer, focus proj_a under tmp_path, and open it in Workbench
        await pilot.press("f")
        await _wait_scan(app, pilot)
        assert app.view_mode == "explorer"
        app._explorer_load_dir(str(tmp_path), select_child=str(proj_a))
        await _wait_scan(app, pilot)
        app.explorer_open_in_workbench()
        await _wait_scan(app, pilot)

        assert app.view_mode == "workbench"
        assert app.root is not None and app.root.uid == norm_key(str(proj_a))
        assert norm_key(str(sub1)) in app.expanded
        assert "deep.txt" in _tree_row_names(app)


@pytest.mark.asyncio
async def test_r_exp_007_rescan_keeps_expanded_mid_scan_and_after(tmp_path: Path) -> None:
    """R-FOLD-003: action_rescan keeps expanded folders mid-scan, after scan completion, and synced in _expanded_by_root."""
    proj_a = tmp_path / "RESCAN_PROJ"
    sub1 = proj_a / "sub1"
    sub1.mkdir(parents=True)
    (sub1 / "deep.txt").write_text("rescan target\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    cache = getattr(app, "_expanded_by_root", None)
    assert isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, sub1, expand=True)

        sub1_key = norm_key(str(sub1))
        root_key = norm_key(str(proj_a))

        app.action_rescan(force=True)
        # Immediately mid-scan (before completion), sub1 must remain expanded
        assert sub1_key in app.expanded

        await _wait_scan(app, pilot)
        assert sub1_key in app.expanded
        assert "deep.txt" in _tree_row_names(app)
        assert root_key in cache and sub1_key in cache[root_key]


@pytest.mark.asyncio
async def test_r_exp_007_pending_select_expands_in_root_ancestors_before_rebuild(tmp_path: Path) -> None:
    """R-FOLD-003: ScanFinished expands in-root ancestors of _pending_workbench_select_path before tree rebuild, selects row, and guards cycles."""
    proj_a = tmp_path / "PENDING_SEL"
    sub1 = proj_a / "sub1"
    deep1 = sub1 / "deep1"
    deep1.mkdir(parents=True)
    target = deep1 / "target.txt"
    target.write_text("found me\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)

        # Ensure sub1 and deep1 start collapsed
        root_key = norm_key(str(proj_a))
        sub1_key = norm_key(str(sub1))
        deep1_key = norm_key(str(deep1))
        app.expanded = {root_key}
        app.query_one("#tree", FolioTree).rebuild(preserve=False)
        await pilot.pause()
        assert "target.txt" not in _tree_row_names(app)

        # Set pending select path and trigger rescan -> ScanFinished must expand ancestors BEFORE rebuild and select target
        app._pending_workbench_select_path = str(target)
        app.action_rescan(force=True)
        await _wait_scan(app, pilot)

        assert sub1_key in app.expanded
        assert deep1_key in app.expanded
        assert "target.txt" in _tree_row_names(app)
        cur = app.query_one("#tree", FolioTree).current_entry()
        assert cur is not None and norm_key(cur.path) == norm_key(str(target))
        assert app._pending_workbench_select_path == ""

        # Cycle protection: synthetic cycle in parents_by_key must not hang ScanFinished
        app.parents_by_key[sub1_key] = deep1_key
        app.parents_by_key[deep1_key] = sub1_key
        app._pending_workbench_select_path = str(target)
        app.on_scan_message(
            ScanMessage(
                ScanUpdate(
                    app.scan_generation,
                    ScanFinished(
                        path=str(proj_a),
                        discovered_directories=3,
                        scanned_directories=3,
                        issues=0,
                        finished_at=time.time(),
                        cancelled=False,
                    ),
                )
            )
        )
        await pilot.pause()
        assert app._pending_workbench_select_path == ""


@pytest.mark.asyncio
async def test_r_exp_007_pending_select_out_of_root_and_nul_ignored(tmp_path: Path) -> None:
    """R-FOLD-003: out-of-root, NUL-containing, and whitespace-only _pending_workbench_select_path values are safely ignored and cleared."""
    proj_a = tmp_path / "IN_ROOT"
    sub_a = proj_a / "sub_a"
    sub_a.mkdir(parents=True)
    (sub_a / "a.txt").write_text("a\n", encoding="utf-8")

    proj_b = tmp_path / "OUT_ROOT"
    sub_b = proj_b / "sub_b"
    sub_b.mkdir(parents=True)
    outside = sub_b / "outside.txt"
    outside.write_text("b\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        root_key = norm_key(str(proj_a))

        for bad_pending in (
            str(outside),
            str(tmp_path / "sibling.txt"),
            str(sub_a) + "\x00bad",
            "   \t  ",
        ):
            app.expanded = {root_key}
            app._pending_workbench_select_path = bad_pending
            app.on_scan_message(
                ScanMessage(
                    ScanUpdate(
                        app.scan_generation,
                        ScanFinished(
                            path=str(proj_a),
                            discovered_directories=2,
                            scanned_directories=2,
                            issues=0,
                            finished_at=time.time(),
                            cancelled=False,
                        ),
                    )
                )
            )
            await pilot.pause()
            assert app._pending_workbench_select_path == ""
            assert app.expanded == {root_key}, f"Invalid/out-of-root pending {bad_pending!r} altered expanded: {app.expanded}"


# ===========================================================================
# R-FOLD-004: Post-scan pruning of vanished expanded folders
# ===========================================================================


@pytest.mark.asyncio
async def test_r_exp_008_vanished_folder_pruned_on_clean_finish(tmp_path: Path) -> None:
    """R-FOLD-004: deleting a folder on disk and completing a clean rescan prunes it from app.expanded and _expanded_by_root."""
    proj = tmp_path / "PRUNE_ROOT"
    keep_dir = proj / "keep_dir"
    doomed_dir = proj / "doomed_dir"
    keep_dir.mkdir(parents=True)
    doomed_dir.mkdir(parents=True)
    (keep_dir / "a.txt").write_text("keep\n", encoding="utf-8")
    (doomed_dir / "b.txt").write_text("bye\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj)
    cache = getattr(app, "_expanded_by_root", None)
    assert isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _focus_and_toggle_tree_folder(app, pilot, keep_dir, expand=True)
        await _focus_and_toggle_tree_folder(app, pilot, doomed_dir, expand=True)

        root_key = norm_key(str(proj))
        keep_key = norm_key(str(keep_dir))
        doomed_key = norm_key(str(doomed_dir))
        assert keep_key in app.expanded and doomed_key in app.expanded

        shutil.rmtree(doomed_dir)
        app.action_rescan(force=True)
        await _wait_scan(app, pilot)

        assert doomed_key not in app.expanded
        assert root_key in app.expanded
        assert keep_key in app.expanded
        assert root_key in cache
        assert doomed_key not in cache[root_key]
        assert keep_key in cache[root_key]


@pytest.mark.asyncio
async def test_r_exp_008_existing_folders_and_root_kept_non_folder_pruned(tmp_path: Path) -> None:
    """R-FOLD-004: _prune_expanded_for_current_root retains root.uid and folder nodes, prunes file/vanished keys, and syncs cache."""
    proj = tmp_path / "KEEP_FOLDERS"
    keep_dir = proj / "keep_dir"
    keep_dir.mkdir(parents=True)
    sample_file = keep_dir / "a.txt"
    sample_file.write_text("file\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj)
    prune_fn = getattr(app, "_prune_expanded_for_current_root", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(prune_fn) and isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        root_key = norm_key(str(proj))
        keep_key = norm_key(str(keep_dir))
        file_key = norm_key(str(sample_file))
        ghost_key = norm_key(str(proj / "ghost_dir"))

        # Deliberately remove root_key and inject a file node key + ghost key
        app.expanded = {keep_key, file_key, ghost_key}
        prune_fn()

        assert app.expanded == {root_key, keep_key}
        assert cache[root_key] == {root_key, keep_key}


@pytest.mark.asyncio
async def test_r_exp_008_mid_scan_partial_update_never_prunes(tmp_path: Path) -> None:
    """R-FOLD-004: mid-scan DirectoryMetadata updates never prune expanded keys not yet present in nodes_by_key."""
    proj = tmp_path / "MID_SCAN"
    sub1 = proj / "sub1"
    deep = sub1 / "deep"
    deep.mkdir(parents=True)
    (deep / "x.txt").write_text("x\n", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=proj)
    prune_fn = getattr(app, "_prune_expanded_for_current_root", None)
    assert callable(prune_fn)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        root_key = norm_key(str(proj))
        sub1_key = norm_key(str(sub1))
        deep_key = norm_key(str(deep))

        # Simulate start of a new scan where only root is in nodes_by_key so far
        app.scan_generation += 1
        app.scan_running = True
        assert app.root is not None
        app.nodes_by_key = {root_key: app.root}
        app.parents_by_key = {root_key: None}
        app.expanded = {root_key, sub1_key, deep_key}

        partial_meta = DirectoryMetadata(
            path=str(proj),
            entries=(
                EntryMetadata(
                    path=str(sub1),
                    name="sub1",
                    is_dir=True,
                    size=0,
                    modified=time.time(),
                    created=time.time(),
                ),
            ),
            direct_files=0,
            direct_bytes=0,
            direct_buckets=(),
            discovered_directories=2,
            scanned_directories=1,
            issues=0,
            scanned_at=time.time(),
        )
        app.on_scan_message(ScanMessage(ScanUpdate(app.scan_generation, partial_meta)))
        await pilot.pause()

        assert sub1_key in app.expanded
        assert deep_key in app.expanded, "Mid-scan partial DirectoryMetadata update must never prune expanded keys"


@pytest.mark.asyncio
async def test_r_exp_008_cancelled_scan_never_prunes(tmp_path: Path) -> None:
    """R-FOLD-004: ScanFinished(cancelled=True) never prunes active expanded keys or saved _expanded_by_root cache."""
    proj = tmp_path / "CANCEL_SCAN"
    sub1 = proj / "sub1"
    sub1.mkdir(parents=True)

    app = _make_app(tmp_path, initial_path=proj)
    cache = getattr(app, "_expanded_by_root", None)
    assert isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        root_key = norm_key(str(proj))
        sub1_key = norm_key(str(sub1))
        undiscovered_key = norm_key(str(proj / "not_yet_scanned"))

        app.expanded = {root_key, sub1_key, undiscovered_key}
        cache[root_key] = set(app.expanded)

        app.on_scan_message(
            ScanMessage(
                ScanUpdate(
                    app.scan_generation,
                    ScanFinished(
                        path=str(proj),
                        discovered_directories=2,
                        scanned_directories=1,
                        issues=0,
                        finished_at=time.time(),
                        cancelled=True,
                    ),
                )
            )
        )
        await pilot.pause()

        assert undiscovered_key in app.expanded
        assert undiscovered_key in cache[root_key]


@pytest.mark.asyncio
async def test_r_exp_008_denied_or_offline_root_never_prunes_cache(tmp_path: Path) -> None:
    """R-FOLD-004: denied, offline, issue-bearing, or None roots never prune active expanded keys or saved cache."""
    proj = tmp_path / "OFFLINE_ROOT"
    sub1 = proj / "sub1"
    sub1.mkdir(parents=True)

    app = _make_app(tmp_path, initial_path=proj)
    prune_fn = getattr(app, "_prune_expanded_for_current_root", None)
    cache = getattr(app, "_expanded_by_root", None)
    assert callable(prune_fn) and isinstance(cache, dict)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert app.root is not None
        root_key = norm_key(str(proj))
        sub1_key = norm_key(str(sub1))

        for bad_state, bad_issue in (
            ("denied", ""),
            ("offline", ""),
            ("fresh", "Drive disconnected"),
        ):
            app.root.state = bad_state
            app.root.issue = bad_issue
            # Simulate failed scan tree containing only the unhealthy root (sub1 not loaded)
            app.nodes_by_key = {root_key: app.root}
            app.expanded = {root_key, sub1_key}
            cache[root_key] = {root_key, sub1_key}

            prune_fn()
            assert sub1_key in app.expanded, f"Unhealthy root ({bad_state}, {bad_issue!r}) pruned app.expanded"
            assert sub1_key in cache[root_key], f"Unhealthy root ({bad_state}, {bad_issue!r}) pruned saved cache"

            # Also via ScanFinished delivery
            app.on_scan_message(
                ScanMessage(
                    ScanUpdate(
                        app.scan_generation,
                        ScanFinished(
                            path=str(proj),
                            discovered_directories=1,
                            scanned_directories=1,
                            issues=1,
                            finished_at=time.time(),
                            cancelled=False,
                        ),
                    )
                )
            )
            await pilot.pause()
            assert sub1_key in app.expanded
            assert sub1_key in cache[root_key]

        # root=None is a safe no-op
        app.root = None
        prune_fn()
        assert sub1_key in cache[root_key]


# ===========================================================================
# R-FOLD-005: Boundary-safe expanded-key containment
# ===========================================================================


def test_r_exp_009_sibling_prefix_not_matched(tmp_path: Path) -> None:
    """R-FOLD-005: _is_descendant_path_key rejects sibling prefix lookalikes and _restore_expanded_state refuses them."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    assert fn("/a/b2", "/a/b") is False
    assert fn("/a/b2/c", "/a/b") is False
    assert fn(r"C:\Proj2\Sub", r"C:\Proj") is False
    assert fn("/a/b", "/a/b") is True
    assert fn("/a/b/c", "/a/b") is True

    app = _make_app(tmp_path, empty=True)
    restore_fn = getattr(app, "_restore_expanded_state", None)
    assert callable(restore_fn)
    restored = restore_fn("/a/b", "/a/b2", {"/a/b2", "/a/b2/sub"})
    assert restored == {"/a/b"}


def test_r_exp_009_empty_whitespace_and_nul_ignored() -> None:
    """R-FOLD-005: _is_descendant_path_key rejects empty, whitespace-only, NUL-containing, and non-string inputs cleanly."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    invalid_pairs: list[tuple[Any, Any]] = [
        ("", "/a/b"),
        ("/a/b", ""),
        ("", ""),
        ("   ", "   "),
        ("   ", "/a"),
        ("/a/b", "  \t "),
        ("/a/b\x00/c", "/a/b"),
        ("/a/b/c", "/a/b\x00"),
        (None, "/a/b"),
        ("/a/b", None),
        (123, "/a/b"),
        ("/a/b", 123),
    ]
    for cand, root in invalid_pairs:
        assert fn(cand, root) is False, f"Expected False for ({cand!r}, {root!r})"


def test_r_exp_009_trailing_separator_matched() -> None:
    """R-FOLD-005: _is_descendant_path_key matches normalized descendants despite trailing separators."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    assert fn("/a/b/c", "/a/b/") is True
    assert fn("/a/b/c/", "/a/b") is True
    assert fn("/a/b/", "/a/b") is True
    assert fn("/x", "/") is True
    assert fn("C:\\Proj\\Sub\\", "C:\\Proj\\") is True
    assert fn(r"C:\Proj\Sub\\", r"C:\Proj\\") is True
    assert fn(r"C:\Sub", "C:\\") is True


def test_r_exp_009_cross_drive_value_error_isolated(tmp_path: Path) -> None:
    """R-FOLD-005: cross-drive commonpath ValueError is isolated to False without raising, including in _restore_expanded_state."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    assert fn(r"D:\x", r"C:\y") is False
    assert fn(r"D:\Proj\Sub", r"C:\Proj") is False
    assert fn(r"\\srvA\sh\sub", r"\\srvB\sh") is False
    assert fn(r"\\srv\sh\sub", r"C:\sh") is False

    app = _make_app(tmp_path, empty=True)
    restore_fn = getattr(app, "_restore_expanded_state", None)
    assert callable(restore_fn)
    restored = restore_fn(r"C:\Proj", r"D:\Other", {r"D:\Other", r"D:\Other\sub"})
    assert restored == {r"C:\Proj"}


def test_r_exp_009_case_normalized_descendant_matched() -> None:
    """R-FOLD-005: mixed-case and slash-variant Windows paths match descendants while still rejecting sibling prefixes."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    assert fn(r"C:\Proj\Sub", r"c:\proj") is True
    assert fn("c:/proj/sub/deep", r"C:\PROJ") is True
    assert fn(r"C:\PROJ\SUB", r"c:\proj\sub") is True
    assert fn(r"C:\PROJ2\Sub", r"c:\proj") is False


def test_r_exp_009_unc_share_root_matched() -> None:
    """R-FOLD-005: bare Windows UNC share roots normalize cleanly (F-7) while rejecting sibling shares and ancestors."""
    fn = getattr(app_mod, "_is_descendant_path_key", None)
    assert callable(fn)

    assert fn(r"\\srv\sh\sub", r"\\srv\sh") is True
    assert fn(r"\\SRV\SH\Sub\Deep", r"\\srv\sh") is True
    assert fn(r"\\srv\sh", "\\\\srv\\sh\\") is True
    assert fn(r"\\srv\sh2\sub", r"\\srv\sh") is False
    assert fn(r"\\srv\sh", r"\\srv\sh\sub") is False
