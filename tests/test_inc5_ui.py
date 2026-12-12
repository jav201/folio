"""Independent Textual Pilot UI tests for folio increment 5 (Unified Search 2.0).

Covers R-SRCH-002 (Workbench & Explorer UI), R-SRCH-005 (Match-Centered Dossier
and stepping), R-SRCH-006 (Unified Top Bar), R-SRCH-007 (Conditional Regex Cheat
Strip), R-SRCH-008 (Async Explorer Content Search), R-SRCH-009 (Shaded Streaming
Match Drawer), and R-SRCH-010 (Command Palette & Contextual n/N) against the
frozen contracts in .dev-flow/inc-5/.
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
from pathlib import Path
from typing import Any

import pytest
from rich.cells import cell_len
from rich.color import Color
from rich.console import Console
from rich.text import Text
from textual.screen import ModalScreen
from textual.widgets import Input, Static

import folio.search as search_mod
from folio.app import FolioApp, FolioCommands
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane
from folio.models import norm_key
from folio.op_modals import HelpModal, NamePromptModal
from folio.widgets import DossierInspector, FolioTree, SecondaryFolderPane

_CONSOLE = Console(color_system="truecolor")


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


async def _wait_for_scan(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not app.scan_running:
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_find(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not app.explorer_find_running:
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_wb_search(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not getattr(app, "content_search_running", False):
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_explorer_content(app: FolioApp, pilot: Any, timeout: float = 5.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not getattr(app, "explorer_content_running", False):
            await pilot.pause()
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


def _widget_plain(widget: Any) -> str:
    """Extract plain rendered text from a Static or composed Textual widget."""
    parts: list[str] = []
    if hasattr(widget, "render"):
        rendered = widget.render()
        if isinstance(rendered, Text):
            if rendered.plain:
                parts.append(rendered.plain)
        elif rendered is not None:
            txt = str(rendered)
            if txt:
                parts.append(txt)
    for child in widget.query(Static):
        if child is widget:
            continue
        cr = child.render()
        if isinstance(cr, Text):
            if cr.plain:
                parts.append(cr.plain)
        elif cr is not None:
            txt = str(cr)
            if txt:
                parts.append(txt)
    return "\n".join(parts)


def _dossier_plain(app: FolioApp) -> str:
    return _widget_plain(app.query_one(DossierInspector))


def _tree_file_names(tree: FolioTree) -> list[str]:
    return [entry.name for entry, _, _ in tree.rows if not Path(entry.path).is_dir()]


def _tree_dir_names(tree: FolioTree) -> list[str]:
    return [entry.name for entry, _, _ in tree.rows if Path(entry.path).is_dir()]


async def _select_tree_entry(app: FolioApp, pilot: Any, name: str) -> None:
    tree = app.query_one("#tree", FolioTree)
    tree.focus()
    await pilot.pause()
    target_idx = next(i for i, (entry, _, _) in enumerate(tree.rows) if entry.name == name)
    tree.cursor = target_idx
    if hasattr(tree, "_emit_cursor"):
        tree._emit_cursor()
    elif hasattr(app, "refresh_surfaces"):
        app.refresh_surfaces()
    await pilot.pause()
    # Ensure Dossier / app selection reflects the moved cursor via a real key noop or explicit hook
    if hasattr(app, "on_folio_tree_cursor_changed"):
        app.refresh_surfaces()
        await pilot.pause()


async def _open_dual_split_and_focus_pane_b(app: FolioApp, pilot: Any) -> SecondaryFolderPane:
    if not app.dual_open:
        for attr in ("action_toggle_dual_split", "action_toggle_dual", "action_dual_split", "action_toggle_split"):
            fn = getattr(app, attr, None)
            if callable(fn):
                fn()
                break
        else:
            await pilot.press("S")
        await pilot.pause()
    assert app.dual_open is True
    pane_b = app.query_one(SecondaryFolderPane)
    pane_b.focus()
    await pilot.pause()
    assert app._is_pane_b_active() is True
    return pane_b


async def _close_dual_split_if_open(app: FolioApp, pilot: Any) -> None:
    if app.dual_open:
        for attr in ("action_toggle_dual_split", "action_toggle_dual", "action_dual_split", "action_toggle_split"):
            fn = getattr(app, attr, None)
            if callable(fn):
                fn()
                break
        else:
            await pilot.press("S")
        await pilot.pause()
    assert app.dual_open is False


def _build_search_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "search_ws"
    (ws / "cal").mkdir(parents=True)
    (ws / "fw").mkdir(parents=True)
    (ws / "dir_trap.a2l").mkdir(parents=True)
    (ws / "dir_trap.a2l" / "nested_readme.txt").write_text("inside trap dir\n", encoding="utf-8")

    (ws / "cal" / "calib_01.a2l").write_text(
        "ASAP2 1.7\nCALIB_PARAM_01 = 100\nprefix_alpha TORQUE_LIMIT_420 suffix_omega\n",
        encoding="utf-8",
    )
    (ws / "cal" / "calib_02.a2l").write_text(
        "ASAP2 1.7\nCALIB_PARAM_02 = 200\n",
        encoding="utf-8",
    )
    (ws / "cal" / "other.a2l").write_text(
        "ASAP2 1.7\nOTHER_PARAM = 300\n",
        encoding="utf-8",
    )
    (ws / "cal" / "notes_01.txt").write_text(
        "Plain notes about torque_limit_420 details\n",
        encoding="utf-8",
    )
    (ws / "fw" / "calib_99.c").write_text(
        "int calib_99(void) { return 420; }\n/* prefix_c TORQUE_LIMIT_420 suffix_c */\n",
        encoding="utf-8",
    )
    (ws / "fw" / "boot.s19").write_text("S0030000FC\n", encoding="utf-8")
    return ws


def _build_multiline_match_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "dossier_ws"
    sub = ws / "sub"
    other = ws / "other"
    sub.mkdir(parents=True)
    other.mkdir(parents=True)

    lines_1 = ["HEADER_LINE_0001_UNIQUE_TOP"]
    for idx in range(2, 91):
        if idx == 40:
            lines_1.append("TARGET_TOKEN_ALPHA_FIRST on line forty")
        elif idx == 70:
            lines_1.append("TARGET_TOKEN_BETA_SECOND on line seventy")
        else:
            lines_1.append(f"filler_row_{idx:03d}_payload")
    (sub / "multi_hit.txt").write_text("\n".join(lines_1) + "\n", encoding="utf-8")

    lines_2 = ["SECOND_FILE_TOP_HEAD"]
    for idx in range(2, 51):
        if idx == 35:
            lines_2.append("TARGET_TOKEN_GAMMA_THIRD on line thirty five")
        else:
            lines_2.append(f"second_filler_{idx:03d}")
    (sub / "second_hit.txt").write_text("\n".join(lines_2) + "\n", encoding="utf-8")

    (other / "no_hit.txt").write_text("completely unrelated content\n", encoding="utf-8")
    return ws


# ---------------------------------------------------------------------------
# R-SRCH-002 — Workbench live UI & Explorer `/` Finder with ext + regex
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_workbench_live_ext_regex_and_invalid_filter(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        assert isinstance(tree, FolioTree)

        # Extension-only live filter narrows strictly to `.a2l` files and auto-expands `cal`
        await pilot.press("slash")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        assert app.focused is inp

        inp.value = "ext:a2l"
        await pilot.pause()
        assert set(_tree_file_names(tree)) == {"calib_01.a2l", "calib_02.a2l", "other.a2l"}
        assert "cal" in _tree_dir_names(tree)
        assert "fw" not in _tree_dir_names(tree)
        assert "dir_trap.a2l" not in _tree_file_names(tree)
        assert "dir_trap.a2l" not in _tree_dir_names(tree)

        # Enable regex mode with Alt+R and narrow with `ext:a2l ^calib_\d+`
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.search_regex_mode is True

        inp.value = r"ext:a2l ^calib_\d+"
        await pilot.pause()
        assert set(_tree_file_names(tree)) == {"calib_01.a2l", "calib_02.a2l"}

        # Invalid regex narrows cleanly to 0 rows without crashing
        inp.value = "[unclosed"
        await pilot.pause()
        assert len(tree.rows) == 0

        # Clearing input restores tree entries cleanly
        inp.value = ""
        await pilot.pause()
        assert len(tree.rows) > 0


@pytest.mark.asyncio
async def test_explorer_finder_ext_regex_dir_trap_and_invalid(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        assert app.focused is inp

        # Extension filter in Explorer `/` Finder strictly matches `.a2l` files (excluding `dir_trap.a2l/` directory)
        inp.value = "ext:a2l"
        await pilot.press("enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()

        assert app.explorer_finder_active is True
        hit_names = [h.name for h in app.explorer_find_hits]
        assert set(hit_names) == {"calib_01.a2l", "calib_02.a2l", "other.a2l"}
        assert all(not Path(h.path).is_dir() for h in app.explorer_find_hits)

        # Combine Alt+R regex with ext:a2l
        await pilot.press("slash")
        await pilot.pause()
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.search_regex_mode is True

        inp.value = r"ext:a2l ^calib_\d+"
        await pilot.press("enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert set(h.name for h in app.explorer_find_hits) == {"calib_01.a2l", "calib_02.a2l"}

        # Invalid regex does not crash and returns 0 hits
        await pilot.press("slash")
        await pilot.pause()
        inp.value = "[unclosed"
        await pilot.press("enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert len(app.explorer_find_hits) == 0


# ---------------------------------------------------------------------------
# R-SRCH-005 — Match-Centered Dossier + F3/Shift+F3/n/N stepping + Pane B guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_workbench_match_centered_dossier_stepping_cache_bypass_and_pane_b(tmp_path: Path) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(140, 38), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        # Expand `sub` and prime normal HEAD preview in _preview_cache
        tree = app.query_one("#tree", FolioTree)
        sub_path = str(ws / "sub")
        app.expanded.add(norm_key(sub_path))
        tree.rebuild(preserve=False)
        await pilot.pause()

        await _select_tree_entry(app, pilot, "multi_hit.txt")
        normal_dossier = _dossier_plain(app)
        assert "HEADER_LINE_0001_UNIQUE_TOP" in normal_dossier
        assert "TARGET_TOKEN_ALPHA_FIRST" not in normal_dossier

        # Trigger Workbench content search via Ctrl+F
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await pilot.pause()
        assert app.content_search_active is True

        # Select ancestor folder `sub`, then press F3 -> jumps to first matching file (`multi_hit.txt`) at L0040
        await _select_tree_entry(app, pilot, "sub")
        await pilot.press("f3")
        await pilot.pause()

        selected = tree.rows[tree.cursor][0]
        assert not Path(selected.path).is_dir()
        assert selected.name == "multi_hit.txt"
        assert app.content_match_cursor == 0

        dossier_l40 = _dossier_plain(app)
        assert "TARGET_TOKEN_ALPHA_FIRST" in dossier_l40
        assert "L0040" in dossier_l40
        assert "HEADER_LINE_0001_UNIQUE_TOP" not in dossier_l40

        # Ensure _preview_cache was NOT overwritten with match-centered preview
        cached_for_multi = [
            prev for k, prev in getattr(app, "_preview_cache", {}).items()
            if "multi_hit.txt" in str(k)
        ]
        for cached in cached_for_multi:
            assert getattr(cached, "encoding", "") != "MATCH"

        # F3 advances to second excerpt on L0070
        await pilot.press("f3")
        await pilot.pause()
        assert app.content_match_cursor == 1
        dossier_l70 = _dossier_plain(app)
        assert "TARGET_TOKEN_BETA_SECOND" in dossier_l70
        assert "L0070" in dossier_l70

        # Contextual `n` advances past last excerpt into `second_hit.txt` (L0035)
        await pilot.press("n")
        await pilot.pause()
        assert tree.rows[tree.cursor][0].name == "second_hit.txt"
        assert app.content_match_cursor == 0
        dossier_second = _dossier_plain(app)
        assert "TARGET_TOKEN_GAMMA_THIRD" in dossier_second
        assert "L0035" in dossier_second

        # Shift+F3 retreats back to `multi_hit.txt` (L0070) and contextual `N` retreats to L0040
        await pilot.press("shift+f3")
        await pilot.pause()
        assert tree.rows[tree.cursor][0].name == "multi_hit.txt"
        assert "TARGET_TOKEN_BETA_SECOND" in _dossier_plain(app)

        await pilot.press("N")
        await pilot.pause()
        assert app.content_match_cursor == 0
        assert "TARGET_TOKEN_ALPHA_FIRST" in _dossier_plain(app)

        # Dual Split Pane B must NOT leak Pane A's match-centered preview
        multi_entry = tree.rows[tree.cursor][0]
        await _open_dual_split_and_focus_pane_b(app, pilot)
        pane_b_preview = app._preview_for(multi_entry)
        assert pane_b_preview is not None
        assert getattr(pane_b_preview, "encoding", "") != "MATCH"
        assert any("HEADER_LINE_0001_UNIQUE_TOP" in ln for ln in pane_b_preview.head_lines)

        # Close Dual Split, return to Pane A, exit content search -> normal HEAD preview restored cleanly
        await _close_dual_split_if_open(app, pilot)
        tree.focus()
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        if app.content_search_active:
            await pilot.press("escape")
            await pilot.pause()
        assert app.content_search_active is False

        await _select_tree_entry(app, pilot, "multi_hit.txt")
        restored_dossier = _dossier_plain(app)
        assert "HEADER_LINE_0001_UNIQUE_TOP" in restored_dossier


@pytest.mark.asyncio
async def test_explorer_match_centered_dossier_and_stepping(tmp_path: Path) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True, layout_mode="big")

    async with app.run_test(size=(150, 38), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert app.explorer_content_active is True
        assert len(app.explorer_content_hits) == 2

        # Select `multi_hit.txt` in the content hits drawer
        multi_idx = next(i for i, h in enumerate(app.explorer_content_hits) if h.name == "multi_hit.txt")
        app.explorer_set_right_cursor(multi_idx)
        await pilot.pause()

        dossier_l40 = _dossier_plain(app)
        assert "TARGET_TOKEN_ALPHA_FIRST" in dossier_l40
        assert "L0040" in dossier_l40
        assert "HEADER_LINE_0001_UNIQUE_TOP" not in dossier_l40

        # F3 steps to L0070 within same ContentHit
        await pilot.press("f3")
        await pilot.pause()
        assert app.content_match_cursor == 1
        dossier_l70 = _dossier_plain(app)
        assert "TARGET_TOKEN_BETA_SECOND" in dossier_l70
        assert "L0070" in dossier_l70

        # Shift+F3 steps back to L0040
        await pilot.press("shift+f3")
        await pilot.pause()
        assert app.content_match_cursor == 0
        assert "TARGET_TOKEN_ALPHA_FIRST" in _dossier_plain(app)

        # Contextual `n` advances to L0070, and second `n` advances to `second_hit.txt` (L0035)
        await pilot.press("n")
        await pilot.pause()
        assert app.content_match_cursor == 1
        assert "TARGET_TOKEN_BETA_SECOND" in _dossier_plain(app)

        await pilot.press("n")
        await pilot.pause()
        assert app.explorer_content_hits[app.explorer_right_cursor].name == "second_hit.txt"
        assert app.content_match_cursor == 0
        assert "TARGET_TOKEN_GAMMA_THIRD" in _dossier_plain(app)

        # Contextual `N` steps back cleanly
        await pilot.press("N")
        await pilot.pause()
        assert app.explorer_content_hits[app.explorer_right_cursor].name == "multi_hit.txt"


# ---------------------------------------------------------------------------
# R-SRCH-006 — Unified Top Search 2.0 Bar across Workbench and Explorer
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unified_top_bar_mode_pill_ctrl_f_and_slash_both_views(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        pill = app.query_one("#search-mode-pill", Static)
        inp = app.query_one("#filter-input", Input)

        # Workbench starts in NAME mode
        assert "NAME" in _widget_plain(pill)

        # Ctrl+F switches Workbench to CONTENT mode and focuses #filter-input
        await pilot.press("ctrl+f")
        await pilot.pause()
        assert app.focused is inp
        assert "CONTENT" in _widget_plain(pill)

        # Escape focus, then `/` switches back to NAME mode
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        assert app.focused is inp
        assert "NAME" in _widget_plain(pill)

        # Switch to Explorer (`f`)
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        assert "NAME" in _widget_plain(pill)

        # Ctrl+F activates CONTENT mode inside Explorer too!
        await pilot.press("ctrl+f")
        await pilot.pause()
        assert app.focused is inp
        assert "CONTENT" in _widget_plain(pill)

        # Escape focus, then `/` returns Explorer to NAME mode
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        assert app.focused is inp
        assert "NAME" in _widget_plain(pill)


@pytest.mark.asyncio
async def test_unified_top_bar_narrow_80x24_compact_pill_and_input_width(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await pilot.pause()
        pill = app.query_one("#search-mode-pill", Static)
        inp = app.query_one("#filter-input", Input)

        await pilot.press("ctrl+f")
        await pilot.pause()
        pill_txt = _widget_plain(pill).strip()
        assert "CONT" in pill_txt
        assert "CONTENT" not in pill_txt

        # Submit search so #filter-badge populates with live summary while staying at 80x24
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert inp.size.width >= 18
        assert inp.region.width >= 18


@pytest.mark.asyncio
async def test_unified_top_bar_alt_r_toggle_and_idempotent_alt_e(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        inp = app.query_one("#filter-input", Input)

        assert app.search_regex_mode is False
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.search_regex_mode is True
        await pilot.press("alt+r")
        await pilot.pause()
        assert app.search_regex_mode is False

        # Alt+E focuses #filter-input with `ext:` prefix
        await pilot.press("alt+e")
        await pilot.pause()
        assert app.focused is inp
        assert "ext:" in inp.value.lower()
        first_val = inp.value

        # Second Alt+E is idempotent (must not insert duplicate `ext:`)
        await pilot.press("alt+e")
        await pilot.pause()
        assert inp.value.lower().count("ext:") == 1
        assert inp.value == first_val

        # Works idempotently even when a pattern already exists in #filter-input
        inp.value = "torque"
        await pilot.pause()
        await pilot.press("alt+e")
        await pilot.pause()
        assert inp.value.lower().count("ext:") == 1
        assert "torque" in inp.value
        await pilot.press("alt+e")
        await pilot.pause()
        assert inp.value.lower().count("ext:") == 1


@pytest.mark.asyncio
async def test_unified_top_bar_modal_screen_blocks_search_shortcuts(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        inp = app.query_one("#filter-input", Input)
        pill = app.query_one("#search-mode-pill", Static)

        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, ModalScreen)
        assert isinstance(app.screen, HelpModal)

        regex_before = app.search_regex_mode
        inp_before = inp.value
        pill_before = _widget_plain(pill)

        for key in ("alt+r", "alt+e", "ctrl+f", "slash"):
            await pilot.press(key)
            await pilot.pause()

        assert isinstance(app.screen, HelpModal)
        assert app.search_regex_mode == regex_before
        assert inp.value == inp_before
        assert _widget_plain(pill) == pill_before
        assert app.focused is not inp


# ---------------------------------------------------------------------------
# R-SRCH-007 — Conditional single-row Regex Quick-Cheat Strip
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_regex_cheat_strip_hidden_by_default_and_toggled_by_alt_r(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        strip = app.query_one("#regex-cheat-strip", Static)

        # Hidden by default at 0 vertical chrome cost
        assert strip.has_class("hidden")
        assert strip.size.height == 0

        # Alt+R reveals 1-row cheat strip with common regex tokens + VALID status
        await pilot.press("alt+r")
        await pilot.pause()
        assert not strip.has_class("hidden")
        assert strip.size.height == 1
        plain = _widget_plain(strip)
        assert "^start" in plain
        assert "end$" in plain
        assert r"\d+" in plain
        assert ".*" in plain
        assert re.search(r"\bVALID\b", plain) is not None

        # Alt+R off immediately hides strip back to 0 vertical chrome
        await pilot.press("alt+r")
        await pilot.pause()
        assert strip.has_class("hidden")
        assert strip.size.height == 0


@pytest.mark.asyncio
async def test_regex_cheat_strip_live_sanitized_red_error_on_malformed_escape_input(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        strip = app.query_one("#regex-cheat-strip", Static)
        inp = app.query_one("#filter-input", Input)

        await pilot.press("alt+r")
        await pilot.pause()
        assert not strip.has_class("hidden")

        # Malformed regex containing raw ESC byte updates strip live without Enter
        inp.value = "[a-\x1b]c"
        await pilot.pause()

        rendered = strip.render()
        plain = rendered.plain if isinstance(rendered, Text) else str(rendered)
        assert "\x1b" not in plain
        assert "\x07" not in plain
        assert re.search(r"\bVALID\b", plain) is None
        assert "INVALID" in plain.upper() or "ERROR" in plain.upper() or "BAD" in plain.upper() or "UNTERMINATED" in plain.upper()

        # Verify red / $alert styling is applied to the error segment
        alert_hex = app.get_css_variables().get("alert")
        assert alert_hex is not None
        alert_rgb = Color.parse(alert_hex).triplet
        segs = list(_CONSOLE.render(rendered))
        assert any(
            seg.style is not None
            and seg.style.color is not None
            and seg.style.color.triplet == alert_rgb
            for seg in segs
            if seg.text.strip()
        )


@pytest.mark.asyncio
async def test_regex_cheat_strip_live_validation_in_explorer_and_redos_guard(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        strip = app.query_one("#regex-cheat-strip", Static)
        inp = app.query_one("#filter-input", Input)

        await pilot.press("ctrl+f")
        await pilot.press("alt+r")
        await pilot.pause()
        assert not strip.has_class("hidden")
        assert strip.size.height == 1

        inp.value = r"^TORQUE_\d+$"
        await pilot.pause()
        assert re.search(r"\bVALID\b", _widget_plain(strip)) is not None

        # Static ReDoS guard rejects nested ambiguous quantifier live without hanging
        inp.value = "(a+)+"
        await pilot.pause()
        err_plain = _widget_plain(strip)
        assert re.search(r"\bVALID\b", err_plain) is None
        assert "REDOS" in err_plain.upper() or "NESTED" in err_plain.upper() or "INVALID" in err_plain.upper()

        # Turning regex off re-hides the strip cleanly in Explorer
        await pilot.press("alt+r")
        await pilot.pause()
        assert strip.has_class("hidden")
        assert strip.size.height == 0


# ---------------------------------------------------------------------------
# R-SRCH-008 — Async generation-guarded Explorer content search
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_explorer_async_content_search_streams_and_clears_finder(tmp_path: Path) -> None:
    from folio.search import ContentHit

    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()

        # Activate filename Finder first so mutual exclusion is genuinely exercised
        await pilot.press("slash")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "calib"
        await pilot.press("enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert app.explorer_finder_active is True

        # Switch to Ctrl+F content search in Explorer and submit
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert app.explorer_content_active is True
        assert app.explorer_finder_active is False
        assert len(app.explorer_content_hits) >= 2
        assert all(isinstance(h, ContentHit) for h in app.explorer_content_hits)
        hit_names = {h.name for h in app.explorer_content_hits}
        assert "calib_01.a2l" in hit_names
        assert "calib_99.c" in hit_names

        right = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        assert not right.has_class("hidden")
        assert app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        assert app.focused is right
        assert "CONTENT MATCHES" in right.render().plain


@pytest.mark.asyncio
async def test_explorer_content_event_message_discards_stale_generation_and_seq(tmp_path: Path) -> None:
    from folio.app import ExplorerContentEventMessage
    from folio.search import ContentHit, MatchExcerpt, SearchFinished, SearchProgress

    # Pinned post-class handler_name contract
    assert ExplorerContentEventMessage.handler_name == "on_explorer_content_event_message"

    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        active_gen = app.explorer_content_generation
        assert active_gen >= 1
        good_hits = app.explorer_content_hits
        assert len(good_hits) >= 1

        # Bump seq to known floor so out-of-order seq check is deterministic
        current_seq = max(app.explorer_content_last_seq, 5)
        app.explorer_content_last_seq = current_seq

        stale_hit = ContentHit(
            path=str(ws / "stale_ghost.txt"),
            rel_path="stale_ghost.txt",
            folder_path=str(ws),
            name="stale_ghost.txt",
            size=12,
            count=1,
            excerpts=(MatchExcerpt(location="L1", text="stale ghost", line_no=1, col_start=0, col_end=5),),
        )

        # 1. Stale generation progress & finished events MUST be ignored
        app.post_message(
            ExplorerContentEventMessage(
                SearchProgress(
                    generation=active_gen - 1,
                    seq=current_seq + 10,
                    query="old",
                    hits=(stale_hit,),
                    searched_files=1,
                    dirs_scanned=1,
                )
            )
        )
        app.post_message(
            ExplorerContentEventMessage(
                SearchFinished(
                    generation=active_gen - 1,
                    seq=current_seq + 11,
                    query="old",
                    hits=(stale_hit,),
                    searched_files=1,
                    dirs_scanned=1,
                    unsupported=0,
                    scanned_pdfs=0,
                    denied=0,
                    partial=0,
                    skipped_mounts=0,
                    stop_reason="complete",
                    cancelled=False,
                )
            )
        )

        # 2. Out-of-order seq for CURRENT generation MUST also be discarded
        app.post_message(
            ExplorerContentEventMessage(
                SearchProgress(
                    generation=active_gen,
                    seq=current_seq - 1,
                    query="TORQUE_LIMIT_420",
                    hits=(stale_hit,),
                    searched_files=1,
                    dirs_scanned=1,
                )
            )
        )
        await pilot.pause()
        await pilot.pause()

        assert app.explorer_content_hits == good_hits
        assert all(h.name != "stale_ghost.txt" for h in app.explorer_content_hits)
        assert app.explorer_content_last_seq == current_seq


@pytest.mark.asyncio
async def test_explorer_content_search_honors_alt_d_deep_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_search_dir = search_mod.search_directory_content
    recorded_kwargs: list[dict[str, Any]] = []

    def _spy_search_directory_content(*args: Any, **kwargs: Any) -> Any:
        recorded_kwargs.append(dict(kwargs))
        return real_search_dir(*args, **kwargs)

    monkeypatch.setattr(search_mod, "search_directory_content", _spy_search_directory_content)
    import folio.app as app_mod

    if hasattr(app_mod, "search_directory_content"):
        monkeypatch.setattr(app_mod, "search_directory_content", _spy_search_directory_content)

    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.explorer_find_deep is False

        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert len(recorded_kwargs) >= 1
        fast_kw = recorded_kwargs[-1]
        gen_fast = app.explorer_content_generation

        # Press Alt+D -> switches to Deep mode and re-runs Explorer content search with larger caps
        await pilot.press("alt+d")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert app.explorer_find_deep is True
        assert app.explorer_content_active is True
        assert app.explorer_content_generation > gen_fast
        assert len(recorded_kwargs) >= 2
        deep_kw = recorded_kwargs[-1]

        # At least one budget cap (max_dirs, max_seconds, max_hits, or max_depth) increases in Deep mode
        budget_keys = ("max_dirs", "max_seconds", "max_hits", "max_depth")
        assert any(
            (deep_kw.get(k) or 0) > (fast_kw.get(k) or 0)
            for k in budget_keys
            if k in deep_kw and k in fast_kw
        )


@pytest.mark.asyncio
async def test_explorer_content_search_escape_cancels_and_restores_center_wide_and_narrow(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)

    for size in ((120, 34), (80, 24)):
        app = _make_app(tmp_path, ws, explore=True)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("ctrl+f")
            await pilot.pause()
            inp = app.query_one("#filter-input", Input)
            inp.value = "TORQUE_LIMIT_420"
            await pilot.press("enter")
            await _wait_for_explorer_content(app, pilot)
            await pilot.pause()

            right = app.query_one("#explorer-right", ExplorerFilesFinderPane)
            center = app.query_one("#explorer-center", MillerCurrentPane)
            assert app.explorer_content_active is True
            assert not right.has_class("hidden")
            assert center.has_class("hidden")

            # Pressing Esc cancels/clears content drawer and restores #explorer-center
            await pilot.press("escape")
            await pilot.pause()
            assert app.explorer_content_active is False
            assert not center.has_class("hidden")
            assert app.focused is center
            if size[0] < 96:
                assert right.has_class("hidden")


@pytest.mark.asyncio
async def test_explorer_content_search_reveal_and_open_workbench(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    # `g` reveals hit folder; `Enter` opens hit folder in Workbench
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "CALIB_PARAM_01"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert app.explorer_content_active is True
        assert len(app.explorer_content_hits) == 1
        assert app.explorer_content_hits[0].name == "calib_01.a2l"

        # `g` reveals `cal` folder and clears content drawer
        await pilot.press("g")
        await pilot.pause()
        assert app.explorer_content_active is False
        assert not app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        cal_key = norm_key(str(ws / "cal"))
        highlighted = app._explorer_highlighted_folder()
        revealed_in_dir = norm_key(app.explorer_dir) == cal_key
        revealed_in_miller = (
            norm_key(app.explorer_dir) == norm_key(str(ws))
            and highlighted is not None
            and norm_key(highlighted.path) == cal_key
        )
        assert revealed_in_dir or revealed_in_miller

        # Jump back to workspace root, re-run content search, press Enter -> opens folder in Workbench
        app._explorer_load_dir(str(ws))
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "CALIB_PARAM_01"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()
        assert app.explorer_content_active is True

        await pilot.press("enter")
        await _wait_for_scan(app, pilot)
        await pilot.pause()
        assert app.view_mode == "workbench"
        assert app.explorer_content_active is False
        assert app.root is not None
        assert norm_key(app.root.path) == norm_key(str(ws / "cal"))


@pytest.mark.asyncio
async def test_explorer_content_search_unmount_signals_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from folio.search import SearchFinished

    ws = _build_search_workspace(tmp_path)
    worker_started = threading.Event()
    captured_cancel: list[threading.Event] = []

    def _blocking_search(root: str, query: Any, generation: int, **kwargs: Any) -> Any:
        ev = kwargs.get("cancel_event")
        assert isinstance(ev, threading.Event)
        captured_cancel.append(ev)
        worker_started.set()
        ev.wait(timeout=4.0)
        return SearchFinished(
            generation=generation,
            seq=1,
            query=getattr(query, "raw", ""),
            hits=(),
            searched_files=0,
            dirs_scanned=0,
            unsupported=0,
            scanned_pdfs=0,
            denied=0,
            partial=0,
            skipped_mounts=0,
            stop_reason="cancelled" if ev.is_set() else "timeout",
            cancelled=ev.is_set(),
        )

    monkeypatch.setattr(search_mod, "search_directory_content", _blocking_search)
    import folio.app as app_mod

    if hasattr(app_mod, "search_directory_content"):
        monkeypatch.setattr(app_mod, "search_directory_content", _blocking_search)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        for _ in range(80):
            if worker_started.is_set():
                break
            await asyncio.sleep(0.025)
            await pilot.pause()
        assert worker_started.is_set()
        assert app.explorer_content_running is True
    # Exiting run_test calls on_unmount -> cancel event MUST be set immediately!
    assert len(captured_cancel) == 1
    assert captured_cancel[0].is_set() is True
    assert app._explorer_content_cancel.is_set() is True


# ---------------------------------------------------------------------------
# R-SRCH-009 — Shaded Streaming Match Drawer in Explorer results pane
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ["corgi", "darkside", "ledger"])
async def test_match_drawer_elevated_header_highlight_and_panel_metadata_all_palettes(
    tmp_path: Path,
    palette_name: str,
) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True, palette_name=palette_name)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert app.explorer_content_active is True
        assert len(app.explorer_content_hits) >= 2

        pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        rendered = pane.render()
        assert isinstance(rendered, Text)
        assert "CONTENT MATCHES" in rendered.plain

        css_vars = app.get_css_variables()
        elevated_rgb = Color.parse(css_vars["elevated"]).triplet
        panel_rgb = Color.parse(css_vars["panel"]).triplet

        lines = rendered.split("\n")

        # 1. Elevated column header band (`on pal['elevated']`)
        header_lines = [
            ln for ln in lines
            if ("FILE" in ln.plain.upper() and "EXCERPT" in ln.plain.upper())
        ]
        assert len(header_lines) >= 1, f"Expected column header band in:\n{rendered.plain}"
        header_segs = list(_CONSOLE.render(header_lines[0]))
        assert any(
            seg.style is not None
            and seg.style.bgcolor is not None
            and seg.style.bgcolor.triplet == elevated_rgb
            for seg in header_segs
            if seg.text.strip()
        ), f"Header band missing on pal['elevated'] ({css_vars['elevated']}) for palette={palette_name}"

        # 2. Unselected hit row has `panel`-shaded metadata column (`on pal['panel']`) AND highlighted match span
        second_hit_name = app.explorer_content_hits[1].name
        hit_rows = [ln for ln in lines if second_hit_name in ln.plain]
        assert len(hit_rows) >= 1, f"Expected row for {second_hit_name} in:\n{rendered.plain}"
        row_segs = list(_CONSOLE.render(hit_rows[0]))

        panel_segs = [
            seg for seg in row_segs
            if seg.style is not None
            and seg.style.bgcolor is not None
            and seg.style.bgcolor.triplet == panel_rgb
            and seg.text.strip()
        ]
        assert len(panel_segs) >= 1, (
            f"Metadata column missing on pal['panel'] ({css_vars['panel']}) for palette={palette_name}"
        )

        # Highlighted match token inside excerpt has distinct styling from plain surrounding text
        match_segs = [seg for seg in row_segs if "TORQUE_LIMIT_420" in seg.text or "torque_limit_420" in seg.text.lower()]
        assert len(match_segs) >= 1
        non_match_excerpt_segs = [
            seg for seg in row_segs
            if seg not in match_segs and seg not in panel_segs and seg.text.strip() and second_hit_name not in seg.text
        ]
        assert any(
            (ms.style is not None) and (
                ms.style.bold
                or ms.style.reverse
                or ms.style.bgcolor is not None
                or any(ms.style != nms.style for nms in non_match_excerpt_segs)
            )
            for ms in match_segs
        )


@pytest.mark.asyncio
async def test_match_drawer_sanitizes_cwe150_and_preserves_literal_rich_markup(tmp_path: Path) -> None:
    from folio.app import ExplorerContentEventMessage
    from folio.search import ContentHit, MatchExcerpt, SearchFinished

    ws = tmp_path / "cwe150_ws"
    ws.mkdir()
    tricky = ws / "unsafe_payload.txt"
    tricky.write_text(
        "lead \x1b[31mANSI\x1b[0m \x1b]0;OSC_TITLE\x07 [bold red]TORQUE_SAFE[/bold red] tail\n",
        encoding="utf-8",
    )

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await pilot.pause()

        # 1. Full end-to-end search pipeline over the file containing ANSI/OSC + Rich markup
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_SAFE"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        plain_e2e = pane.render().plain
        assert "\x1b" not in plain_e2e
        assert "\x07" not in plain_e2e
        assert "[bold red]" in plain_e2e
        assert "TORQUE_SAFE" in plain_e2e

        # 2. Defensive drawer sanitization even if an unsanitized ContentHit arrives directly
        gen = app.explorer_content_generation
        next_seq = app.explorer_content_last_seq + 1
        dirty_hit = ContentHit(
            path=str(tricky),
            rel_path="unsafe_\x1b[31mpayload.txt",
            folder_path=str(ws),
            name="unsafe_\x1b[31mpayload.txt",
            size=64,
            count=1,
            excerpts=(
                MatchExcerpt(
                    location="L1",
                    text="\x1b[31mBAD\x1b[0m \x1b]0;PWN\x07 [bold red]TORQUE_SAFE[/bold red]",
                    line_no=1,
                    col_start=29,
                    col_end=40,
                ),
            ),
        )
        app.post_message(
            ExplorerContentEventMessage(
                SearchFinished(
                    generation=gen,
                    seq=next_seq,
                    query="TORQUE_SAFE",
                    hits=(dirty_hit,),
                    searched_files=1,
                    dirs_scanned=1,
                    unsupported=0,
                    scanned_pdfs=0,
                    denied=0,
                    partial=0,
                    skipped_mounts=0,
                    stop_reason="complete",
                    cancelled=False,
                )
            )
        )
        await pilot.pause()
        await pilot.pause()

        plain_defensive = pane.render().plain
        assert "\x1b" not in plain_defensive
        assert "\x07" not in plain_defensive
        assert "[bold red]" in plain_defensive


@pytest.mark.asyncio
async def test_match_drawer_strict_single_line_cell_width_wide_and_narrow(tmp_path: Path) -> None:
    ws = tmp_path / "width_ws"
    deep = ws / "very_long_folder_name_segment_alpha_beta_gamma"
    deep.mkdir(parents=True)
    long_file = deep / "calibration_表_super_long_filename_0123456789_abcdef_ghijkl.a2l"
    long_file.write_text(
        "prefix_数据_" + ("X" * 40) + " TORQUE_WIDTH_CHECK " + ("表" * 40) + "_suffix\n",
        encoding="utf-8",
    )

    for size in ((120, 34), (80, 24)):
        app = _make_app(tmp_path, ws, explore=True)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            await pilot.press("ctrl+f")
            await pilot.pause()
            inp = app.query_one("#filter-input", Input)
            inp.value = "TORQUE_WIDTH_CHECK"
            await pilot.press("enter")
            await _wait_for_explorer_content(app, pilot)
            await pilot.pause()

            pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
            assert app.explorer_content_active is True
            assert len(app.explorer_content_hits) >= 1
            w = pane.content_size.width
            assert w > 0
            rendered = pane.render()
            assert "CONTENT MATCHES" in rendered.plain
            for idx, line in enumerate(rendered.split("\n")):
                assert cell_len(line.plain) <= w, (
                    f"Line {idx} overflowed width {w} at terminal {size}: cell_len={cell_len(line.plain)} text={line.plain!r}"
                )


@pytest.mark.asyncio
async def test_match_drawer_click_select_space_mark_and_dual_pane_a_banner(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_LIMIT_420"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        assert len(app.explorer_content_hits) >= 2
        pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        first_hit = app.explorer_content_hits[0]
        second_hit = app.explorer_content_hits[1]

        # Locate exact rendered line index of the second hit and click it
        lines = pane.render().split("\n")
        second_y = next(i for i, ln in enumerate(lines) if second_hit.name in ln.plain)
        await pilot.click(pane, offset=(4, second_y))
        await pilot.pause()

        assert app.explorer_right_cursor == 1

        # Space marks clicked second hit; clicking first hit and pressing Space marks a second distinct item
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1

        first_y = next(i for i, ln in enumerate(pane.render().split("\n")) if first_hit.name in ln.plain)
        await pilot.click(pane, offset=(4, first_y))
        await pilot.pause()
        assert app.explorer_right_cursor == 0

        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 2

        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1

        # Dual split open -> drawer renders PANE A role banner parity
        app.dual_open = True
        app.refresh_surfaces()
        await pilot.pause()
        assert "PANE A" in pane.render().plain


# ---------------------------------------------------------------------------
# R-SRCH-010 — Command Palette registration & Contextual n/N match navigation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_command_palette_registers_search_2_actions(tmp_path: Path) -> None:
    ws = _build_search_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        provider = FolioCommands(app.screen)
        items = provider._items()
        assert len(items) > 0

        combined_entries = [(f"{label} | {desc}", cb) for label, desc, cb in items]

        regex_entries = [
            cb for text, cb in combined_entries
            if re.search(r"(?i)\balt\+r\b", text) and "regex" in text.lower()
        ]
        ext_entries = [
            cb for text, cb in combined_entries
            if re.search(r"(?i)\balt\+e\b", text) and ("ext" in text.lower() or "extension" in text.lower())
        ]
        next_entries = [
            cb for text, cb in combined_entries
            if re.search(r"(?i)(?<!shift\+)\bf3\b", text) and "next" in text.lower() and "match" in text.lower()
        ]
        prev_entries = [
            cb for text, cb in combined_entries
            if re.search(r"(?i)\bshift\+f3\b", text) and ("prev" in text.lower() or "previous" in text.lower()) and "match" in text.lower()
        ]

        assert len(regex_entries) >= 1, f"Missing Alt+R regex toggle command in palette: {[t for t, _ in combined_entries]}"
        assert len(ext_entries) >= 1, f"Missing Alt+E extension filter command in palette: {[t for t, _ in combined_entries]}"
        assert len(next_entries) >= 1, f"Missing F3 next match command in palette: {[t for t, _ in combined_entries]}"
        assert len(prev_entries) >= 1, f"Missing Shift+F3 previous match command in palette: {[t for t, _ in combined_entries]}"

        # Verify Alt+R palette callback actually toggles regex mode
        assert app.search_regex_mode is False
        regex_entries[0]()
        await pilot.pause()
        assert app.search_regex_mode is True


@pytest.mark.asyncio
async def test_contextual_n_and_N_preserve_new_modals_outside_matches_and_in_pane_b(tmp_path: Path) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        # 1. Workbench outside active content search: `n` -> New File modal, `N` -> New Folder modal
        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()

        # 2. Workbench with active content search but 0 hits still preserves New File modal
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "DEFINITELY_ZERO_HITS_TOKEN_XYZ"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await pilot.pause()
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause()

        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()

        # 3. Workbench WITH active content matches, but Dual Split Pane B active -> preserves New File / New Folder modals!
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await pilot.pause()
        assert app.content_search_active is True

        await _open_dual_split_and_focus_pane_b(app, pilot)
        cursor_before = app.content_match_cursor

        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == cursor_before
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == cursor_before
        await pilot.press("escape")
        await pilot.pause()

        # 4. Explorer outside active content search also preserves `n` and `N` modals
        await _close_dual_split_if_open(app, pilot)
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause()
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        assert app.explorer_content_active is False

        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()


@pytest.mark.asyncio
async def test_contextual_n_and_N_step_active_content_matches_in_workbench_and_explorer(tmp_path: Path) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(140, 38), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        # 1. Workbench with active content matches -> `n`/`N` step matches without opening NamePromptModal
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await pilot.pause()

        await _select_tree_entry(app, pilot, "multi_hit.txt")
        assert app.content_match_cursor == 0

        await pilot.press("n")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 1

        await pilot.press("N")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 0


        # 2. Explorer with active content matches -> `n`/`N` step matches without opening NamePromptModal
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        app._explorer_load_dir(str(ws))
        await pilot.pause()

        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        multi_idx = next(i for i, h in enumerate(app.explorer_content_hits) if h.name == "multi_hit.txt")
        app.explorer_set_right_cursor(multi_idx)
        await pilot.pause()
        assert app.content_match_cursor == 0

        await pilot.press("n")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 1

        await pilot.press("N")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 0


@pytest.mark.asyncio
async def test_e5_f13_f14_f15_f16_f18_explorer_content_state_machine_and_pane_b(tmp_path: Path) -> None:
    """E5 regressions covering F-13 (jump_pin), F-14 (mark/sort), F-15 (Pane B), F-16 (toggle f), F-18 (click cursor)."""
    ws = _build_multiline_match_workspace(tmp_path)
    ws2 = tmp_path / "other_ws"
    ws2.mkdir()
    (ws2 / "clean.txt").write_text("nothing here\n", encoding="utf-8")

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    from folio.bookmarks import BookmarkStore
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(ws2), label="OtherWS", group="General")

    app = _make_app(tmp_path, ws, explore=True, layout_mode="big")
    app.bookmarks = store

    async with app.run_test(size=(150, 38), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()
        assert app.explorer_content_active is True
        assert len(app.explorer_content_hits) == 2

        # F-18: Advance content_match_cursor then click another hit -> resets content_match_cursor to 0
        app.explorer_set_right_cursor(0)
        app.content_match_cursor = 1
        app.explorer_click_select("right", 1)
        await pilot.pause()
        assert app.explorer_right_cursor == 1
        assert app.content_match_cursor == 0

        # F-14: explorer_toggle_mark() with default pane marks the highlighted ContentHit (index 1), not folder 0
        app.explorer_toggle_mark()
        await pilot.pause()
        assert app.marked.contains(app.explorer_content_hits[1].path)

        # F-15: Streaming SearchProgress must NOT overwrite Pane B Dossier when Pane B is active
        await pilot.press("S")
        await pilot.pause()
        await pilot.press("backslash")
        await pilot.pause()
        assert app._is_pane_b_active() is True
        insp_before = app.query_one("#inspector", DossierInspector).query_one("#inspector-body", Static).render().plain
        assert "PANE B DOSSIER" in insp_before
        from folio.app import ExplorerContentEventMessage
        from folio.search import SearchProgress
        app.post_message(
            ExplorerContentEventMessage(
                SearchProgress(
                    generation=app.explorer_content_generation,
                    seq=app.explorer_content_last_seq + 1,
                    query="TARGET_TOKEN",
                    hits=app.explorer_content_hits,
                    searched_files=2,
                    dirs_scanned=1,
                    engine="py",
                )
            )
        )
        await pilot.pause()
        insp_after = app.query_one("#inspector", DossierInspector).query_one("#inspector-body", Static).render().plain
        assert "PANE B DOSSIER" in insp_after
        await pilot.press("S")
        await pilot.pause()

        # F-16: Toggling Explorer -> Workbench (`f`) clears explorer_content_active cleanly
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "workbench"
        assert app.explorer_content_active is False

        # F-13: action_jump_pin from Explorer cancels & clears explorer_content_active
        await pilot.press("f")
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()
        assert app.explorer_content_active is True
        app.action_jump_pin(1)
        await pilot.pause()
        assert app.view_mode == "workbench"
        assert app.explorer_content_active is False


@pytest.mark.asyncio
async def test_e5_f20_cjk_wide_chars_preserve_shaded_metadata_column(tmp_path: Path) -> None:
    """E5 regression for F-20: CJK wide chars keep panel-shaded HITS / SIZE metadata visible inside width."""
    ws = tmp_path / "cjk_ws"
    ws.mkdir()
    cjk_file = ws / "日本語テストファイル名.txt"
    cjk_file.write_text("データ設定値 TORQUE_CJK 確認文字列テスト長いテキスト\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TORQUE_CJK"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        await pilot.pause()

        pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        rendered = pane.render()
        w = pane.content_size.width
        hit_rows = [ln for ln in rendered.plain.splitlines() if "TORQUE_CJK" in ln or "日本語" in ln]
        assert hit_rows
        for ln in hit_rows:
            assert cell_len(ln) <= w
            assert "1×" in ln, f"F-20: CJK wide chars pushed HITS column off-screen: {ln!r}"
