"""Tests for Folio v2.5 Increment FL-3: Alt+Z Full-Canvas Pane Zoom & Live Telemetry Strip."""
from __future__ import annotations

from pathlib import Path

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual.widgets import Input

from folio.app import FolioApp
from folio.models import Entry
from folio.op_modals import KEYMAP_ALIAS_ACTIONS, KEYMAP_SECTIONS, audit_keymap_coverage
from folio.widgets import DossierInspector, EventLog, FolioTree, QuickDock, SecondaryFolderPane, TopBar


def _mk_workspace(tmp_path: Path) -> Path:
    root = tmp_path / "fl3_ws"
    root.mkdir()
    (root / "notes.txt").write_text("alpha telemetry line\nbeta telemetry line\n", encoding="utf-8")
    (root / "firmware.bin").write_bytes(bytes(range(256)) * 2)
    sub = root / "sub"
    sub.mkdir()
    (sub / "app.py").write_text("def run():\n    return 'telemetry'\n", encoding="utf-8")
    return root


def _static_text(widget) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


async def _wait_scan(app: FolioApp, pilot, max_steps: int = 30) -> None:
    for _ in range(max_steps):
        await pilot.pause(0.05)
        if not app.scan_running:
            break


def test_keymap_and_binding_invariants_keep_z_for_zip() -> None:
    by_key = {b.key: b.action for b in FolioApp.BINDINGS if hasattr(b, "key")}
    assert by_key["z"] == "zip_op"
    assert by_key["alt+z"] == "toggle_pane_zoom"

    undocumented, phantom = audit_keymap_coverage(FolioApp.BINDINGS)
    assert undocumented == ()
    assert phantom == ()
    assert KEYMAP_ALIAS_ACTIONS["toggle_pane_zoom"] == "toggle_dual_split"
    assert len(KEYMAP_SECTIONS) == 6
    for _title, _accent, rows in KEYMAP_SECTIONS:
        for key_lbl, _desc, _act in rows:
            assert cell_len(key_lbl) <= 10, f"Key label too wide: {key_lbl!r}"


@pytest.mark.asyncio
async def test_alt_z_zooms_inspector_to_full_canvas_and_tier_l_hex(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    root = _mk_workspace(tmp_path)
    app = FolioApp(initial_path=str(root), bookmarks_path=tmp_path / "bm.json", palette_name="corgi")
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        # Select firmware.bin so DossierInspector shows binary hex preview
        for idx, row in enumerate(tree.rows):
            entry = row[0] if isinstance(row, tuple) else getattr(row, "entry", None)
            if isinstance(entry, Entry) and entry.name == "firmware.bin":
                tree.cursor = idx
                break
        app.refresh_surfaces()
        await pilot.pause(0.05)

        assert not app.is_big_screen
        assert app._preview_profile() == (False, 8)
        assert "ZOOM" not in _static_text(app.query_one("#top-bar", TopBar))

        insp = app.query_one("#inspector", DossierInspector)
        insp.focus()
        await pilot.pause(0.05)
        await pilot.press("alt+z")
        await pilot.pause(0.08)

        assert app.zoomed_pane == "inspector"
        assert "ZOOM" in _static_text(app.query_one("#top-bar", TopBar))
        assert app.query_one("#dock", QuickDock).has_class("hidden")
        assert app.query_one("#center-stack").has_class("hidden")
        assert not insp.has_class("hidden")
        assert insp.size.width >= 116
        assert app._preview_profile() == (True, 16)

        # Second Alt+Z restores normal multi-pane layout
        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert app.zoomed_pane is None
        assert "ZOOM" not in _static_text(app.query_one("#top-bar", TopBar))
        assert not app.query_one("#dock", QuickDock).has_class("hidden")
        assert not app.query_one("#center-stack").has_class("hidden")
        assert app._preview_profile() == (False, 8)


@pytest.mark.asyncio
async def test_escape_unzooms_tree_without_clearing_filter(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    root = _mk_workspace(tmp_path)
    app = FolioApp(initial_path=str(root), bookmarks_path=tmp_path / "bm.json", palette_name="workbench")
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_scan(app, pilot)
        app.filter_query = "notes"
        app.query_one("#tree", FolioTree).rebuild(preserve=True)
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause(0.05)

        await pilot.press("alt+z")
        await pilot.pause(0.05)
        assert app.zoomed_pane == "tree"
        assert app.query_one("#inspector", DossierInspector).has_class("hidden")

        # First Esc unzooms WITHOUT clearing active filter
        await pilot.press("escape")
        await pilot.pause(0.05)
        assert app.zoomed_pane is None
        assert app.filter_query == "notes"
        assert not app.query_one("#inspector", DossierInspector).has_class("hidden")


@pytest.mark.asyncio
async def test_alt_z_zooms_bash_drawer_and_first_esc_only_unzooms(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    root = _mk_workspace(tmp_path)
    app = FolioApp(initial_path=str(root), bookmarks_path=tmp_path / "bm.json", palette_name="darkside")
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_scan(app, pilot)
        app.action_toggle_bash_drawer()
        await pilot.pause(0.05)
        assert app.bash_drawer_open
        assert app.focused is app.query_one("#bash-input", Input)
        docked_h = app.bash_drawer.size.height

        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert app.zoomed_pane == "bash-drawer"
        assert app.query_one("#workspace").has_class("hidden")
        assert app.bash_drawer.size.height > docked_h + 10

        # First Esc unzooms back to docked drawer without closing shell
        await pilot.press("escape")
        await pilot.pause(0.08)
        assert app.zoomed_pane is None
        assert app.bash_drawer_open
        assert not app.query_one("#workspace").has_class("hidden")

        # Second Esc closes drawer
        await pilot.press("escape")
        await pilot.pause(0.05)
        assert not app.bash_drawer_open


@pytest.mark.asyncio
async def test_alt_z_zooms_explorer_right_and_dual_pane_b(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    root = _mk_workspace(tmp_path)
    app = FolioApp(initial_path=str(root), bookmarks_path=tmp_path / "bm.json", palette_name="blueprint")
    async with app.run_test(size=(120, 34)) as pilot:
        await _wait_scan(app, pilot)
        # Switch to Explorer and zoom #explorer-right
        app.action_toggle_explorer()
        await pilot.pause(0.08)
        exp_right = app.query_one("#explorer-right")
        exp_right.focus()
        await pilot.pause(0.05)
        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert app.zoomed_pane == "explorer-right"
        assert app.query_one("#explorer-parent").has_class("hidden")
        assert app.query_one("#explorer-center").has_class("hidden")
        assert exp_right.size.width >= 116
        await pilot.press("alt+z")
        await pilot.pause(0.05)
        assert app.zoomed_pane is None

        # Open Dual-Folder split and zoom #pane-b
        app.action_toggle_dual_split()
        await pilot.pause(0.08)
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        pane_b.focus()
        await pilot.pause(0.05)
        await pilot.press("alt+z")
        await pilot.pause(0.08)
        assert app.zoomed_pane == "pane-b"
        assert app.query_one("#explorer-row").has_class("hidden")
        assert not pane_b.has_class("hidden")

        # Closing Dual Split automatically validates and clears zoom
        app.action_toggle_dual_split()
        await pilot.pause(0.05)
        assert app.zoomed_pane is None


@pytest.mark.asyncio
async def test_event_log_live_telemetry_strip_ring_width_and_restore(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("FOLIO_HOME", str(tmp_path / "cfg"))
    root = _mk_workspace(tmp_path)
    app = FolioApp(initial_path=str(root), bookmarks_path=tmp_path / "bm.json", palette_name="ledger")
    async with app.run_test(size=(80, 24)) as pilot:
        await _wait_scan(app, pilot)
        ev = app.query_one("#event-log", EventLog)
        # After scan completes, live telemetry must be cleanly cleared
        assert not ev.has_live_telemetry

        ev.record("Baseline ready message", severity="information")
        baseline_txt = _static_text(ev.latest)
        assert "Baseline ready message" in baseline_txt

        # Push 20 updates — ring stays bounded at maxlen=12
        for i in range(1, 21):
            ev.set_live_telemetry("SCAN", i * 10, f"{i}/20 dirs · very_long_folder_name_that_clips_cleanly")
        assert ev.has_live_telemetry
        assert len(ev._live_ring) == 12

        live_txt = _static_text(ev.latest)
        assert "● LIVE" in live_txt
        assert "SCAN" in live_txt
        assert "200" in live_txt
        # Narrow-safe: zero wide emoji (every glyph cell_len <= 1) and fits 80-col width
        for ch in live_txt:
            assert cell_len(ch) <= 1, f"Wide glyph found in live strip: {ch!r}"
        assert cell_len(live_txt) <= 78

        # Mismatched label clear must NOT clear active SCAN strip
        ev.clear_live_telemetry(label="SEARCH")
        assert ev.has_live_telemetry

        # Matching label clear restores normal latest event row
        ev.clear_live_telemetry(label="SCAN")
        assert not ev.has_live_telemetry
        assert "Baseline ready message" in _static_text(ev.latest)
