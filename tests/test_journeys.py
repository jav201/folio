"""End-to-end user-journey and regression tests across Explorer, Finder, Inspector, and Workbench."""
from __future__ import annotations

from pathlib import Path

import pytest

from folio.app import CommandDoneMessage, FolioApp
from folio.op_modals import NamePromptModal, OperationReviewModal, TrashConfirmModal
from folio.tools import CommandRunResult
from folio.widgets import DossierInspector, FolioTree


def _build_journey_tree(tmp_path: Path) -> tuple[Path, Path, Path]:
    proj = tmp_path / "PROJECTS"
    exp = proj / "experiments"
    nested = exp / "deep"
    empty_dir = proj / "empty_dir"
    other = tmp_path / "OTHER_ROOT"
    nested.mkdir(parents=True)
    empty_dir.mkdir(parents=True)
    other.mkdir(parents=True)
    (exp / "alpha.py").write_text("print('alpha')\n", encoding="utf-8")
    (exp / "beta.py").write_text("print('beta')\n", encoding="utf-8")
    (nested / "gamma.py").write_text("print('gamma')\n", encoding="utf-8")
    (other / "readme.md").write_text("# Other\n", encoding="utf-8")
    return proj, exp, other


@pytest.mark.asyncio
async def test_explorer_file_enter_opens_workbench_and_selects_exact_file(tmp_path: Path):
    """Regression for AttributeError: 'tuple' object has no attribute 'entry' in on_scan_message."""
    proj, exp, _ = _build_journey_tree(tmp_path)
    leaf = proj / "leaf_only"
    leaf.mkdir()
    (leaf / "first.py").write_text("x = 1\n", encoding="utf-8")
    (leaf / "second.py").write_text("x = 2\n", encoding="utf-8")
    bm = tmp_path / "bm.json"

    app = FolioApp(initial_path=proj, bookmarks_path=bm, explore=True)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        # Highlight 'leaf_only' (sorted: empty_dir, experiments, leaf_only)
        for idx, sub in enumerate(app.explorer_center_listing.folders):
            if sub.name == "leaf_only":
                app.explorer_set_center_cursor(idx)
                break
        await pilot.pause()

        # Drill right into leaf folder -> focuses Files pane; move to second.py; press Enter
        await pilot.press("right")
        await pilot.pause()
        await pilot.press("down")
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert app.view_mode == "workbench"
        assert app.root is not None
        assert Path(app.root.path) == leaf
        cur = app.selected_entry()
        assert cur is not None
        assert cur.name == "second.py"
        assert app.query_one("#tree", FolioTree).has_focus


@pytest.mark.asyncio
async def test_root_finder_file_hit_enter_opens_workbench_and_selects_exact_file(tmp_path: Path):
    """Regression: pressing Enter on a Root Finder file hit opens its parent and highlights that file."""
    proj, exp, _ = _build_journey_tree(tmp_path)
    bm = tmp_path / "bm.json"

    app = FolioApp(initial_path=proj, bookmarks_path=bm, explore=True)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("slash")
        app.query_one("#filter-input").value = "beta.py"
        await pilot.press("enter")
        await pilot.pause(0.2)
        await app.workers.wait_for_complete()
        await pilot.pause(0.15)
        assert app.explorer_finder_active is True
        assert any(h.name == "beta.py" for h in app.explorer_find_hits)

        await pilot.press("enter")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert app.view_mode == "workbench"
        assert app.root is not None
        assert Path(app.root.path) == exp
        cur = app.selected_entry()
        assert cur is not None
        assert cur.name == "beta.py"


@pytest.mark.asyncio
async def test_explorer_bigscreen_inspector_left_returns_and_enter_opens_workbench(tmp_path: Path):
    """Regression: DossierInspector in Big-Screen Explorer must honor left (return) and Enter (open)."""
    proj, exp, _ = _build_journey_tree(tmp_path)
    bm = tmp_path / "bm.json"

    app = FolioApp(initial_path=proj, bookmarks_path=bm, explore=True)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        # Highlight 'experiments' (right pane immediately previews experiments' direct files: alpha.py, beta.py)
        for idx, sub in enumerate(app.explorer_center_listing.folders):
            if sub.name == "experiments":
                app.explorer_set_center_cursor(idx)
                break
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Move to beta.py, step right into #inspector, step left back to #explorer-right
        await pilot.press("down")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.press("right")
        await pilot.pause()
        insp = app.query_one("#inspector", DossierInspector)
        assert insp.has_focus

        await pilot.press("left")
        await pilot.pause()
        assert app.query_one("#explorer-right").has_focus

        # Step back into #inspector and press Enter -> opens experiments in Workbench on beta.py!
        await pilot.press("right")
        await pilot.pause()
        assert insp.has_focus
        await pilot.press("enter")
        await pilot.pause(0.15)
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert app.view_mode == "workbench"
        cur = app.selected_entry()
        assert cur is not None
        assert cur.name == "beta.py"


@pytest.mark.asyncio
async def test_explorer_file_ops_not_blocked_by_previous_workbench_root_and_tool_rescans(tmp_path: Path):
    """Regression: old Workbench self.root must not block Explorer c/m/D/R, and tools rescan --explore."""
    proj, exp, _ = _build_journey_tree(tmp_path)
    bm = tmp_path / "bm.json"

    # 1. Start in Workbench on 'experiments', toggle to Explorer (lands on parent 'PROJECTS' selecting 'experiments')
    app = FolioApp(initial_path=exp, bookmarks_path=bm)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and Path(app.root.path) == exp

        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        cur = app.selected_entry()
        assert cur is not None and Path(cur.path) == exp

        # Copy (c), Rename (R), and Trash (D) must all open their modals on 'experiments' in Explorer
        await pilot.press("c")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("R")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("D")
        await pilot.pause()
        assert isinstance(app.screen, TrashConfirmModal)
        await pilot.press("escape")
        await pilot.pause()

    # 2. Launch directly with --explore (self.root is None): tool creating a new folder triggers Explorer rescan
    app2 = FolioApp(initial_path=proj, bookmarks_path=tmp_path / "bm2.json", explore=True)
    async with app2.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        assert app2.root is None
        created = proj / "zzz_tool_output"
        created.mkdir()
        res = CommandRunResult(
            tool_label="Gen Folder",
            argv=("pwsh", "-Command", "mkdir"),
            cwd=str(proj),
            returncode=0,
            stdout="created zzz_tool_output\n",
            stderr="",
        )
        app2.post_message(CommandDoneMessage(res))
        await pilot.pause()
        await pilot.press("escape")  # close CommandOutputModal
        await pilot.pause()
        assert any(f.name == "zzz_tool_output" for f in app2.explorer_center_listing.folders)


@pytest.mark.asyncio
async def test_empty_folder_empty_workbench_cross_mode_and_mouse_sweeps_never_crash(tmp_path: Path):
    """End-to-end resilience sweep: empty dirs, --empty Workbench, cross-mode jumps, and mouse clicks."""
    proj, _exp, other = _build_journey_tree(tmp_path)
    empty_dir = proj / "empty_dir"

    # Empty folder in Explorer
    app_e = FolioApp(initial_path=empty_dir, bookmarks_path=tmp_path / "bm_e.json", explore=True)
    async with app_e.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        for k in ("down", "up", "right", "left", "space", "o", "O", "p", "w", "w", "w", "l", "l", "r", "tab", "escape"):
            await pilot.press(k)
        await pilot.pause()

    # --empty Workbench
    app_w = FolioApp(empty=True, bookmarks_path=tmp_path / "bm_w.json")
    async with app_w.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        for k in ("down", "up", "right", "left", "enter", "space", "o", "p", "c", "m", "z", "D", "R", "N", "w", "w", "w", "l", "l", "r", "b", "t", "backspace", "X", "tab", "escape"):
            await pilot.press(k)
        await pilot.pause()

    # Cross-mode jumps (1-9 pin jump, Backspace, Ctrl+O Hub) + mouse click sweep
    app_m = FolioApp(initial_path=proj, bookmarks_path=tmp_path / "bm_m.json", explore=True)
    app_m.bookmarks.pin(str(other), group="General")
    async with app_m.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await pilot.click("#explorer-parent", offset=(4, 2))
        await pilot.click("#explorer-center", offset=(8, 0))
        await pilot.click("#explorer-right", offset=(4, 1))
        await pilot.pause()
        await pilot.press("1")
        await pilot.pause(0.15)
        await app_m.workers.wait_for_complete()
        await pilot.pause()
        assert app_m.view_mode == "workbench"
        assert app_m.root is not None and Path(app_m.root.path) == other
