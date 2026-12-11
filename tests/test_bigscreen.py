"""Pilot & unit tests for Big-Screen (1440p) Option C Cockpit Mode (v1.2)."""
from __future__ import annotations

from pathlib import Path

import pytest

from folio.app import CommandDoneMessage, FolioApp
from folio.explorer import DirListing, FileItem, FolderItem
from folio.tools import CommandRunResult
from folio.widgets import CockpitConsole, DossierInspector, FolioTree, KeyLegendBar, QuickDock


def _build_bigscreen_fixture(tmp_path: Path) -> Path:
    root = tmp_path / "WORKSPACE_1440P"
    src = root / "calibration"
    src.mkdir(parents=True)
    (src / "long_map.a2l").write_text(
        "".join(f"PARAM_{i:03d} = {i * 1.5:.1f}\n" for i in range(60)),
        encoding="utf-8",
    )
    (src / "firmware.bin").write_bytes(
        (b"\x7fELF\x02\x01\x01\x00\x00\xff\xfe\x80\x01\x02\x03\x04" * 16)
        + b"\x00CALIBRATION_V12\x00BOOT_READY\x00"
    )
    (root / "notes.txt").write_text("".join(f"Note line {i:02d}\n" for i in range(45)), encoding="utf-8")
    return root


@pytest.mark.asyncio
async def test_bigscreen_auto_activates_at_1440p_and_keeps_standard_unchanged(tmp_path: Path):
    root = _build_bigscreen_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"

    # Standard sizes stay non-bigscreen with CockpitConsole hidden
    for size in ((80, 24), (120, 34)):
        app = FolioApp(initial_path=root, bookmarks_path=bm)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            assert app.is_big_screen is False
            assert app.is_cockpit_open is False
            assert app.query_one("#cockpit-console", CockpitConsole).has_class("hidden")
            assert not app.event_log.has_class("hidden")
            if size[0] >= 106:
                assert app.query_one("#dock", QuickDock).outer_size.width == 25

    # Half-1440p (150x44) and Full-1440p (200x52) auto-activate Cockpit Mode
    for size in ((150, 44), (200, 52)):
        app = FolioApp(initial_path=root, bookmarks_path=bm)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            await pilot.pause()
            assert app.is_big_screen is True
            assert app.is_cockpit_open is True
            assert not app.query_one("#cockpit-console", CockpitConsole).has_class("hidden")
            assert app.event_log.has_class("hidden")
            assert app.query_one("#dock", QuickDock).outer_size.width == 28
            top_txt = str(app.query_one("#top-bar").render())
            assert "COCKPIT" in top_txt
            legend_txt = str(app.query_one("#key-legend", KeyLegendBar).render())
            assert "Mode" in legend_txt
            assert "Console" in legend_txt


@pytest.mark.asyncio
async def test_layout_mode_w_cycles_persists_and_guards_narrow_terminal(tmp_path: Path):
    root = _build_bigscreen_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=root, bookmarks_path=bm)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.layout_mode == "auto"
        assert app.is_big_screen is True

        await pilot.press("w")  # auto -> big
        await pilot.pause()
        assert app.layout_mode == "big"
        assert app.is_big_screen is True

        await pilot.press("w")  # big -> compact
        await pilot.pause()
        assert app.layout_mode == "compact"
        assert app.is_big_screen is False
        assert app.is_cockpit_open is False
        assert app.query_one("#cockpit-console", CockpitConsole).has_class("hidden")
        assert "COMPACT" in str(app.query_one("#top-bar").render())

    # Reload persists "compact"
    app2 = FolioApp(initial_path=root, bookmarks_path=bm)
    async with app2.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await app2.workers.wait_for_complete()
        await pilot.pause()
        assert app2.layout_mode == "compact"
        assert app2.is_big_screen is False

    # Forcing BIG on an 80x24 terminal safely keeps is_big_screen False
    app3 = FolioApp(initial_path=root, bookmarks_path=bm, layout_mode="big")
    async with app3.run_test(size=(80, 24), notifications=False) as pilot:
        await pilot.pause()
        await app3.workers.wait_for_complete()
        await pilot.pause()
        assert app3.layout_mode == "big"
        assert app3.is_big_screen is False
        assert app3.query_one("#cockpit-console", CockpitConsole).has_class("hidden")


@pytest.mark.asyncio
async def test_cockpit_console_l_toggle_queue_staging_and_tool_snippet(tmp_path: Path):
    root = _build_bigscreen_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=root, bookmarks_path=bm)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        cockpit = app.query_one("#cockpit-console", CockpitConsole)
        assert not cockpit.has_class("hidden")
        assert "Queue empty" in str(cockpit.queue_pane.render())

        # Move to child row and mark with Space -> appears live in Marked Queue Staging
        await pilot.press("down")
        await pilot.press("space")
        await pilot.pause()
        q_txt = str(cockpit.queue_pane.render())
        assert "MARKED QUEUE (1" in q_txt
        assert "Queue empty" not in q_txt

        # Simulate PowerShell / tool completion -> appears live in Activity & Last Tool
        res = CommandRunResult(
            tool_label="SHA-256 Hash",
            argv=("pwsh", "-Command", "Get-FileHash"),
            cwd=str(root),
            returncode=0,
            stdout="A94A8FE5CCB19BA61C4C0873D391E987982FBBD3  notes.txt\n",
            stderr="",
        )
        app.post_message(CommandDoneMessage(res))
        await pilot.pause()
        await pilot.press("escape")  # close CommandOutputModal
        await pilot.pause()
        a_txt = str(cockpit.activity_pane.render())
        assert "OK" in a_txt
        assert "SHA-256 Hash" in a_txt
        assert "A94A8FE5" in a_txt

        # Clear marks with X -> queue returns to empty state
        await pilot.press("X")
        await pilot.pause()
        assert "MARKED QUEUE (0" in str(cockpit.queue_pane.render())

        # Press l -> collapses Cockpit Console cleanly to 1-line event strip (Option B height)
        await pilot.press("l")
        await pilot.pause()
        assert app.cockpit_console_open is False
        assert cockpit.has_class("hidden")
        assert not app.event_log.has_class("hidden")
        assert "BIG" in str(app.query_one("#top-bar").render())

        # Press l again -> restores Cockpit Console
        await pilot.press("l")
        await pilot.pause()
        assert app.cockpit_console_open is True
        assert not cockpit.has_class("hidden")


@pytest.mark.asyncio
async def test_workbench_ultra_columns_and_tall_wide_hex_dossier(tmp_path: Path):
    root = _build_bigscreen_fixture(tmp_path)
    bm = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=root, bookmarks_path=bm)
    async with app.run_test(size=(200, 52), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        tree = app.query_one("#tree", FolioTree)
        tree_txt = str(tree.render())
        assert "FILES" in tree_txt
        assert "MODIFIED" in tree_txt

        # Select notes.txt (45 lines) -> tall preview renders > 20 head lines
        for idx, (entry, _depth, _sib) in enumerate(tree.rows):
            if entry.name == "notes.txt":
                tree.cursor = idx
                app.refresh_surfaces()
                break
        await pilot.pause()
        insp_body = str(app.query_one("#inspector-body").render())
        assert "Note line 00" in insp_body
        assert "Note line 25" in insp_body

        # Expand calibration and select firmware.bin -> 16-byte wide hex dump at 200x52
        for idx, (entry, _depth, _sib) in enumerate(tree.rows):
            if entry.name == "calibration":
                app.expanded.add(entry.uid)
                tree.rebuild(preserve=False)
                break
        for idx, (entry, _depth, _sib) in enumerate(tree.rows):
            if entry.name == "firmware.bin":
                tree.cursor = idx
                app.refresh_surfaces()
                break
        await pilot.pause()
        hex_body = str(app.query_one("#inspector-body").render())
        assert "000010  " in hex_body
        assert "CALIBRATION_V12" in hex_body

        # Verify DossierInspector.update_explorer_view shallow folder dossier renders cleanly
        insp = app.query_one("#inspector", DossierInspector)
        sample_listing = DirListing(
            path=str(root / "calibration"),
            folders=(FolderItem(name="sub", path=str(root / "calibration" / "sub")),),
            files=(FileItem(name="long_map.a2l", path=str(root / "calibration" / "long_map.a2l"), size=1200, modified=None, ext="A2L"),),
        )
        insp.update_explorer_view(
            name="calibration",
            path=str(root / "calibration"),
            is_dir=True,
            size=None,
            modified=None,
            filetype="Folder",
            pinned_group="Work",
            listing=sample_listing,
            preview=None,
        )
        await pilot.pause()
        exp_body = str(app.query_one("#inspector-body").render())
        assert "SHALLOW FOLDER SUMMARY" in exp_body
        assert "Work" in exp_body
        assert "long_map.a2l" in exp_body
