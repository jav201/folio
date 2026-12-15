"""Independent UI & Pilot tests for folio increment 4 (ui file group).

Covers R-RAIL-001, R-RAIL-002, R-RAIL-003, R-RAIL-004, R-CLIP-001, R-LEG-001,
R-HUB-001, and R-HUB-002 against the frozen contracts in
.dev-flow/inc-4/interfaces.md, graph.md, and 03-rulings.md.
"""
from __future__ import annotations

import errno
import json
import os
from collections.abc import Iterable
from pathlib import Path

import pytest
from rich.console import Console
from rich.text import Text
from textual.screen import ModalScreen
from textual.widgets import Button, Input, OptionList, Static

import folio.app as app_mod
import folio.fs_safe as fs_safe_mod
from folio.app import AddFolderModal, FolioApp, FolioCommands
from folio.bookmarks import ARCHIVE_GROUP, DEFAULT_GROUP, MAX_PINS_PER_GROUP, BookmarkStore
from folio.explorer import AnchorRoot
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane
from folio.models import norm_key
from folio.op_modals import KEYMAP_SECTIONS, FuzzyWorkspaceHubModal, HelpModal, NamePromptModal
from folio.places import ClipboardPath, SmartPlace
from folio.widgets import FolioTree, KeyLegendBar, QuickDock, SecondaryFolderPane

_CONSOLE = Console(color_system="truecolor")

_LOCKED_GRAY_BY_PALETTE: dict[str, str] = {
    "corgi": "#6E6E6E",
    "darkside": "#6E6E6E",
    "ledger": "#756F63",
}


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[Path, Path]:
    """Keep every test isolated from the operator's real clipboard, home, and bookmarks."""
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

    # Headless display removal keeps Linux clipboard probing at 0ms without touching OS clipboard.
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    for key in list(os.environ):
        if key.casefold().startswith("onedrive"):
            monkeypatch.delenv(key, raising=False)
    return folio_home, user_home


def _make_app(
    tmp_path: Path,
    initial_path: str | Path | None = None,
    *,
    explore: bool = False,
    palette_name: str = "corgi",
    layout_mode: str = "compact",
    empty: bool = False,
    bookmarks_path: Path | None = None,
) -> FolioApp:
    folio_home = tmp_path / "_isolated_folio_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    bm = bookmarks_path or (folio_home / "bookmarks.json")
    tools = folio_home / "tools.json"
    return FolioApp(
        initial_path=initial_path,
        empty=empty,
        palette_name=palette_name,
        bookmarks_path=bm,
        tools_path=tools,
        explore=explore,
        layout_mode=layout_mode,
    )


async def _wait_workers(app: FolioApp, pilot) -> None:
    """Drain Textual workers and queued messages cleanly."""
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()


async def _wait_for_smart_place(
    app: FolioApp,
    pilot,
    target: Path | str,
    *,
    timeout: float = 3.0,
) -> bool:
    """Wait for Smart Places discovery to surface `target` (resilient to busy CI VM stalls)."""
    import time

    want = norm_key(str(target))
    deadline = time.monotonic() + timeout
    retried = False
    while time.monotonic() < deadline:
        await _wait_workers(app, pilot)
        if any(norm_key(p.path) == want for p in app.smart_places):
            return True
        if not retried:
            retried = True
            app._dispatch_places_refresh()
        await pilot.pause(0.05)
    return any(norm_key(p.path) == want for p in app.smart_places)


def _plain_text(renderable: object) -> str:
    return renderable.plain if hasattr(renderable, "plain") else str(renderable)


def _static_plain(widget: Static) -> str:
    return _plain_text(widget.render())


def _option_texts(ol: OptionList) -> list[str]:
    return [_plain_text(ol.get_option_at_index(i).prompt) for i in range(ol.option_count)]


def _fg_hex(rendered: Text, needle: str, start: int = 0) -> str | None:
    pos = rendered.plain.index(needle, start)
    style = rendered.get_style_at_offset(_CONSOLE, pos)
    if style.color is None:
        return None
    return style.color.get_truecolor().hex.upper()


import struct


def _strip_win_prefix(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _build_local_lnk_bytes(local_path: str) -> bytes:
    """Build a minimal valid MS-SHLLINK (.lnk) targeting a local directory for Windows Quick Access tests."""
    clsid = bytes.fromhex("0114020000000000c000000000000046")
    header = struct.pack("<I", 0x4C) + clsid + struct.pack("<II", 0x02, 0x10) + b"\x00" * 48
    vol_id = struct.pack("<IIII", 17, 3, 0x12345678, 16) + b"\x00"
    hdr_size = 0x1C
    local_ansi = local_path.encode("cp1252", errors="replace") + b"\x00"
    suffix_ansi = b"\x00"
    vol_off = hdr_size
    local_off = vol_off + len(vol_id)
    suffix_off = local_off + len(local_ansi)
    total = suffix_off + len(suffix_ansi)
    link_info = (
        struct.pack("<IIIIIII", total, hdr_size, 0x01, vol_off, local_off, 0, suffix_off)
        + vol_id
        + local_ansi
        + suffix_ansi
    )
    return header + link_info


def _setup_denied_dir(
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cleanup_paths: list[Path],
) -> None:
    """Make `path` truly unreadable via chmod 0o000; fall back to os.scandir fault if running as root or on Windows."""
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o000)
    cleanup_paths.append(path)
    try:
        with os.scandir(path):
            pass
    except PermissionError:
        return

    denied_key = norm_key(_strip_win_prefix(str(path)))
    orig_scandir = os.scandir

    def _wrapped_scandir(target="."):
        raw = os.fspath(target)
        if norm_key(_strip_win_prefix(str(raw))) == denied_key:
            raise PermissionError(errno.EACCES, "Permission denied", raw)
        return orig_scandir(target)

    monkeypatch.setattr(os, "scandir", _wrapped_scandir)


def _restore_modes(paths: Iterable[Path]) -> None:
    for p in paths:
        if p.exists():
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass


def _make_explorer_workspace(tmp_path: Path) -> tuple[Path, Path]:
    """Create a parent directory with two sibling subfolders so explorer_parent_dir is non-None."""
    parent = tmp_path / "exp_workspace"
    sub_a = parent / "sub_a"
    sub_b = parent / "sub_b"
    sub_a.mkdir(parents=True, exist_ok=True)
    sub_b.mkdir(parents=True, exist_ok=True)
    (sub_a / "torque_notes.txt").write_text("calibration sample", encoding="utf-8")
    return sub_a, sub_b


def _seed_real_smart_places(user_home: Path, tmp_path: Path) -> dict[str, Path]:
    """Populate isolated user_home so discover_places finds real [1D], [VS], [QA], and [GIT] places."""
    onedrive = user_home / "OneDrive"
    onedrive.mkdir(parents=True, exist_ok=True)

    vs_dir = tmp_path / "vs_proj"
    vs_dir.mkdir(parents=True, exist_ok=True)
    vs_payload = json.dumps({"openedPathsList": {"entries": [{"folderUri": vs_dir.as_uri()}]}})
    for vs_storage in (
        user_home / ".config" / "Code" / "User" / "globalStorage" / "storage.json",
        user_home / "AppData" / "Roaming" / "Code" / "User" / "globalStorage" / "storage.json",
    ):
        vs_storage.parent.mkdir(parents=True, exist_ok=True)
        vs_storage.write_text(vs_payload, encoding="utf-8")

    qa_dir = tmp_path / "qa_dir"
    qa_dir.mkdir(parents=True, exist_ok=True)
    gtk_bm = user_home / ".config" / "gtk-3.0" / "bookmarks"
    gtk_bm.parent.mkdir(parents=True, exist_ok=True)
    gtk_bm.write_text(f"{qa_dir.as_uri()} QuickPin\n", encoding="utf-8")
    win_recent = user_home / "AppData" / "Roaming" / "Microsoft" / "Windows" / "Recent"
    win_recent.mkdir(parents=True, exist_ok=True)
    (win_recent / "QuickPin.lnk").write_bytes(_build_local_lnk_bytes(str(qa_dir)))

    git_dir = user_home / "Github" / "ecu_app"
    (git_dir / ".git").mkdir(parents=True, exist_ok=True)

    return {
        "onedrive": onedrive,
        "vscode": vs_dir,
        "qa": qa_dir,
        "git": git_dir,
    }


def _assert_no_terminal_escapes(text: str) -> None:
    assert "\x1b" not in text, f"Raw ESC leaked: {text!r}"
    assert "\x9b" not in text, f"Raw C1 CSI leaked: {text!r}"
    assert "]52;" not in text, f"OSC 52 payload leaked: {text!r}"
    assert "[31m" not in text, f"CSI SGR payload leaked: {text!r}"
    assert "\r" not in text, f"Raw CR leaked: {text!r}"


# ---------------------------------------------------------------------------
# R-RAIL-001: Smart Places Explorer left rail rendering and toggle
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_rail_001_toggle_j_narrow_wide_esc_and_guards(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    _folio_home, user_home = _isolate_operator_state
    seeded = _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    # 1. Wide 120x34 Explorer subfolder: J toggles ON/OFF, Esc closes, guards block
    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        # Real isolated-home discovery populated all 4 badge categories without synthetic injection
        badges = {sp.badge for sp in app.smart_places}
        assert {"[1D]", "[VS]", "[QA]", "[GIT]"}.issubset(badges), f"Missing badges: {badges!r}"
        assert app.explorer_parent_dir is not None
        assert getattr(app, "explorer_places_rail", None) is False

        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        center_pane = app.query_one("#explorer-center", MillerCurrentPane)
        assert "PARENT:" in parent_pane.render().plain

        # T-119: press J -> toggles Places rail ON and focuses #explorer-parent
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is True
        assert app.explorer_is_places_rail_active() is True
        assert app.focused is parent_pane

        rail_plain = parent_pane.render().plain
        assert "RECOMMENDED" in rail_plain, "Negative control: RECOMMENDED section omitted from Places rail"
        assert "DRIVES" in rail_plain
        assert rail_plain.index("RECOMMENDED") < rail_plain.index("DRIVES")
        for badge in ("[1D]", "[VS]", "[QA]", "[GIT]"):
            assert badge in rail_plain, f"Expected discovered source badge {badge} in Places rail:\n{rail_plain}"

        # Press J again -> toggles OFF and returns focus to #explorer-center
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is False
        assert app.focused is center_pane
        assert "PARENT:" in parent_pane.render().plain

        # T-131: toggle ON then Esc closes Places rail and returns focus to #explorer-center
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is True
        await pilot.press("escape")
        await pilot.pause()
        assert app.explorer_places_rail is False
        assert app.focused is center_pane

        # Exiting Explorer via `f` resets explorer_places_rail to False (F-2) and Workbench blocks J
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is True
        await pilot.press("f")
        await _wait_workers(app, pilot)
        assert app.view_mode == "workbench"
        assert app.explorer_places_rail is False
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is False

        # Return to Explorer and verify Input, Modal, and Finder guards
        await pilot.press("f")
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer"

        # Input focus guard: `/` focuses #filter-input; pressing J must not toggle rail
        await pilot.press("slash")
        await pilot.pause()
        assert isinstance(app.focused, Input)
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is False

        # Finder active guard: run a real Finder query, confirm J does not activate Places rail
        app.query_one("#filter-input", Input).value = "torque"
        await pilot.press("enter")
        await _wait_workers(app, pilot)
        assert app.explorer_finder_active is True
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is False
        await pilot.press("escape")
        await pilot.pause()
        assert app.explorer_finder_active is False

        # Modal guard: HelpModal open blocks action_toggle_explorer_places_rail
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        app.action_toggle_explorer_places_rail()
        await pilot.pause()
        assert app.explorer_places_rail is False

    # 2. T-119 & T-130 (F-2): Narrow 80x24 Explorer subfolder unhides #explorer-parent full-width
    app_narrow = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app_narrow.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_workers(app_narrow, pilot)
        parent_n = app_narrow.query_one("#explorer-parent", MillerParentPane)
        center_n = app_narrow.query_one("#explorer-center", MillerCurrentPane)
        right_n = app_narrow.query_one("#explorer-right", ExplorerFilesFinderPane)

        # Baseline narrow invariant: #explorer-parent starts hidden
        assert parent_n.has_class("hidden")
        assert not center_n.has_class("hidden")

        # Press J -> unhides #explorer-parent full-width, hides center & right, focuses rail
        await pilot.press("J")
        await pilot.pause()
        assert app_narrow.explorer_places_rail is True
        assert not parent_n.has_class("hidden")
        assert parent_n.region.width > 0
        assert center_n.has_class("hidden")
        assert right_n.has_class("hidden")
        assert app_narrow.focused is parent_n
        assert "RECOMMENDED" in parent_n.render().plain
        assert seeded["onedrive"].name in parent_n.render().plain

        # Esc restores hidden #explorer-parent and focuses #explorer-center
        await pilot.press("escape")
        await pilot.pause()
        assert app_narrow.explorer_places_rail is False
        assert parent_n.has_class("hidden")
        assert not center_n.has_class("hidden")
        assert app_narrow.focused is center_n

        # Narrow Tab also resets explorer_places_rail cleanly (F-2)
        await pilot.press("J")
        await pilot.pause()
        assert app_narrow.explorer_places_rail is True
        await pilot.press("tab")
        await pilot.pause()
        assert app_narrow.explorer_places_rail is False
        assert parent_n.has_class("hidden")


@pytest.mark.asyncio
async def test_r_rail_001_height_budget_20_places_ansi_strip_and_dimmed_health(tmp_path: Path):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    clip_dir = tmp_path / "clip_target"
    clip_dir.mkdir()

    many_places: list[SmartPlace] = []
    for i in range(20):
        d = tmp_path / f"place_{i:02d}"
        d.mkdir()
        if i == 0:
            lbl = "OneDrive\x1b]52;c;dGVzdA==\x1b\\\x1b[31mEvil\x1b[0m\nLine"
            badge = "[1D]\x9b2J"
        else:
            lbl = f"Project_{i:02d}"
            badge = "[GIT]"
        many_places.append(
            SmartPlace(label=lbl, path=str(d), source="known" if i == 0 else "repo", badge=badge, score=40.0 - i)
        )

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, palette_name="corgi")
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.smart_places = tuple(many_places)
        app.clipboard_jump_path = ClipboardPath(
            path=str(clip_dir), target_dir=str(clip_dir), is_file=False, is_remote=False
        )
        app.explorer_anchors = (
            AnchorRoot(label="Home", path=str(tmp_path), kind="home", is_remote=False),
            AnchorRoot(label="Z:", path=r"\\nas\share", kind="drive", is_remote=True),
        )
        app.explorer_places_rail = True
        app.refresh_surfaces()
        await pilot.pause()

        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        rendered = parent_pane.render()
        plain = rendered.plain
        lines = plain.splitlines()
        h = max(6, parent_pane.content_size.height or 24)

        # T-108 & F-3: 20 Smart Places NEVER clip DRIVES off the bottom; height bounded strictly
        assert len(lines) <= h, f"Places rail overflowed viewport height {h}: got {len(lines)} lines"
        assert "[CLIPBOARD]" in lines[0]
        assert "RECOMMENDED" in plain
        assert "[1D]" in plain
        assert "DRIVES" in plain, f"DRIVES section clipped with 20 Smart Places:\n{plain}"
        assert any("Home" in ln or "Z:" in ln for ln in lines), f"No drive rows visible:\n{plain}"
        assert any("NET" in ln for ln in lines if "Z:" in ln)
        _assert_no_terminal_escapes(plain)

        # T-109: cached denied and offline Smart Places render in dimmed locked gray with LOCKED / OFFLINE
        ok_p = tmp_path / "ok_place"
        denied_p = tmp_path / "denied_place"
        offline_p = tmp_path / "offline_place"
        for p in (ok_p, denied_p, offline_p):
            p.mkdir()
        app.clipboard_jump_path = None
        app.smart_places = (
            SmartPlace("OkPlace", str(ok_p), "repo", "[GIT]", 30.0, False),
            SmartPlace("DeniedPlace", str(denied_p), "repo", "[GIT]", 25.0, False),
            SmartPlace("OfflinePlace", str(offline_p), "vscode", "[VS]", 20.0, True),
        )
        app.health_cache.set(str(denied_p), "denied")
        app.health_cache.set(str(offline_p), "offline")
        app.refresh_surfaces()
        await pilot.pause()

        rendered_corgi = parent_pane.render()
        assert "LOCKED" in rendered_corgi.plain
        assert "OFFLINE" in rendered_corgi.plain
        assert _fg_hex(rendered_corgi, "LOCKED") == _LOCKED_GRAY_BY_PALETTE["corgi"]
        assert _fg_hex(rendered_corgi, "OFFLINE") == _LOCKED_GRAY_BY_PALETTE["corgi"]

        # Light theme (ledger) uses WCAG contrast-safe #756F63
        app.palette_name = "ledger"
        rendered_ledger = parent_pane.render()
        assert _fg_hex(rendered_ledger, "LOCKED") == _LOCKED_GRAY_BY_PALETTE["ledger"]
        assert _fg_hex(rendered_ledger, "OFFLINE") == _LOCKED_GRAY_BY_PALETTE["ledger"]


@pytest.mark.asyncio
async def test_r_rail_001_places_rail_items_zero_fs_io_dedup_and_unc_health(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    clip_dir = tmp_path / "clip_dir"
    pinned_dir = tmp_path / "pinned_dir"
    dismissed_dir = tmp_path / "dismissed_dir"
    ok_dir = tmp_path / "ok_dir"
    for d in (clip_dir, pinned_dir, dismissed_dir, ok_dir):
        d.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(pinned_dir), label="AlreadyPinned")
    store.dismiss_place(str(dismissed_dir))

    unc_base = r"\\nas-rail\share\proj"
    unc_trailing = unc_base + "\\"
    unc_denied_base = r"\\nas-rail\share\locked"
    unc_denied_trailing = unc_denied_base + "/"

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # Ensure bookmarks are loaded into memory before asserting zero FS I/O
        _ = app.bookmarks.pins
        _ = app.bookmarks.dismissed_places

        app.clipboard_jump_path = ClipboardPath(str(clip_dir), str(clip_dir), False, False)
        app.smart_places = (
            SmartPlace("AlreadyPinned", str(pinned_dir), "repo", "[GIT]", 50.0, False),
            SmartPlace("WasDismissed", str(dismissed_dir), "repo", "[GIT]", 45.0, False),
            SmartPlace("LocalOk\x1b[31m\nBad", str(ok_dir), "repo", "[GIT]\x1b[0m", 40.0, False),
            SmartPlace("RemoteOff", unc_trailing, "vscode", "[VS]", 35.0, True),
            SmartPlace("RemoteDenied", unc_denied_trailing, "vscode", "[VS]", 30.0, True),
        )
        app.explorer_anchors = (
            AnchorRoot(label="Home", path=str(tmp_path), kind="home", is_remote=False),
            AnchorRoot(label="Root", path=os.path.abspath(os.sep), kind="root", is_remote=False),
        )
        app.health_cache.set(unc_base, "offline")
        app.health_cache.set(unc_denied_base, "denied")

        # Trap all synchronous FS I/O strictly around explorer_places_rail_items()
        def _forbid(*args, **kwargs):
            raise AssertionError(f"explorer_places_rail_items performed sync FS I/O: {args!r} {kwargs!r}")

        with monkeypatch.context() as mp:
            mp.setattr(os, "stat", _forbid)
            mp.setattr(os, "scandir", _forbid)
            mp.setattr(os.path, "isdir", _forbid)
            mp.setattr(Path, "is_dir", _forbid)
            mp.setattr(fs_safe_mod, "probe_dir_access", _forbid)
            if hasattr(app_mod, "probe_dir_access"):
                mp.setattr(app_mod, "probe_dir_access", _forbid)
            # T-120 + F-6: 1 clipboard + 3 filtered places + 2 drives = 6 ordered tuples, zero FS I/O
            items = app.explorer_places_rail_items()
        assert len(items) == 6, f"Expected 6 ordered items (pinned/dismissed filtered), got {items!r}"
        assert [it[0] for it in items] == ["clipboard", "place", "place", "place", "drive", "drive"]
        assert items[0][2] == str(clip_dir) and items[0][3] == "[CLIPBOARD]"

        # Pinned and dismissed Smart Places excluded in-memory
        returned_paths = {it[2] for it in items}
        assert str(pinned_dir) not in returned_paths
        assert str(dismissed_dir) not in returned_paths

        # Sanitized labels/badges and UNC trailing-slash cached health fallback
        _assert_no_terminal_escapes(items[1][1])
        _assert_no_terminal_escapes(items[1][3])
        assert "\n" not in items[1][1]
        assert items[1][4] == "ok"
        assert items[2][2] == unc_trailing and items[2][4] == "offline" and items[2][5] is True
        assert items[3][2] == unc_denied_trailing and items[3][4] == "denied" and items[3][5] is True


@pytest.mark.asyncio
async def test_r_rail_001_root_directory_shows_places_rail_and_j_focuses_rail(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    _folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    fs_root = os.path.abspath(os.sep)

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.explorer_jump_to_dir(fs_root)
        await _wait_workers(app, pilot)

        assert app.explorer_parent_dir is None
        assert app.explorer_places_rail is False
        assert app.explorer_is_places_rail_active() is True

        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        center_pane = app.query_one("#explorer-center", MillerCurrentPane)
        plain = parent_pane.render().plain
        assert "RECOMMENDED" in plain
        assert "DRIVES" in plain
        assert plain.index("RECOMMENDED") < plain.index("DRIVES")

        # F-5: at filesystem root, pressing J focuses #explorer-parent and logs root notice
        center_pane.focus()
        await pilot.pause()
        ev_before = len(app.event_log.entries)
        await pilot.press("J")
        await pilot.pause()

        assert app.focused is parent_pane
        assert app.explorer_is_places_rail_active() is True
        new_msgs = [msg.casefold() for _, _, msg in app.event_log.entries[ev_before:]]
        assert any("root" in m or "places" in m for m in new_msgs), f"Expected root notice, got {new_msgs!r}"


# ---------------------------------------------------------------------------
# R-RAIL-002: Smart Places left rail navigation, auto-skip, and click jump
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_rail_002_cursor_auto_skip_clamping_home_end_and_all_blocked(tmp_path: Path):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    d0 = tmp_path / "p_ok0"
    d1 = tmp_path / "p_off1"
    d2 = tmp_path / "p_den2"
    d3 = tmp_path / "p_ok3"
    for d in (d0, d1, d2, d3):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.clipboard_jump_path = None
        app.explorer_anchors = ()
        app.smart_places = (
            SmartPlace("OkZero", str(d0), "repo", "[GIT]", 40.0, False),
            SmartPlace("OfflineOne", str(d1), "repo", "[GIT]", 35.0, False),
            SmartPlace("DeniedTwo", str(d2), "repo", "[GIT]", 30.0, False),
            SmartPlace("OkThree", str(d3), "repo", "[GIT]", 25.0, False),
        )
        app.health_cache.set(str(d1), "offline")
        app.health_cache.set(str(d2), "denied")

        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_places_rail is True
        assert app.focused is app.query_one("#explorer-parent", MillerParentPane)
        assert app.explorer_places_cursor == 0

        # T-121: down skips offline (1) and denied (2) and lands on 3
        await pilot.press("down")
        await pilot.pause()
        assert app.explorer_places_cursor == 3

        # F-5: clamped at end (does NOT wrap around to 0)
        await pilot.press("down")
        await pilot.pause()
        assert app.explorer_places_cursor == 3

        # Up skips 2 and 1 and lands on 0
        await pilot.press("up")
        await pilot.pause()
        assert app.explorer_places_cursor == 0

        # F-5: clamped at start (does NOT wrap around to 3)
        await pilot.press("up")
        await pilot.pause()
        assert app.explorer_places_cursor == 0

        # End / Home and G / g jump to last / first accessible row
        await pilot.press("end")
        await pilot.pause()
        assert app.explorer_places_cursor == 3
        await pilot.press("home")
        await pilot.pause()
        assert app.explorer_places_cursor == 0
        await pilot.press("G")
        await pilot.pause()
        assert app.explorer_places_cursor == 3
        await pilot.press("g")
        await pilot.pause()
        assert app.explorer_places_cursor == 0

        # All-inaccessible case -> cursor becomes -1 and logs warning
        app.health_cache.set(str(d0), "offline")
        app.health_cache.set(str(d3), "denied")
        ev_before = len(app.event_log.entries)
        await pilot.press("down")
        await pilot.pause()
        assert app.explorer_places_cursor == -1
        assert any(sev == "warning" for _, sev, _ in app.event_log.entries[ev_before:])


@pytest.mark.asyncio
async def test_r_rail_002_click_offline_or_denied_row_silently_ignored(tmp_path: Path):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    ok_d = tmp_path / "click_ok"
    off_d = tmp_path / "click_off"
    den_d = tmp_path / "click_den"
    for d in (ok_d, off_d, den_d):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.clipboard_jump_path = None
        app.smart_places = (
            SmartPlace("ClickOk", str(ok_d), "repo", "[GIT]", 40.0, False),
            SmartPlace("ClickOff", str(off_d), "repo", "[GIT]", 35.0, False),
            SmartPlace("ClickDen", str(den_d), "repo", "[GIT]", 30.0, False),
        )
        app.health_cache.set(str(off_d), "offline")
        app.health_cache.set(str(den_d), "denied")

        await pilot.press("J")
        await pilot.pause()
        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        lines = parent_pane.render().plain.splitlines()
        off_y = next((i for i, ln in enumerate(lines) if "OFFLINE" in ln and "ClickO" in ln), None)
        den_y = next((i for i, ln in enumerate(lines) if "LOCKED" in ln and "ClickD" in ln), None)
        assert off_y is not None, f"Cached offline Smart Place row missing from Places rail:\n{lines}"
        assert den_y is not None, f"Cached denied Smart Place row missing from Places rail:\n{lines}"
        assert "OFFLINE" in lines[off_y]
        assert "LOCKED" in lines[den_y]

        # T-110 negative control: clicking offline or denied row leaves dir, cursor, and event_log unchanged
        dir_before = norm_key(app.explorer_dir)
        cursor_before = app.explorer_places_cursor
        ev_before = app.event_log.total_events

        await pilot.click("#explorer-parent", offset=(3, off_y))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == dir_before
        assert app.explorer_places_cursor == cursor_before
        assert app.event_log.total_events == ev_before

        await pilot.click("#explorer-parent", offset=(3, den_y))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == dir_before
        assert app.explorer_places_cursor == cursor_before
        assert app.event_log.total_events == ev_before


@pytest.mark.asyncio
async def test_r_rail_002_enter_and_click_accessible_smart_place_jumps_and_closes_rail(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    _folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert len(app.smart_places) >= 2

        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        center_pane = app.query_one("#explorer-center", MillerCurrentPane)

        # T-122 & T-127: Enter on highlighted accessible Smart Place jumps Explorer and closes J toggle
        await pilot.press("J")
        await pilot.pause()
        items = app.explorer_places_rail_items()
        first_item = items[app.explorer_places_cursor]
        assert first_item[0] == "place" and first_item[4] == "ok"

        await pilot.press("enter")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(first_item[2])
        assert app.explorer_places_rail is False
        assert app.focused is center_pane

        # Click on a second accessible Smart Place also jumps Explorer, closes J toggle, focuses center
        await pilot.press("J")
        await pilot.pause()
        items2 = app.explorer_places_rail_items()
        other_place = next(
            it for it in items2 if it[0] == "place" and it[4] == "ok" and norm_key(it[2]) != norm_key(first_item[2])
        )
        lines = parent_pane.render().plain.splitlines()
        target_y = next((i for i, ln in enumerate(lines) if other_place[1] in ln), None)
        assert target_y is not None, f"Expected Smart Place {other_place[1]!r} in Places rail:\n{lines}"

        await pilot.click("#explorer-parent", offset=(3, target_y))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(other_place[2])
        assert app.explorer_places_rail is False
        assert app.focused is center_pane


@pytest.mark.asyncio
async def test_r_rail_002_activate_chmod_000_target_refused_and_cached_denied(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _isolate_operator_state: tuple[Path, Path],
):
    cleanup: list[Path] = []
    _folio_home, user_home = _isolate_operator_state
    seeded = _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    locked_target = seeded["git"]

    try:
        app = _make_app(tmp_path, initial_path=sub_a, explore=True)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            found = await _wait_for_smart_place(app, pilot, locked_target)
            assert found, (
                f"Expected seeded Smart Place {locked_target} in app.smart_places; "
                f"got {[p.path for p in app.smart_places]!r}"
            )

            # Lock the discovered place AFTER discovery via real chmod 0o000
            _setup_denied_dir(locked_target, monkeypatch, cleanup)

            await pilot.press("J")
            await pilot.pause()
            items = app.explorer_places_rail_items()
            for _ in range(len(items)):
                if norm_key(items[app.explorer_places_cursor][2]) == norm_key(str(locked_target)):
                    break
                await pilot.press("down")
                await pilot.pause()
            assert norm_key(items[app.explorer_places_cursor][2]) == norm_key(str(locked_target))

            dir_before = norm_key(app.explorer_dir)
            ev_before = len(app.event_log.entries)
            await pilot.press("enter")
            await _wait_workers(app, pilot)

            assert norm_key(app.explorer_dir) == dir_before
            assert app.health_cache.get(str(locked_target)) == "denied"
            assert any(sev == "warning" for _, sev, _ in app.event_log.entries[ev_before:])

            parent_pane = app.query_one("#explorer-parent", MillerParentPane)
            rendered = parent_pane.render()
            assert "LOCKED" in rendered.plain
            assert _fg_hex(rendered, "LOCKED") == _LOCKED_GRAY_BY_PALETTE["corgi"]
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-RAIL-003: One-key pin graduation from Smart Places rail
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_rail_003_pin_smart_place_graduates_removes_updates_dock_and_archive_fallback(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    bm_file = folio_home / "bookmarks.json"
    arch_dir = tmp_path / "archived_sample"
    arch_dir.mkdir()
    seed_store = BookmarkStore(storage_path=bm_file)
    seed_store.pin(str(arch_dir), label="ArchSample")
    seed_store.toggle_archive(str(arch_dir))

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert len(app.smart_places) >= 2

        await pilot.press("J")
        await pilot.pause()
        items = app.explorer_places_rail_items()
        sp1 = items[app.explorer_places_cursor]
        assert sp1[0] == "place"

        # T-112 & T-123 negative control: pressing p graduates highlighted Smart Place into bookmarks
        await pilot.press("p")
        await _wait_workers(app, pilot)

        assert app.bookmarks.is_pinned(sp1[2]), "Negative control: pressing p failed to pin highlighted Smart Place"
        assert BookmarkStore(storage_path=bm_file).is_pinned(sp1[2])
        assert norm_key(sp1[2]) not in {norm_key(p.path) for p in app.smart_places}
        assert sp1[1] in app.query_one("#dock", QuickDock).render().plain

        # F-6: ARCHIVE_GROUP active group falls back cleanly to DEFAULT_GROUP
        app.active_group = ARCHIVE_GROUP
        items_after = app.explorer_places_rail_items()
        sp2 = items_after[app.explorer_places_cursor]
        assert sp2[0] == "place" and norm_key(sp2[2]) != norm_key(sp1[2])

        await pilot.press("p")
        await _wait_workers(app, pilot)
        assert app.bookmarks.is_pinned(sp2[2])
        assert app.bookmarks.group_for_path(sp2[2]) == DEFAULT_GROUP
        assert app.active_group == DEFAULT_GROUP
        assert norm_key(sp2[2]) not in {norm_key(p.path) for p in app.smart_places}


@pytest.mark.asyncio
async def test_r_rail_003_pin_slot_limit_chmod_000_refusal_and_non_place_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _isolate_operator_state: tuple[Path, Path],
):
    cleanup: list[Path] = []
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    bm_file = folio_home / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    slot_dirs: list[Path] = []
    for idx in range(MAX_PINS_PER_GROUP):
        sd = tmp_path / f"slot_{idx}"
        sd.mkdir()
        slot_dirs.append(sd)
        store.pin(str(sd), label=f"Slot{idx}", group=DEFAULT_GROUP)

    try:
        app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            await pilot.press("J")
            await pilot.pause()

            items = app.explorer_places_rail_items()
            sp = items[app.explorer_places_cursor]
            assert sp[0] == "place"

            # 1. Full 9-slot group triggers ValueError -> warning logged, place stays unpinned
            ev_before = len(app.event_log.entries)
            await pilot.press("p")
            await _wait_workers(app, pilot)
            assert not app.bookmarks.is_pinned(sp[2])
            assert norm_key(sp[2]) in {norm_key(p.path) for p in app.smart_places}
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before:])

            # 2. Free one slot, lock Smart Place via chmod 0o000 -> refused without pinning
            app.bookmarks.unpin(str(slot_dirs[0]))
            _setup_denied_dir(Path(sp[2]), monkeypatch, cleanup)
            ev_before_denied = len(app.event_log.entries)
            await pilot.press("p")
            await _wait_workers(app, pilot)
            assert not app.bookmarks.is_pinned(sp[2])
            assert app.health_cache.get(sp[2]) == "denied"
            assert any(sev == "warning" for _, sev, _ in app.event_log.entries[ev_before_denied:])

            # 3. Non-place Drive row -> logs non-crashing notice and mutates zero pins
            await pilot.press("end")
            await pilot.pause()
            items_end = app.explorer_places_rail_items()
            assert items_end[app.explorer_places_cursor][0] == "drive"
            pins_before = len(app.bookmarks.pins)
            ev_before_drv = len(app.event_log.entries)
            await pilot.press("p")
            await pilot.pause()
            assert len(app.bookmarks.pins) == pins_before
            assert len(app.event_log.entries) > ev_before_drv
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_rail_003_p_outside_places_rail_falls_back_to_pin_toggle(tmp_path: Path):
    assert hasattr(MillerParentPane, "action_pin_place"), "MillerParentPane.action_pin_place missing"
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.explorer_places_rail is False
        assert app.explorer_is_places_rail_active() is False

        app.query_one("#explorer-parent", MillerParentPane).focus()
        await pilot.pause()
        assert not app.bookmarks.is_pinned(str(sub_a))

        await pilot.press("p")
        await _wait_workers(app, pilot)
        assert app.bookmarks.is_pinned(str(sub_a))

        await pilot.press("p")
        await _wait_workers(app, pilot)
        assert not app.bookmarks.is_pinned(str(sub_a))


# ---------------------------------------------------------------------------
# R-RAIL-004: One-key permanent dismissal and restoration of Smart Places
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_rail_004_dismiss_x_persists_to_disk_removes_and_clamps_cursor(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    bm_file = folio_home / "bookmarks.json"

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert len(app.smart_places) >= 2

        await pilot.press("J")
        await pilot.pause()
        items = app.explorer_places_rail_items()
        sp = items[app.explorer_places_cursor]
        assert sp[0] == "place"

        # T-113 & T-124 negative control: x persists dismissal to disk, removes from rail, clamps cursor
        await pilot.press("x")
        await _wait_workers(app, pilot)

        assert app.bookmarks.is_dismissed(sp[2])
        reloaded = BookmarkStore(storage_path=bm_file)
        assert reloaded.is_dismissed(sp[2]), "Negative control: dismissal was not persisted to bookmarks.json"
        assert norm_key(sp[2]) not in {norm_key(p.path) for p in app.smart_places}

        new_items = app.explorer_places_rail_items()
        assert norm_key(sp[2]) not in {norm_key(it[2]) for it in new_items if it[0] == "place"}
        assert 0 <= app.explorer_places_cursor < len(new_items)
        assert new_items[app.explorer_places_cursor][4] == "ok"


@pytest.mark.asyncio
async def test_r_rail_004_x_non_place_notice_and_outside_rail_reveal_fm_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _isolate_operator_state: tuple[Path, Path],
):
    assert hasattr(MillerParentPane, "action_dismiss_place"), "MillerParentPane.action_dismiss_place missing"
    _folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    reveal_calls: list[str] = []

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    monkeypatch.setattr(app, "action_reveal_fm", lambda: reveal_calls.append("reveal"))

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        # 1. Inside Places rail on a Drive row: logs info notice, zero dismissals, zero reveal_fm
        await pilot.press("J")
        await pilot.pause()
        await pilot.press("end")
        await pilot.pause()
        items = app.explorer_places_rail_items()
        assert items[app.explorer_places_cursor][0] == "drive"

        ev_before = len(app.event_log.entries)
        await pilot.press("x")
        await pilot.pause()
        assert app.bookmarks.dismissed_places == []
        assert reveal_calls == []
        assert len(app.event_log.entries) > ev_before

        # 2. Outside Places rail on #explorer-parent: falls back to action_reveal_fm
        await pilot.press("J")
        await pilot.pause()
        assert app.explorer_is_places_rail_active() is False
        app.query_one("#explorer-parent", MillerParentPane).focus()
        await pilot.pause()

        await pilot.press("x")
        await pilot.pause()
        assert reveal_calls == ["reveal"]
        assert app.bookmarks.dismissed_places == []


@pytest.mark.asyncio
async def test_r_rail_004_dismiss_smart_place_idempotency_and_invalid_path(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    bm_file = folio_home / "bookmarks.json"

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.smart_places
        target = app.smart_places[0].path

        # T-132: first dismissal persists, removes from smart_places, returns True
        assert app.dismiss_smart_place(target) is True
        assert BookmarkStore(storage_path=bm_file).is_dismissed(target)
        assert norm_key(target) not in {norm_key(p.path) for p in app.smart_places}

        # Duplicate and invalid path return False cleanly
        assert app.dismiss_smart_place(target) is False
        assert app.dismiss_smart_place("bad\x00path") is False


@pytest.mark.asyncio
async def test_r_rail_004_restore_dismissed_places_and_command_palette(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    bm_file = folio_home / "bookmarks.json"

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert len(app.smart_places) >= 2

        # Dismiss 2 real Smart Places via Places rail `x`
        await pilot.press("J")
        await pilot.pause()
        dismissed_targets: list[str] = []
        for _ in range(2):
            items = app.explorer_places_rail_items()
            cur = items[app.explorer_places_cursor]
            assert cur[0] == "place"
            dismissed_targets.append(cur[2])
            await pilot.press("x")
            await _wait_workers(app, pilot)
        assert len(app.bookmarks.dismissed_places) == 2

        # Command palette registers restore, places rail toggle, and clipboard jump
        provider = FolioCommands(app.screen)
        cmd_items = provider._items()
        callbacks = {cb for _title, _help, cb in cmd_items}
        assert getattr(app, "action_restore_dismissed_places", None) in callbacks
        assert getattr(app, "action_toggle_explorer_places_rail", None) in callbacks
        assert getattr(app, "action_jump_clipboard_path", None) in callbacks

        restore_cb = next(
            cb for _title, _help, cb in cmd_items if cb == app.action_restore_dismissed_places
        )

        # T-125: invoking restore clears persisted dismissals, bumps places_generation, and re-discovers places
        gen_before = app.places_generation
        restore_cb()
        await _wait_workers(app, pilot)

        assert app.bookmarks.dismissed_places == []
        assert BookmarkStore(storage_path=bm_file).dismissed_places == []
        assert app.places_generation > gen_before
        restored_keys = {norm_key(p.path) for p in app.smart_places}
        for dt in dismissed_targets:
            assert norm_key(dt) in restored_keys, f"Restored place {dt} missing after discovery refresh"


# ---------------------------------------------------------------------------
# R-CLIP-001: Inline Clipboard path jump chip and Alt+V Explorer jump
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_clip_001_chip_rendered_sanitized_no_workbench_mount_leak_and_click_jumps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    clip_dir = tmp_path / "clip_jump_dest"
    clip_dir.mkdir()

    read_calls: list[str] = []

    def _fake_read_clip(self) -> str | None:
        read_calls.append("read")
        return str(clip_dir)

    monkeypatch.setattr(FolioApp, "_read_clipboard_safe", _fake_read_clip)

    # F-7: Workbench startup (explore=False) must NOT probe desktop clipboard on mount
    app = _make_app(tmp_path, initial_path=sub_a, explore=False)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert read_calls == [], f"Workbench on_mount read clipboard unexpectedly: {read_calls!r}"

        # Entering Explorer refreshes clipboard_jump_path
        await pilot.press("f")
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer"
        assert app.clipboard_jump_path is not None
        assert norm_key(app.clipboard_jump_path.target_dir) == norm_key(str(clip_dir))

        # Negative control + T-108: Places rail renders [CLIPBOARD] chip at top row
        await pilot.press("J")
        await pilot.pause()
        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        lines = parent_pane.render().plain.splitlines()
        assert "[CLIPBOARD]" in lines[0], f"Negative control: [CLIPBOARD] chip missing at top:\n{lines}"

        # Sanitization check for malicious ANSI/OSC/newline clipboard strings in rendered target_dir (F-15)
        saved_clip = app.clipboard_jump_path
        app.clipboard_jump_path = ClipboardPath(
            path=f"{clip_dir}\x1b]52;c;dGVzdA==\x1b\\\x1b[31m\nBad",
            target_dir=f"{clip_dir}\x1b]52;c;dGVzdA==\x1b\\\x1b[31m\nEvilTarget",
            is_file=False,
            is_remote=False,
        )
        sanitized_chip_line = parent_pane.render().plain.splitlines()[0]
        assert "[CLIPBOARD]" in sanitized_chip_line
        assert "Target" in sanitized_chip_line
        _assert_no_terminal_escapes(sanitized_chip_line)
        app.clipboard_jump_path = saved_clip
        app.refresh_surfaces()
        await pilot.pause()

        # T-111: clicking [CLIPBOARD] chip row jumps Explorer to target_dir and focuses center
        await pilot.click("#explorer-parent", offset=(3, 0))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(clip_dir))
        assert app.explorer_places_rail is False
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)


@pytest.mark.asyncio
async def test_r_clip_001_alt_v_jumps_to_folder_and_file_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    folder_target = tmp_path / "alt_v_folder"
    file_parent = tmp_path / "alt_v_file_parent"
    folder_target.mkdir()
    file_parent.mkdir()
    copied_file = file_parent / "calibration.s19"
    copied_file.write_text("S0030000FC\n", encoding="utf-8")

    clip_state = [str(folder_target)]
    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    monkeypatch.setattr(app, "_read_clipboard_safe", lambda: clip_state[0])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.explorer_places_rail is False

        # T-126: Alt+V jumps Explorer directly to clipboard folder target
        await pilot.press("alt+v")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(folder_target))

        # Copied regular file path resolves to its parent directory on Alt+V
        clip_state[0] = str(copied_file)
        await pilot.press("alt+v")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(file_parent))


@pytest.mark.asyncio
async def test_r_clip_001_alt_v_recomputes_when_clipboard_changes_to_non_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    stale_dir = tmp_path / "stale_clip_dir"
    stale_dir.mkdir()

    clip_state = [str(stale_dir)]
    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    monkeypatch.setattr(app, "_read_clipboard_safe", lambda: clip_state[0])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("J")
        await pilot.pause()
        assert app.clipboard_jump_path is not None
        await pilot.press("J")
        await pilot.pause()

        # F-7: raw clipboard becomes non-path text -> Alt+V recomputes to None and refuses stale jump
        clip_state[0] = "ticket #4821: please inspect torque map"
        ev_before = len(app.event_log.entries)
        await pilot.press("alt+v")
        await _wait_workers(app, pilot)

        assert app.clipboard_jump_path is None
        assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
        assert len(app.event_log.entries) > ev_before


@pytest.mark.asyncio
async def test_r_clip_001_alt_v_refuses_chmod_000_offline_clears_stale_and_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    locked_dir = tmp_path / "clip_locked"
    gone_dir = tmp_path / "clip_gone"
    valid_dir = tmp_path / "clip_valid"
    locked_dir.mkdir()
    gone_dir.mkdir()
    valid_dir.mkdir()

    clip_state: list[str | None] = [str(locked_dir)]
    try:
        app = _make_app(tmp_path, initial_path=sub_a, explore=True)
        monkeypatch.setattr(app, "_read_clipboard_safe", lambda: clip_state[0])

        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)

            # 1a. Stale cached chmod 0o000 clipboard_jump_path (when raw read returns None) refused,
            #     clears target, caches denied, and logs warning
            app.clipboard_jump_path = ClipboardPath(str(locked_dir), str(locked_dir), False, False)
            clip_state[0] = None
            _setup_denied_dir(locked_dir, monkeypatch, cleanup)
            ev_before_lock = len(app.event_log.entries)
            await pilot.press("alt+v")
            await _wait_workers(app, pilot)

            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
            assert app.clipboard_jump_path is None
            assert app.health_cache.get(str(locked_dir)) == "denied"
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before_lock:])

            # 1b. Live clipboard returning chmod 0o000 path also refuses cleanly and leaves target None
            clip_state[0] = str(locked_dir)
            ev_before_live_lock = len(app.event_log.entries)
            await pilot.press("alt+v")
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
            assert app.clipboard_jump_path is None
            assert len(app.event_log.entries) > ev_before_live_lock

            # 2. Deleted / offline clipboard target refused and clears stale target
            app.clipboard_jump_path = ClipboardPath(str(gone_dir), str(gone_dir), False, False)
            clip_state[0] = None  # Simulate stale cached clipboard_jump_path when backend returns None
            gone_dir.rmdir()
            ev_before_gone = len(app.event_log.entries)
            await pilot.press("alt+v")
            await _wait_workers(app, pilot)

            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
            assert app.clipboard_jump_path is None
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before_gone:])

            # 3. Input focus guard blocks Alt+V
            clip_state[0] = str(valid_dir)
            await pilot.press("slash")
            await pilot.pause()
            assert isinstance(app.focused, Input)
            await pilot.press("alt+v")
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))

            # 4. ModalScreen guard blocks Alt+V
            await pilot.press("escape")
            await pilot.pause()
            await pilot.press("question_mark")
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            await pilot.press("alt+v")
            await _wait_workers(app, pilot)
            assert isinstance(app.screen, HelpModal)
            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-LEG-001: Context-aware Places rail key legend and help registration
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (120, 34)])
async def test_r_leg_001_places_rail_legend_single_line_width_root_and_marked_exempt(
    tmp_path: Path,
    size: tuple[int, int],
    _isolate_operator_state: tuple[Path, Path],
):
    _folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    sample_file = sub_a / "torque_notes.txt"
    fs_root = os.path.abspath(os.sep)

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=size, notifications=False) as pilot:
        await _wait_workers(app, pilot)

        await pilot.press("J")
        await pilot.pause()
        assert app.focused is app.query_one("#explorer-parent", MillerParentPane)

        legend = app.query_one("#key-legend", KeyLegendBar)
        rendered = legend.render()
        plain = rendered.plain
        max_w = legend.content_size.width or size[0]

        # T-114 negative control + F-4 single-line width invariant
        assert "\n" not in plain
        assert rendered.cell_len <= max_w, f"Legend overflowed {max_w} cols at {size}: {rendered.cell_len} ({plain!r})"
        for hint in ("Jump", "Pin", "Hide", "Parent"):
            assert hint in plain, f"Missing Places rail hint {hint!r} at {size}: {plain!r}"

        # F-4: focused Places rail is exempt from marked.count > 0 override
        from folio.models import Entry

        app.marked.toggle(
            Entry(
                uid=norm_key(str(sample_file)),
                name=sample_file.name,
                kind="file",
                path=str(sample_file),
                size=10,
                filetype="TXT",
            ),
            str(sub_a),
        )
        assert app.marked.count == 1
        app.refresh_key_legend()
        await pilot.pause()
        rendered_marked = legend.render()
        assert "\n" not in rendered_marked.plain
        assert rendered_marked.cell_len <= max_w
        for hint in ("Jump", "Pin", "Hide", "Parent"):
            assert hint in rendered_marked.plain, (
                f"marked_n > 0 hijacked focused Places rail legend at {size}: {rendered_marked.plain!r}"
            )
        app.marked.clear()

        # F-5: at filesystem root (explorer_parent_dir is None) on wide viewport, legend shows Center instead of Parent
        if size[0] >= 96:
            app.explorer_jump_to_dir(fs_root)
            await _wait_workers(app, pilot)
            assert app.explorer_parent_dir is None
            app.query_one("#explorer-parent", MillerParentPane).focus()
            await pilot.pause()
            rendered_root = legend.render()
            assert "\n" not in rendered_root.plain
            assert rendered_root.cell_len <= max_w
            for hint in ("Jump", "Pin", "Hide", "Center"):
                assert hint in rendered_root.plain, (
                    f"Expected {hint!r} at root Places rail ({size}): {rendered_root.plain!r}"
                )


@pytest.mark.asyncio
@pytest.mark.parametrize("size", [(80, 24), (104, 24), (120, 34)])
async def test_r_leg_001_explorer_browse_legend_shows_j_places_and_ctrl_l_path(
    tmp_path: Path,
    size: tuple[int, int],
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=size, notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer"
        assert app.explorer_places_rail is False
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)

        legend = app.query_one("#key-legend", KeyLegendBar)
        rendered = legend.render()
        plain = rendered.plain
        max_w = legend.content_size.width or size[0]

        assert "\n" not in plain
        assert rendered.cell_len <= max_w, f"Browse legend overflowed {max_w} cols at {size}: {rendered.cell_len}"
        assert "J" in plain and "Places" in plain, f"Missing J Places hint at {size}: {plain!r}"
        assert "^L" in plain and "Path" in plain, f"Missing ^L Path hint at {size}: {plain!r}"


@pytest.mark.asyncio
async def test_r_leg_001_keymap_sections_bindings_and_help_modal_register_j_and_alt_v(tmp_path: Path):
    # 1. FolioApp.BINDINGS registers J and alt+v
    bindings_by_key = {b.key: b.action for b in FolioApp.BINDINGS}
    assert bindings_by_key.get("J") == "toggle_explorer_places_rail"
    assert bindings_by_key.get("alt+v") == "jump_clipboard_path"

    # 2. KEYMAP_SECTIONS registers toggle_explorer_places_rail & jump_clipboard_path with live actions (F-9)
    keymap_rows = [
        (section_title, key_lbl, desc, action_name)
        for section_title, _role, rows in KEYMAP_SECTIONS
        for key_lbl, desc, action_name in rows
    ]
    by_action = {action_name: (key_lbl, desc) for _sec, key_lbl, desc, action_name in keymap_rows}
    assert "toggle_explorer_places_rail" in by_action, "toggle_explorer_places_rail missing from KEYMAP_SECTIONS"
    assert by_action["toggle_explorer_places_rail"][0].strip() == "J"
    assert "jump_clipboard_path" in by_action, "jump_clipboard_path missing from KEYMAP_SECTIONS"
    assert "alt+v" in by_action["jump_clipboard_path"][0].casefold()

    owners = (FolioApp, FolioTree, QuickDock)
    for section_title, key_lbl, _desc, action_name in keymap_rows:
        method = f"action_{action_name}"
        assert any(hasattr(cls, method) for cls in owners), (
            f"Phantom KEYMAP_SECTIONS entry in {section_title!r}: {key_lbl!r} -> {method}"
        )

    # 3. HelpModal renders both J Places rail and Alt+V clipboard jump
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        help_plain = _plain_text(app.screen.query_one("#help-body").render())
        assert "Places rail" in help_plain or "Places" in help_plain
        assert "Alt+V" in help_plain and "clipboard" in help_plain.casefold()


# ---------------------------------------------------------------------------
# R-HUB-001: Recommended #auto Smart Places in Workspace Hub
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_hub_001_ctrl_o_auto_chip_filter_dedup_and_enter_routing(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    seeded = _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    work_dir = tmp_path / "work_pinned"
    work_dir.mkdir()

    # Pin OneDrive and work_dir; dismiss QuickPin so only vs_proj & ecu_app remain in #auto
    bm_file = folio_home / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(seeded["onedrive"]), label="OneDrivePin", group="General")
    store.pin(str(work_dir), label="WorkPinned", group="Work")
    store.dismiss_place(str(seeded["qa"]))

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer"

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        modal = app.screen

        # #auto chip sits immediately after #All
        chips_plain = _static_plain(modal.query_one("#hub-chips", Static))
        assert "#All" in chips_plain and "#auto" in chips_plain, f"Missing #auto chip: {chips_plain!r}"
        assert chips_plain.index("#All") < chips_plain.index("#auto") < chips_plain.index("#Work")

        # T-115 negative control: #auto filters strictly to deduplicated non-dismissed Smart Places
        inp = modal.query_one("#hub-query", Input)
        inp.value = "#auto"
        await pilot.pause()

        ol = modal.query_one("#hub-list", OptionList)
        assert ol.option_count >= 2, f"Negative control: #auto omitted Smart Places ({ol.option_count})"
        opt_ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
        assert opt_ids == [str(i) for i in range(ol.option_count)], f"Non-index Option IDs: {opt_ids!r}"

        rows_text = _option_texts(ol)
        joined = "\n".join(rows_text)
        assert "ecu_app" in joined and "[GIT]" in joined
        assert "vs_proj" in joined and "[VS]" in joined
        assert "AUTO" in joined
        assert "OneDrivePin" not in joined and "OneDrive" not in joined
        assert "QuickPin" not in joined
        assert "WorkPinned" not in joined

        chosen_path = modal._highlighted_path()
        assert chosen_path is not None and chosen_path != "__add__"
        assert norm_key(chosen_path) in {norm_key(str(seeded["git"])), norm_key(str(seeded["vscode"]))}

        # T-128 & T-133 (F-1): Enter from #hub-query opens Smart Place in Explorer without __add__ or Workbench eject
        await pilot.press("enter")
        await _wait_workers(app, pilot)
        assert not isinstance(app.screen, ModalScreen), f"Hub opened unexpected modal: {app.screen!r}"
        assert app.view_mode == "explorer", "Confirming Hub Smart Place ejected Explorer back to Workbench"
        assert norm_key(app.explorer_dir) == norm_key(chosen_path)

        # F-1: Dual Pane B active routes Ctrl+O #auto Enter strictly to Pane B
        app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.dual_open and app.dual_active_pane == "B"
        exp_before = norm_key(app.explorer_dir)

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        app.screen.query_one("#hub-query", Input).value = "#auto"
        await pilot.pause()
        pb_target = app.screen._highlighted_path()
        assert pb_target is not None and pb_target != "__add__"

        await pilot.press("enter")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(pb_target)
        assert norm_key(app.explorer_dir) == exp_before
        assert app.focused is app.query_one("#pane-b", SecondaryFolderPane)


@pytest.mark.asyncio
async def test_r_hub_001_escape_sanitization_alt_g_auto_collision_and_80x24_fit(tmp_path: Path):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    auto_grp_dir = tmp_path / "user_auto_group_dir"
    work_grp_dir = tmp_path / "user_work_group_dir"
    evil_place_dir = tmp_path / "evil_place_dir"
    for d in (auto_grp_dir, work_grp_dir, evil_place_dir):
        d.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    # Real user group literally named "Auto" tests Alt+G cycle deduplication (F-8) & chip dedup (F-16)
    store.pin(str(auto_grp_dir), label="MyAutoPin", group="Auto")
    # Escapes in group label verify CWE-150 sanitization of user group chips & rows (F-15)
    store.pin(str(work_grp_dir), label="MyWorkPin", group="Work\x1b]52;c;ZGF0YQ==\x1b\\\x1b[31m\nEsc")

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.smart_places = (
            SmartPlace(
                label="Hub\x1b]52;c;dGVzdA==\x1b\\\x1b[31mRed\x1b[0m\nLine",
                path=str(evil_place_dir),
                source="repo",
                badge="[GIT]\x9b2J",
                score=50.0,
                is_remote=False,
            ),
        )

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        modal = app.screen

        # F-8: 5 buttons locked and all fit cleanly inside 80x24 dialog
        dialog = modal.query_one("#hub-dialog")
        buttons = list(modal.query("#modal-buttons Button"))
        assert len(buttons) == 5, f"Expected exactly 5 Hub modal buttons for 80x24 safety, got {len(buttons)}"
        assert dialog.region.right <= 80 and dialog.region.bottom <= 24
        for btn in buttons:
            assert isinstance(btn, Button)
            assert btn.region.right <= dialog.region.right, f"Button {btn.id} clipped at 80x24: {btn.region}"
            assert btn.region.bottom <= dialog.region.bottom, f"Button {btn.id} overflowed bottom: {btn.region}"

        # T-115 + F-8: chips and rows sanitize ANSI/OSC/newline escapes cleanly
        chips_plain = _static_plain(modal.query_one("#hub-chips", Static))
        assert "#All" in chips_plain and "#auto" in chips_plain
        assert chips_plain.index("#All") < chips_plain.index("#auto")
        _assert_no_terminal_escapes(chips_plain)
        assert "\n" not in chips_plain

        ol = modal.query_one("#hub-list", OptionList)
        for txt in _option_texts(ol):
            _assert_no_terminal_escapes(txt)
            assert "\n" not in txt

        # F-8: Alt+G cycle is deduplicated even with user group "Auto" and completes full loop
        inp = modal.query_one("#hub-query", Input)
        inp.value = ""
        await pilot.pause()
        visited: list[str] = []
        for _ in range(12):
            await pilot.press("alt+g")
            await pilot.pause()
            cur = inp.value.strip().casefold()
            visited.append(cur)
            if cur == "":
                break
        assert visited[-1] == "", f"Alt+G cycle stalled / failed to wrap back to empty: {visited!r}"
        non_empty = visited[:-1]
        assert "#auto" in non_empty
        assert len(non_empty) == len(set(non_empty)), f"Duplicate entries in Alt+G cycle: {visited!r}"


@pytest.mark.asyncio
async def test_r_hub_001_zero_sync_fs_io_on_uncached_remote_root_and_cached_remote_skip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    unc_pin = r"\\nas-hub-unreachable\share\docs"
    unc_off = r"\\nas-hub-offline\share\bad"
    unc_den = r"\\nas-hub-denied\share\sec"
    unc_ok = r"\\nas-hub-ok\share\good"

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    bm_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(sub_a),
                "pins": [
                    {
                        "label": "NasHubPin",
                        "path": unc_pin,
                        "group": "General",
                        "archived": False,
                        "visits": 3,
                        "last_opened": "",
                    }
                ],
                "recents": [],
                "destinations": [],
                "preferences": {},
                "recent_commands": [],
                "dismissed_places": [],
            }
        ),
        encoding="utf-8",
    )

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.health_cache.invalidate()
        assert app.health_cache.get(unc_pin) is None

        app.health_cache.set(unc_off, "offline")
        app.health_cache.set(unc_den, "denied")
        app.smart_places = (
            SmartPlace("RemoteBad", unc_off, "vscode", "[VS]", 40.0, True),
            SmartPlace("RemoteSec", unc_den, "vscode", "[VS]", 35.0, True),
            SmartPlace("RemoteGood", unc_ok, "vscode", "[VS]", 30.0, True),
        )

        orig_isdir = os.path.isdir
        orig_path_isdir = Path.is_dir
        orig_stat = os.stat
        orig_scandir = os.scandir

        def _guard_isdir(path):
            if "nas-hub-" in str(path):
                raise AssertionError(f"Sync os.path.isdir on remote path: {path}")
            return orig_isdir(path)

        def _guard_path_isdir(self):
            if "nas-hub-" in str(self):
                raise AssertionError(f"Sync Path.is_dir on remote path: {self}")
            return orig_path_isdir(self)

        def _guard_stat(path, *args, **kwargs):
            if "nas-hub-" in str(path):
                raise AssertionError(f"Sync os.stat on remote path: {path}")
            return orig_stat(path, *args, **kwargs)

        def _guard_scandir(path="."):
            if "nas-hub-" in str(os.fspath(path)):
                raise AssertionError(f"Sync os.scandir on remote path: {path}")
            return orig_scandir(path)

        with monkeypatch.context() as mp:
            mp.setattr(os.path, "isdir", _guard_isdir)
            mp.setattr(Path, "is_dir", _guard_path_isdir)
            mp.setattr(os, "stat", _guard_stat)
            mp.setattr(os, "scandir", _guard_scandir)

            await pilot.press("ctrl+o")
            await pilot.pause()
            assert isinstance(app.screen, FuzzyWorkspaceHubModal)
            modal = app.screen
            inp = modal.query_one("#hub-query", Input)
            ol = modal.query_one("#hub-list", OptionList)

            inp.value = "#auto"
            await pilot.pause()
            auto_joined = "\n".join(_option_texts(ol))
            assert "RemoteGood" in auto_joined
            assert "RemoteBad" not in auto_joined
            assert "RemoteSec" not in auto_joined

            inp.value = "#all"
            await pilot.pause()
            all_joined = "\n".join(_option_texts(ol))
            assert "NasHubPin" in all_joined
            assert "RemoteGood" in all_joined
            assert "RemoteBad" not in all_joined


@pytest.mark.asyncio
async def test_r_hub_001_confirm_chmod_000_smart_place_refused_cleanly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _isolate_operator_state: tuple[Path, Path],
):
    cleanup: list[Path] = []
    _folio_home, user_home = _isolate_operator_state
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    # Seed ONLY a single real git Smart Place so #auto highlights it immediately at index 0
    locked_repo = user_home / "Github" / "locked_ecu"
    (locked_repo / ".git").mkdir(parents=True, exist_ok=True)

    try:
        app = _make_app(tmp_path, initial_path=sub_a, explore=True)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert any(norm_key(p.path) == norm_key(str(locked_repo)) for p in app.smart_places)

            _setup_denied_dir(locked_repo, monkeypatch, cleanup)

            await pilot.press("ctrl+o")
            await pilot.pause()
            assert isinstance(app.screen, FuzzyWorkspaceHubModal)
            app.screen.query_one("#hub-query", Input).value = "#auto"
            await pilot.pause()
            highlighted = app.screen._highlighted_path()
            assert highlighted and highlighted != "__add__", f"Expected Smart Place path, got {highlighted!r}"
            assert norm_key(highlighted) == norm_key(str(locked_repo))

            ev_before = len(app.event_log.entries)
            await pilot.press("enter")
            await _wait_workers(app, pilot)

            assert app.view_mode == "explorer"
            assert norm_key(app.explorer_dir) == norm_key(str(sub_a))
            assert app.health_cache.get(str(locked_repo)) == "denied"
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before:])
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-HUB-002: Smart Place dismissal and action guards in Workspace Hub
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_hub_002_alt_x_dismisses_smart_place_and_rebuilds_hub(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    _seed_real_smart_places(user_home, tmp_path)
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    bm_file = folio_home / "bookmarks.json"

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert len(app.smart_places) >= 2

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        modal = app.screen
        modal.query_one("#hub-query", Input).value = "#auto"
        await pilot.pause()

        ol = modal.query_one("#hub-list", OptionList)
        count_before = ol.option_count
        assert count_before >= 2
        target_path = modal._highlighted_path()
        assert target_path is not None and target_path != "__add__"

        # T-116: Alt+X permanently dismisses highlighted Smart Place and rebuilds Hub list
        await pilot.press("alt+x")
        await pilot.pause()

        assert app.screen is modal, "Hub should remain open after Alt+X dismissal"
        assert app.bookmarks.is_dismissed(target_path)
        assert BookmarkStore(storage_path=bm_file).is_dismissed(target_path)
        assert norm_key(target_path) not in {norm_key(p.path) for p in app.smart_places}
        assert ol.option_count == count_before - 1


@pytest.mark.asyncio
async def test_r_hub_002_alt_a_alt_l_alt_r_on_smart_place_log_notice_without_mutating(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    folio_home, user_home = _isolate_operator_state
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)

    solo_repo = user_home / "Github" / "guard_repo"
    (solo_repo / ".git").mkdir(parents=True, exist_ok=True)
    work_dir = tmp_path / "work_keep"
    work_dir.mkdir()

    bm_file = folio_home / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(work_dir), label="WorkKeep", group="Work")

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert any(norm_key(p.path) == norm_key(str(solo_repo)) for p in app.smart_places)

        pins_before = [(norm_key(p.path), p.group, p.archived) for p in app.bookmarks.pins]
        groups_before = list(app.bookmarks.groups())

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        modal = app.screen
        inp = modal.query_one("#hub-query", Input)
        inp.value = "#auto"
        await pilot.pause()
        highlighted = modal._highlighted_path()
        assert highlighted and highlighted != "__add__", f"Expected Smart Place path, got {highlighted!r}"
        assert norm_key(highlighted) == norm_key(str(solo_repo))

        # T-117 negative control: Alt+A on Smart Place logs notice without crashing or mutating pins
        ev_a = len(app.event_log.entries)
        await pilot.press("alt+a")
        await pilot.pause()
        assert app.screen is modal
        assert len(app.event_log.entries) > ev_a
        assert [(norm_key(p.path), p.group, p.archived) for p in app.bookmarks.pins] == pins_before

        # T-118 negative control: Alt+L on Smart Place keeps Hub open with info notice (never opens AddFolderModal)
        ev_l = len(app.event_log.entries)
        await pilot.press("alt+l")
        await pilot.pause()
        assert app.screen is modal and not isinstance(app.screen, AddFolderModal)
        assert len(app.event_log.entries) > ev_l
        assert [(norm_key(p.path), p.group, p.archived) for p in app.bookmarks.pins] == pins_before

        # T-129 (F-1): Alt+R on #auto query keeps Hub open with info notice and mutates no group
        ev_r1 = len(app.event_log.entries)
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.screen is modal and not isinstance(app.screen, NamePromptModal)
        assert len(app.event_log.entries) > ev_r1
        assert list(app.bookmarks.groups()) == groups_before

        # T-129 (F-1): Alt+R on highlighted Smart Place with empty query ALSO keeps Hub open and mutates no group
        inp.value = ""
        await pilot.pause()
        ol = modal.query_one("#hub-list", OptionList)
        for _ in range(ol.option_count):
            if norm_key(modal._highlighted_path() or "") == norm_key(str(solo_repo)):
                break
            await pilot.press("down")
            await pilot.pause()
        assert norm_key(modal._highlighted_path() or "") == norm_key(str(solo_repo))

        ev_r2 = len(app.event_log.entries)
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.screen is modal and not isinstance(app.screen, NamePromptModal)
        assert len(app.event_log.entries) > ev_r2
        assert list(app.bookmarks.groups()) == groups_before


@pytest.mark.asyncio
async def test_r_hub_002_hub_actions_preserved_on_bookmark_root_rows(tmp_path: Path):
    assert hasattr(FuzzyWorkspaceHubModal, "action_dismiss_selected"), (
        "FuzzyWorkspaceHubModal.action_dismiss_selected missing"
    )
    sub_a, _sub_b = _make_explorer_workspace(tmp_path)
    work_dir = tmp_path / "work_root"
    work_dir.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(work_dir), label="WorkRoot", group="Work")

    app = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        modal = app.screen
        inp = modal.query_one("#hub-query", Input)
        inp.value = "#work"
        await pilot.pause()
        assert norm_key(modal._highlighted_path() or "") == norm_key(str(work_dir))

        # Alt+X on bookmark root logs non-crashing info notice without dismissing or removing pin
        ev_x = len(app.event_log.entries)
        await pilot.press("alt+x")
        await pilot.pause()
        assert app.screen is modal
        assert app.bookmarks.is_pinned(str(work_dir))
        assert not app.bookmarks.is_dismissed(str(work_dir))
        assert len(app.event_log.entries) > ev_x

        # Alt+A archives bookmark root cleanly, then restores it
        await pilot.press("alt+a")
        await pilot.pause()
        assert ARCHIVE_GROUP in app.bookmarks.groups()
        inp.value = "#archive"
        await pilot.pause()
        await pilot.press("alt+a")
        await pilot.pause()
        assert ARCHIVE_GROUP not in app.bookmarks.groups()

        # Alt+R on real user group hands off cleanly to NamePromptModal
        inp.value = "#work"
        await pilot.pause()
        await pilot.press("alt+r")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)


@pytest.mark.asyncio
async def test_e5_f10_f11_f12_f13_f14_f16_f17_and_drive_activation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """E5 regression suite covering F-10..F-14, F-16, F-17, and R-RAIL-002 drive activation."""
    from rich.cells import cell_len

    sub_a, sub_b = _make_explorer_workspace(tmp_path)
    p1 = tmp_path / "place_one"
    p2 = tmp_path / "place_two"
    clip_dir = tmp_path / "clip_dir"
    drive_dir = tmp_path / "drive_root_dir"
    for d in (p1, p2, clip_dir, drive_dir):
        d.mkdir()

    # F-10: _step_accessible_places_index must not raise IndexError when cur_idx > len(items)
    shrunk = [
        ("place", "P1", str(p1), "[GIT]", "ok", False),
        ("place", "P2", str(p2), "[GIT]", "ok", False),
    ]
    assert app_mod._step_accessible_places_index(shrunk, 4, -1) == 1
    assert app_mod._step_accessible_places_index(shrunk, 4, -2) == 0
    assert app_mod._step_accessible_places_index(shrunk, 4, 1) == 1

    # F-11 & F-14 & drive activation at 150x44 (also tests F-17 zero line-wrap at wide 150x44!)
    app = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.smart_places = (
            SmartPlace(label="PlaceOne_VeryLongFolderName", path=str(p1), source="repo", badge="[GIT]", score=90.0),
            SmartPlace(label="PlaceTwo_VeryLongFolderName", path=str(p2), source="repo", badge="[GIT]", score=80.0),
        )
        app.clipboard_jump_path = ClipboardPath(path=str(clip_dir), target_dir=str(clip_dir), is_file=False, is_remote=False)
        app.explorer_anchors = (AnchorRoot(label="DriveTarget", path=str(drive_dir), kind="mount", is_remote=False),)
        await pilot.press("J")
        await pilot.pause()

        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        rendered = parent_pane.render()
        actual_w = parent_pane.content_size.width
        assert actual_w >= 18, f"F-17: expected >=18 content cols at 150x44 wide Places rail, got {actual_w}"
        for ln in rendered.plain.splitlines():
            assert cell_len(ln) <= actual_w, f"F-17 line wrapped beyond {actual_w} cells: {ln!r}"

        # F-11: simulate clipboard vanishing AFTER render BEFORE click on PlaceOne's rendered y
        place_one_y = next(y for y, _idx, kind, path, _acc in parent_pane._row_kinds if kind == "place" and norm_key(path) == norm_key(str(p1)))
        app.clipboard_jump_path = None
        await pilot.click("#explorer-parent", offset=(3, place_one_y))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(p1)), "F-11: stale index click jumped to wrong folder!"

        # R-RAIL-002 drive row activation via Enter
        await pilot.press("J")
        await pilot.pause()
        await pilot.press("G")
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(drive_dir))

        # F-14: Alt+V clearing clipboard syncs cursor so pressing p pins visually selected Smart Place
        await pilot.press("J")
        await pilot.pause()
        app.smart_places = (SmartPlace(label="OnlyPlace", path=str(p2), source="repo", badge="[GIT]", score=80.0),)
        app.clipboard_jump_path = ClipboardPath(path=str(tmp_path / "gone_clip"), target_dir=str(tmp_path / "gone_clip"), is_file=False, is_remote=False)
        app.explorer_places_cursor = 1
        app.refresh_surfaces()
        await pilot.pause()
        app._read_clipboard_safe = lambda: None  # type: ignore[method-assign]
        await pilot.press("alt+v")
        await pilot.pause()
        assert app.clipboard_jump_path is None
        await pilot.press("p")
        await pilot.pause()
        assert app.bookmarks.is_pinned(str(p2)), "F-14: cursor desync prevented pinning visually highlighted OnlyPlace"

    # F-12: Narrow 80x24 Places Rail must cleanly exit on Alt+Left, u, and S (never focus hidden #explorer-center)
    app_n = _make_app(tmp_path, initial_path=sub_a, explore=True)
    async with app_n.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_workers(app_n, pilot)
        app_n.explorer_jump_to_dir(str(sub_b))
        await _wait_workers(app_n, pilot)

        # Alt+Left from narrow Places rail
        await pilot.press("J")
        await pilot.pause()
        assert app_n.explorer_places_rail is True
        await pilot.press("alt+left")
        await _wait_workers(app_n, pilot)
        assert app_n.explorer_places_rail is False
        center_n = app_n.query_one("#explorer-center", MillerCurrentPane)
        assert not center_n.has_class("hidden")
        assert app_n.focused is center_n

        # Backspace (action_parent_folder -> explorer_glide_up) from narrow Places rail
        await pilot.press("J")
        await pilot.pause()
        assert app_n.explorer_places_rail is True
        await pilot.press("backspace")
        await _wait_workers(app_n, pilot)
        assert app_n.explorer_places_rail is False
        assert not center_n.has_class("hidden")
        assert app_n.focused is center_n

        # S (dual split) from narrow Places rail
        await pilot.press("J")
        await pilot.pause()
        assert app_n.explorer_places_rail is True
        await pilot.press("S")
        await pilot.pause()
        assert app_n.explorer_places_rail is False
        assert not center_n.has_class("hidden")
        assert app_n.focused is center_n

    # F-13: Read-only bookmarks dir must NOT crash dismiss_smart_place or action_restore_dismissed_places
    ro_dir = tmp_path / "ro_bm_dir"
    ro_dir.mkdir()
    ro_bm = ro_dir / "bookmarks.json"
    ro_store = BookmarkStore(storage_path=ro_bm)
    ro_store.dismiss_place(str(p1))
    ro_dir.chmod(0o555)
    try:
        app_ro = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=ro_bm)
        if os.name == "nt":
            from folio.bookmarks import BookmarkStorageError

            def _ro_save() -> None:
                raise BookmarkStorageError("Simulated read-only bookmarks directory on Windows")

            monkeypatch.setattr(app_ro.bookmarks, "_save", _ro_save)
        async with app_ro.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app_ro, pilot)
            assert app_ro.dismiss_smart_place(str(p2)) is False
            app_ro.action_restore_dismissed_places()
            await pilot.pause()
            assert any(sev == "warning" for _ts, sev, _msg in app_ro.event_log.entries)
    finally:
        ro_dir.chmod(0o755)

    # F-16: User group named "Auto" must not duplicate #auto chip in Workspace Hub
    bm_f16 = tmp_path / "_isolated_folio_home" / "bm_f16.json"
    store_f16 = BookmarkStore(storage_path=bm_f16)
    store_f16.pin(str(p1), label="AutoPin", group="Auto")
    app_f16 = _make_app(tmp_path, initial_path=sub_a, explore=True, bookmarks_path=bm_f16)
    async with app_f16.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app_f16, pilot)
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app_f16.screen, FuzzyWorkspaceHubModal)
        chips_txt = app_f16.screen.query_one("#hub-chips", Static).render().plain
        assert chips_txt.casefold().count("#auto") == 1, f"F-16 duplicate #auto chip: {chips_txt!r}"
