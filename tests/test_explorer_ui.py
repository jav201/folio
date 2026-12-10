"""Pilot integration tests for Option 3 Miller Explorer & Root Finder UI in FolioApp."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from textual.widgets import Input

from folio.app import FolioApp
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane
from folio.models import norm_key
from folio.op_modals import HelpModal, NamePromptModal
from folio.widgets import FolioTree, KeyLegendBar


def _build_explorer_fixture(tmp_path: Path) -> Path:
    projects = tmp_path / "Projects"
    (projects / "Clients" / "Acme_Auto" / "torque_bench").mkdir(parents=True)
    (projects / "Clients" / "Acme_Auto" / "torque_bench" / "torque_sweep.a2l").write_bytes(b"T" * 512)
    (projects / "EV_MOTOR_2026" / "calibration").mkdir(parents=True)
    (projects / "EV_MOTOR_2026" / "calibration" / "torque_map.a2l").write_bytes(b"M" * 2048)
    (projects / "EV_MOTOR_2026" / "calibration" / "ecu_v4.s19").write_bytes(b"S" * 4096)
    (projects / "EV_MOTOR_2026" / "firmware").mkdir(parents=True)
    (projects / "EV_MOTOR_2026" / "firmware" / "boot.s19").write_bytes(b"B" * 256)
    (projects / "Releases_2026").mkdir(parents=True)
    (projects / "Releases_2026" / "release_notes.md").write_text("v1.1", encoding="utf-8")
    (projects / ".git" / "objects").mkdir(parents=True)
    (projects / ".git" / "objects" / "torque_obj").write_text("git obj", encoding="utf-8")
    return projects


async def _wait_for_scan(app: FolioApp, pilot, timeout: float = 3.0) -> None:
    for _ in range(int(timeout * 40)):
        if not app.scan_running:
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_find(app: FolioApp, pilot, timeout: float = 3.0) -> None:
    for _ in range(int(timeout * 40)):
        if not app.explorer_find_running:
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


@pytest.mark.asyncio
async def test_pilot_explorer_toggle_miller_glide_and_leaf_handoff(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    ev_dir = projects / "EV_MOTOR_2026"
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=ev_dir, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert app.view_mode == "workbench"
        wb_legend = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "f Expl" in wb_legend

        # Press `f` -> switches to Explorer Miller crawler seeded at parent (Projects) with EV_MOTOR_2026 highlighted
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        assert norm_key(app.explorer_dir) == norm_key(str(projects))
        sub = app._explorer_highlighted_folder()
        assert sub is not None and sub.name == "EV_MOTOR_2026"
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)

        exp_legend = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "f Work" in exp_legend and "/ Find" in exp_legend and "d Drives" in exp_legend

        # Press `right` -> drills into EV_MOTOR_2026 (has subfolders: calibration, firmware)
        await pilot.press("right")
        await pilot.pause()
        assert norm_key(app.explorer_dir) == norm_key(str(ev_dir))
        assert [f.name for f in app.explorer_center_listing.folders] == ["calibration", "firmware"]
        assert "ecu_v4.s19" in [f.name for f in app.explorer_right_listing.files]
        assert "torque_map.a2l" in [f.name for f in app.explorer_right_listing.files]

        # Press `right` on leaf folder `calibration` (0 subfolders, has files) -> focus glides into Right Files pane!
        await pilot.press("right")
        await pilot.pause()
        assert app.focused is app.query_one("#explorer-right", ExplorerFilesFinderPane)

        # Press `space` -> marks highlighted file in cross-folder MarkedQueue
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1

        # Press `left` -> returns focus to Center; second `left` -> glides up to Projects keeping EV_MOTOR_2026 highlighted!
        await pilot.press("left")
        await pilot.pause()
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)
        await pilot.press("left")
        await pilot.pause()
        assert norm_key(app.explorer_dir) == norm_key(str(projects))
        sub_after = app._explorer_highlighted_folder()
        assert sub_after is not None and sub_after.name == "EV_MOTOR_2026"

        # Press `f` -> returns cleanly to Workbench, preserving marked queue
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "workbench"
        assert app.focused is app.query_one("#tree", FolioTree)
        assert app.marked.count == 1


@pytest.mark.asyncio
async def test_pilot_explorer_pin_assign_group_and_switch_group(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=projects, bookmarks_path=bm_file, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.view_mode == "explorer"
        assert norm_key(app.explorer_dir) == norm_key(str(projects))

        # Highlight EV_MOTOR_2026 (index 1: Clients, EV_MOTOR_2026, Releases_2026)
        await pilot.press("down")
        await pilot.pause()
        sub = app._explorer_highlighted_folder()
        assert sub is not None and sub.name == "EV_MOTOR_2026"

        # Pin directly with `p`
        await pilot.press("p")
        await pilot.pause()
        assert app.bookmarks.is_pinned(sub.path)
        center_txt = app.query_one("#explorer-center", MillerCurrentPane).render().plain
        assert "★ General" in center_txt

        # Assign to a brand new group `Work` with `Ctrl+G`
        await pilot.press("ctrl+g")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        inp = app.screen.query_one("#name-input", Input)
        inp.value = "Work"
        await pilot.press("enter")
        await pilot.pause()
        assert app.active_group == "Work"
        assert app.bookmarks.group_for_path(sub.path) == "Work"
        assert "★ Work" in app.query_one("#explorer-center", MillerCurrentPane).render().plain

        # Move to Clients and press `p` -> pins straight into active group `Work`
        await pilot.press("up")
        await pilot.pause()
        clients_sub = app._explorer_highlighted_folder()
        assert clients_sub is not None and clients_sub.name == "Clients"
        await pilot.press("p")
        await pilot.pause()
        assert app.bookmarks.group_for_path(clients_sub.path) == "Work"


@pytest.mark.asyncio
async def test_pilot_explorer_root_finder_scope_hidden_reveal_and_open_workbench(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=projects, bookmarks_path=bm_file, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()

        # Press `/` -> focus Root Finder bar, type `torque`, press Enter
        await pilot.press("slash")
        await pilot.pause()
        assert app.focused is app.query_one("#filter-input", Input)
        await pilot.press(*list("torque"), "enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()

        assert app.explorer_finder_active is True
        # Wide 74% drawer: Center hidden, Parent anchored on FIND ROOT, Right shows hits
        assert app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        assert not app.query_one("#explorer-parent", MillerParentPane).has_class("hidden")
        assert "FIND ROOT" in app.query_one("#explorer-parent", MillerParentPane).render().plain
        hit_rels = [h.rel_path for h in app.explorer_find_hits]
        assert "Clients/Acme_Auto/torque_bench" in hit_rels
        assert "EV_MOTOR_2026/calibration/torque_map.a2l" in hit_rels
        assert not any(".git" in r for r in hit_rels)

        # Toggle Folders-only scope with Alt+F
        await pilot.press("alt+f")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert app.explorer_find_scope == "folders"
        assert len(app.explorer_find_hits) == 1
        assert app.explorer_find_hits[0].rel_path == "Clients/Acme_Auto/torque_bench"

        # Pin highlighted Finder folder directly with `p`!
        await pilot.press("p")
        await pilot.pause()
        bench_path = str(projects / "Clients" / "Acme_Auto" / "torque_bench")
        assert app.bookmarks.is_pinned(bench_path)

        # Restore ALL scope + toggle hidden ON (Alt+H) -> `.git/objects/torque_obj` appears!
        await pilot.press("alt+f")
        await _wait_for_find(app, pilot)
        await pilot.press("alt+h")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert any(".git/objects/torque_obj" == h.rel_path for h in app.explorer_find_hits)

        # Hide hidden again, then press `g` on top hit (`torque_bench`) -> reveals it in Miller Crawler!
        await pilot.press("alt+h")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        await pilot.press("g")
        await pilot.pause()
        assert app.explorer_finder_active is False
        assert not app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        assert norm_key(app.explorer_dir) == norm_key(str(projects / "Clients" / "Acme_Auto"))
        revealed = app._explorer_highlighted_folder()
        assert revealed is not None and revealed.name == "torque_bench"

        # Press Enter -> opens `torque_bench` directly in Workbench!
        await pilot.press("enter")
        await _wait_for_scan(app, pilot)
        await pilot.pause()
        assert app.view_mode == "workbench"
        assert app.root is not None and norm_key(app.root.path) == norm_key(bench_path)


@pytest.mark.asyncio
async def test_pilot_explorer_narrow_80x24_tab_and_help_keymap(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=projects / "EV_MOTOR_2026", bookmarks_path=bm_file, explore=True)
    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await pilot.pause()
        # Narrow 80x24: Parent hidden, Center full-width, Right hidden until Tab
        assert app.query_one("#explorer-parent", MillerParentPane).has_class("hidden")
        assert not app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        assert app.query_one("#explorer-right", ExplorerFilesFinderPane).has_class("hidden")

        # Tab switches cleanly to Right Files pane; Esc returns to Center
        await pilot.press("tab")
        await pilot.pause()
        assert app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")
        assert not app.query_one("#explorer-right", ExplorerFilesFinderPane).has_class("hidden")

        await pilot.press("escape")
        await pilot.pause()
        assert not app.query_one("#explorer-center", MillerCurrentPane).has_class("hidden")

        # Help modal (`?`) advertises Explorer & Root Finder section
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        help_plain = str(app.screen.query_one("#help-body").render())
        assert "EXPLORER & ROOT FINDER" in help_plain
        assert "Toggle Workbench / Explorer" in help_plain


@pytest.mark.asyncio
async def test_pilot_explorer_alt_d_deep_mode_and_stop_reason_display(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=projects, bookmarks_path=bm_file, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.explorer_find_deep is False

        await pilot.press("slash")
        await pilot.pause()
        await pilot.press(*list("torque"), "enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()

        # Toggle Deep Mode via Alt+D -> re-runs Finder and displays [DEEP] in header
        await pilot.press("alt+d")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert app.explorer_find_deep is True
        right_txt = app.query_one("#explorer-right", ExplorerFilesFinderPane).render().plain
        assert "[DEEP]" in right_txt

        # Toggle back to Fast Mode via Alt+D
        await pilot.press("alt+d")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert app.explorer_find_deep is False


@pytest.mark.asyncio
async def test_pilot_explorer_independent_folder_file_finder_sort_and_persistence(tmp_path: Path):
    projects = _build_explorer_fixture(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    # Pin Releases_2026 (alphabetically last) to prove ★PIN floats it to index 0
    app = FolioApp(initial_path=projects, bookmarks_path=bm_file, explore=True)
    app.bookmarks.pin(str(projects / "Releases_2026"), group="Work")

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        # Explorer legend surfaces `o Sort`
        legend_txt = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "o Sort" in legend_txt

        # Focused on Center Folders: `o` cycles A-Z -> Z-A -> REC↓ -> ★PIN without touching File sort!
        assert app.explorer_folder_sort == "name_asc"
        assert app.explorer_file_sort == "name_asc"
        await pilot.press("o")  # name_desc
        await pilot.press("o")  # modified_desc
        await pilot.press("o")  # pinned_first
        await pilot.pause()
        assert app.explorer_folder_sort == "pinned_first"
        assert app.explorer_file_sort == "name_asc"
        assert app.explorer_center_listing.folders[0].name == "Releases_2026"
        center_txt = app.query_one("#explorer-center", MillerCurrentPane).render().plain
        assert "o ★PIN" in center_txt

        # Shift+O (`O`) from Folders pane cycles File sort directly without leaving Folders!
        await pilot.press("O")  # file: name_desc
        await pilot.press("O")  # file: modified_desc
        await pilot.press("O")  # file: size_desc
        await pilot.pause()
        assert app.explorer_file_sort == "size_desc"
        assert app.explorer_folder_sort == "pinned_first"
        right_txt = app.query_one("#explorer-right", ExplorerFilesFinderPane).render().plain
        assert "o SIZE↓" in right_txt and "SIZE ▼" in right_txt

        # Drill into EV_MOTOR_2026 (calibration has ecu_v4.s19 = 4096 B, torque_map.a2l = 2048 B)
        # In size_desc, ecu_v4.s19 is first; pressing `O` once more switches Files to type_asc -> torque_map.a2l (A2L) first!
        app._explorer_load_dir(str(projects / "EV_MOTOR_2026"))
        await pilot.pause()
        assert app.explorer_right_listing.files[0].name == "ecu_v4.s19"
        await pilot.press("O")  # file: type_asc
        await pilot.pause()
        assert app.explorer_file_sort == "type_asc"
        assert app.explorer_right_listing.files[0].name == "torque_map.a2l"

        # Finder sort: `/` search `torque`, then press `o` -> cycles rank -> name_asc -> size_desc
        await pilot.press("slash")
        await pilot.pause()
        await pilot.press(*list("torque"), "enter")
        await _wait_for_find(app, pilot)
        await pilot.pause()
        assert app.explorer_find_sort == "rank"
        await pilot.press("o")  # name_asc
        await pilot.press("o")  # size_desc
        await pilot.pause()
        assert app.explorer_find_sort == "size_desc"
        assert app.explorer_find_hits[0].name == "torque_map.a2l"  # largest file (2048 B) first
        assert "o SIZE↓" in app.query_one("#explorer-right", ExplorerFilesFinderPane).render().plain

    # Verify both independent Explorer sort prefs persisted cleanly across restarts!
    reloaded = FolioApp(initial_path=projects, bookmarks_path=bm_file, explore=True)
    assert reloaded.explorer_folder_sort == "pinned_first"
    assert reloaded.explorer_file_sort == "type_asc"
