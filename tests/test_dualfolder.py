"""End-to-end Textual Pilot tests for Option A Stacked Dual-Folder Split (Increment 1)."""
from __future__ import annotations

from pathlib import Path

import pytest

from folio.app import FolioApp
from folio.op_modals import NamePromptModal, OperationReviewModal, ZipCreateModal
from folio.widgets import CockpitConsole, DossierInspector, FolioTree, KeyLegendBar, QuickDock, SecondaryFolderPane


def _make_dual_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    dir_a = tmp_path / "source_workspace"
    dir_b = tmp_path / "target_deliverable"
    dir_c = tmp_path / "archive_vault"
    for d in (dir_a, dir_b, dir_c):
        d.mkdir()

    (dir_a / "alpha.txt").write_text("alpha payload\nline 2\n", encoding="utf-8")
    (dir_a / "beta.txt").write_text("beta payload\n", encoding="utf-8")
    (dir_a / "gamma.txt").write_text("gamma payload\n", encoding="utf-8")

    (dir_b / "sub_b").mkdir()
    (dir_b / "sub_b" / "nested.md").write_text("# Nested doc\nhello from nested\n", encoding="utf-8")
    (dir_b / "dest_note.txt").write_text("target folder readme line\nsecond line\n", encoding="utf-8")
    (dir_b / "report_01.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    (dir_b / "report_02.csv").write_text("a,b\n3,4\n", encoding="utf-8")
    (dir_b / "report_03.csv").write_text("a,b\n5,6\n", encoding="utf-8")

    (dir_c / "vault.log").write_text("archived log entry\n", encoding="utf-8")
    return dir_a, dir_b, dir_c


async def _wait_scan(app: FolioApp, pilot) -> None:
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


@pytest.mark.asyncio
async def test_dual_split_toggle_cockpit_synergy_and_seeding(tmp_path: Path):
    dir_a, dir_b, _dir_c = _make_dual_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"
    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(dir_a))
    app.bookmarks.pin(str(dir_b))

    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await _wait_scan(app, pilot)

        cockpit = app.query_one("#cockpit-console", CockpitConsole)
        tree = app.query_one("#tree", FolioTree)
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        dock = app.query_one("#dock", QuickDock)

        assert app.dual_open is False
        assert not cockpit.has_class("hidden")
        assert pane_b.has_class("hidden")
        assert not tree.has_class("dual-top")
        assert "Split" in app.query_one("#key-legend", KeyLegendBar).render().plain

        # Press S -> opens Option A Dual Split, seeds Pane B from pin [2], auto-tucks CockpitConsole
        await pilot.press("S")
        await pilot.pause()

        assert app.dual_open is True
        assert app.dual_active_pane == "A"
        assert Path(app.pane_b_dir).resolve() == dir_b.resolve()
        assert not pane_b.has_class("hidden")
        assert tree.has_class("dual-top")
        assert cockpit.has_class("hidden")
        assert app.cockpit_console_open is True  # User preference preserved for restore

        assert "PANE A · ACTIVE" in tree.render().plain
        assert "PANE B · → TARGET" in pane_b.render().plain
        assert "DUAL" in str(app.query_one("#top-bar").render())
        dock_txt = dock.render().plain
        assert "[A]" in dock_txt
        assert "[B]" in dock_txt

        # Saved in bookmarks.json prefs
        assert Path(app.bookmarks.get_pref("dual_pane_b_path", "")).resolve() == dir_b.resolve()

        # Press S again -> closes Dual Split & restores CockpitConsole automatically
        await pilot.press("S")
        await pilot.pause()

        assert app.dual_open is False
        assert pane_b.has_class("hidden")
        assert not tree.has_class("dual-top")
        assert not cockpit.has_class("hidden")
        assert tree.has_focus


@pytest.mark.asyncio
async def test_dual_pane_switching_navigation_sort_and_live_dossier(tmp_path: Path):
    dir_a, dir_b, _dir_c = _make_dual_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"
    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(dir_b))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.pause()

        tree = app.query_one("#tree", FolioTree)
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        insp = app.query_one("#inspector", DossierInspector)

        # Jump to Pane B with backslash
        await pilot.press("backslash")
        await pilot.pause()
        assert app.dual_active_pane == "B"
        assert pane_b.has_focus
        assert "PANE A · → TARGET" in tree.render().plain
        assert "PANE B · ACTIVE" in pane_b.render().plain
        # Pane B cursor 0 is folder 'sub_b' -> Live Dossier updates to PANE B DOSSIER
        dossier_txt = str(app.query_one("#inspector-body").render())
        assert "PANE B DOSSIER" in dossier_txt
        assert "sub_b" in dossier_txt
        assert "nested.md" in dossier_txt

        # Drill into 'sub_b' with Enter, then step back up with Backspace
        await pilot.press("enter")
        await pilot.pause()
        assert Path(app.pane_b_dir).resolve() == (dir_b / "sub_b").resolve()
        assert "nested.md" in pane_b.render().plain

        await pilot.press("backspace")
        await pilot.pause()
        assert Path(app.pane_b_dir).resolve() == dir_b.resolve()
        assert app.selected_entry() is not None
        assert app.selected_entry().name == "sub_b"

        # Move down to 'dest_note.txt' -> Live Dossier shows real file preview
        await pilot.press("down")
        await pilot.pause()
        assert app.selected_entry() is not None
        assert app.selected_entry().name == "dest_note.txt"
        file_dossier = str(app.query_one("#inspector-body").render())
        assert "PANE B DOSSIER" in file_dossier
        assert "target folder readme line" in file_dossier

        # Enter on file in Pane B focuses #inspector; Left returns focus cleanly to #pane-b
        await pilot.press("enter")
        await pilot.pause()
        assert insp.has_focus
        await pilot.press("left")
        await pilot.pause()
        assert pane_b.has_focus

        # Sort cycle in Pane B with o
        assert app.pane_b_sort == "name_asc"
        await pilot.press("o")
        await pilot.pause()
        assert app.pane_b_sort == "name_desc"
        assert "o Z-A" in pane_b.render().plain

        # Alt+Up jumps back to Pane A; Alt+Down jumps to Pane B
        await pilot.press("alt+up")
        await pilot.pause()
        assert app.dual_active_pane == "A"
        assert tree.has_focus
        await pilot.press("alt+down")
        await pilot.pause()
        assert app.dual_active_pane == "B"
        assert pane_b.has_focus

        # Direct click on #tree row (accounting for 2-row dual header) switches active pane to A
        await pilot.click("#tree", offset=(8, 3))
        await pilot.pause()
        assert app.dual_active_pane == "A"
        assert tree.has_focus
        assert tree.cursor == 1  # row 0 is y=2 (root), row 1 is y=3 (alpha.txt)

        # Direct click on #pane-b row switches active pane back to B
        await pilot.click("#pane-b", offset=(8, 2))
        await pilot.pause()
        assert app.dual_active_pane == "B"
        assert pane_b.has_focus


@pytest.mark.asyncio
async def test_dual_pane_b_five_way_multiselect_and_contextual_legend(tmp_path: Path):
    dir_a, dir_b, _dir_c = _make_dual_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"
    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(dir_b))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.press("backslash")
        await pilot.pause()

        # 1. Space marks cursor 0 (sub_b) and auto-advances to cursor 1 (dest_note.txt)
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1
        assert app.pane_b_cursor == 1
        legend_txt = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "1 MARKED -> PANE A" in legend_txt
        assert "Copy->A" in legend_txt

        # 2. Shift+Down range-marks cursor 1 + cursor 2
        await pilot.press("shift+down")
        await pilot.pause()
        assert app.marked.count == 3
        assert app.pane_b_cursor == 2

        # Clear marks (X)
        await pilot.press("X")
        await pilot.pause()
        assert app.marked.count == 0

        # 3. Visual Range mode (v) sweep + retract + Esc exit
        await pilot.press("v")
        await pilot.pause()
        assert "VISUAL" in app.query_one("#key-legend", KeyLegendBar).render().plain
        await pilot.press("down")
        await pilot.press("down")
        await pilot.pause()
        assert app.marked.count == 3
        await pilot.press("up")
        await pilot.pause()
        assert app.marked.count == 2
        await pilot.press("escape")
        await pilot.pause()
        assert app.pane_b_visual_anchor is None
        assert app.marked.count == 2

        # 4. Ctrl+A selects all 5 items in Pane B, second Ctrl+A clears them all
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 5
        await pilot.press("ctrl+a")
        await pilot.pause()
        assert app.marked.count == 0

        # 5. Mouse Ctrl+Click & Shift+Click on Pane B rows (header is 2 lines: y=0 banner, y=1 cols)
        await pilot.click("#pane-b", offset=(8, 3), control=True)  # row 1
        await pilot.pause()
        assert app.marked.count == 1
        await pilot.click("#pane-b", offset=(8, 5), shift=True)  # rows 1..3
        await pilot.pause()
        assert app.marked.count == 3


@pytest.mark.asyncio
async def test_dual_pane_pin_routing_and_new_file_folder_creation(tmp_path: Path):
    dir_a, dir_b, dir_c = _make_dual_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"
    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(dir_a))
    app.bookmarks.pin(str(dir_b))
    app.bookmarks.pin(str(dir_c))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.press("backslash")
        await pilot.pause()

        # With Pane B active, pressing '3' loads pin [3] (dir_c) into Pane B while Pane A stays on dir_a
        await pilot.press("3")
        await pilot.pause()
        assert Path(app.pane_b_dir).resolve() == dir_c.resolve()
        assert app.root is not None and Path(app.root.path).resolve() == dir_a.resolve()
        assert app.query_one("#pane-b", SecondaryFolderPane).has_focus

        # n (New File with exact extension) in Pane B creates directly inside dir_c and auto-selects it
        await pilot.press("n")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        app.screen.query_one("#name-input").value = "deploy_check.ps1"
        await pilot.press("enter")
        await pilot.pause()

        created_file = dir_c / "deploy_check.ps1"
        assert created_file.is_file()
        assert not (dir_c / "deploy_check.ps1.txt").exists()
        assert app.selected_entry() is not None
        assert app.selected_entry().name == "deploy_check.ps1"

        # N (New Folder) in Pane B creates subfolder directly inside dir_c and auto-selects it
        await pilot.press("N")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        app.screen.query_one("#name-input").value = "stage_out"
        await pilot.press("enter")
        await pilot.pause()

        created_dir = dir_c / "stage_out"
        assert created_dir.is_dir()
        assert app.selected_entry() is not None
        assert app.selected_entry().name == "stage_out"

        # Switch to Pane A (\) and press '2' -> loads dir_b into Pane A without touching Pane B
        await pilot.press("backslash")
        await pilot.pause()
        await pilot.press("2")
        await _wait_scan(app, pilot)
        assert app.root is not None and Path(app.root.path).resolve() == dir_b.resolve()
        assert Path(app.pane_b_dir).resolve() == dir_c.resolve()


@pytest.mark.asyncio
async def test_dual_pane_bidirectional_copy_move_and_zip_auto_target_and_live_refresh(tmp_path: Path):
    dir_a, dir_b, _dir_c = _make_dual_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"
    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(dir_b))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.pause()
        assert Path(app.pane_b_dir).resolve() == dir_b.resolve()

        # 1. Pane A -> Pane B Copy (2 marked files, destination auto-filled to dir_b)
        await pilot.press("down")  # alpha.txt
        await pilot.press("space")  # mark alpha.txt, advance to beta.txt
        await pilot.press("space")  # mark beta.txt, advance to gamma.txt
        await pilot.pause()
        assert app.marked.count == 2

        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)
        assert Path(app.screen.query_one("#op-dest").value).resolve() == dir_b.resolve()
        await pilot.click("#op-commit")
        await _wait_scan(app, pilot)

        assert (dir_b / "alpha.txt").is_file()
        assert (dir_b / "beta.txt").is_file()
        # Pane B refreshed live without manual rescan
        pane_b_names = {f.name for f in app.pane_b_listing.files}
        assert "alpha.txt" in pane_b_names
        assert "beta.txt" in pane_b_names

        # 2. Pane A -> Pane B Move (gamma.txt)
        await pilot.press("X")
        await pilot.pause()
        tree = app.query_one("#tree", FolioTree)
        for idx, (ent, _, _) in enumerate(tree.rows):
            if ent.name == "gamma.txt":
                tree.cursor = idx
                break
        await pilot.press("m")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)
        assert Path(app.screen.query_one("#op-dest").value).resolve() == dir_b.resolve()
        await pilot.click("#op-commit")
        await _wait_scan(app, pilot)

        assert not (dir_a / "gamma.txt").exists()
        assert (dir_b / "gamma.txt").is_file()
        assert "gamma.txt" in {f.name for f in app.pane_b_listing.files}

        # 3. Pane B -> Pane A Copy (dest_note.txt auto-targets dir_a!)
        await pilot.press("backslash")
        await pilot.pause()
        entries_b = app._pane_b_entries()
        dest_idx = next(i for i, e in enumerate(entries_b) if e.name == "dest_note.txt")
        app.pane_b_set_cursor(dest_idx)
        await pilot.pause()

        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)
        assert Path(app.screen.query_one("#op-dest").value).resolve() == dir_a.resolve()
        await pilot.click("#op-commit")
        await _wait_scan(app, pilot)

        assert (dir_a / "dest_note.txt").is_file()
        assert any(ent.name == "dest_note.txt" for ent, _, _ in app.query_one("#tree", FolioTree).rows)

        # 4. Pane B -> Pane A Zip (auto-targets dir_a!)
        await pilot.press("z")
        await pilot.pause()
        assert isinstance(app.screen, ZipCreateModal)
        assert Path(app.screen.query_one("#op-dest").value).resolve() == dir_a.resolve()
        await pilot.click("#op-commit")
        await _wait_scan(app, pilot)

        assert (dir_a / "dest_note.zip").is_file()


@pytest.mark.asyncio
async def test_dual_pane_empty_pane_b_safety_and_persistence_across_restart(tmp_path: Path):
    dir_a, _dir_b, _dir_c = _make_dual_fixture(tmp_path)
    empty_dir = tmp_path / "empty_staging"
    empty_dir.mkdir()
    bm = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    app.bookmarks.pin(str(empty_dir))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.press("backslash")
        await pilot.pause()

        assert Path(app.pane_b_dir).resolve() == empty_dir.resolve()
        assert app.selected_entry() is None
        assert "Empty folder" in app.query_one("#pane-b", SecondaryFolderPane).render().plain
        assert "PANE B DOSSIER" in str(app.query_one("#inspector-body").render())
        assert Path(app.target_directory_for_cd() or "").resolve() == empty_dir.resolve()

        # Pressing D (Trash) on an empty Pane B must NEVER delete the Pane B folder itself!
        await pilot.press("D")
        await pilot.pause()
        assert empty_dir.is_dir()

    # Restart with same bookmarks.json -> S restores saved dual_pane_b_path
    app2 = FolioApp(initial_path=dir_a, bookmarks_path=bm)
    async with app2.run_test(size=(150, 44), notifications=False) as pilot2:
        await _wait_scan(app2, pilot2)
        await pilot2.press("S")
        await pilot2.pause()
        assert Path(app2.pane_b_dir).resolve() == empty_dir.resolve()
