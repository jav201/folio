"""Textual Pilot end-to-end tests for FolioApp (Variant B Folio Rail + Corgi palette)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from rich.text import Text
import folio.app as app_mod
from folio.actions import ActionResult
from folio.app import FolioApp, HelpModal
from folio.op_modals import KEYMAP_SECTIONS, CommandOutputModal, FuzzyWorkspaceHubModal, ToolLauncherModal
from folio.widgets import FolioTree, KeyLegendBar, QuickDock


def _build_workspace(tmp_path: Path) -> tuple[Path, Path]:
    proj_a = tmp_path / "EV_MOTOR_2026"
    cal = proj_a / "calibration"
    fw = proj_a / "firmware"
    cal.mkdir(parents=True)
    fw.mkdir(parents=True)
    (cal / "torque_map.a2l").write_text("ASAP2_VERSION 1 71\nTORQUE_LIM_MAX 240\n", encoding="utf-8")
    (cal / "baseline.csv").write_text("rpm,torque\n1500,240\n", encoding="utf-8")
    (fw / "ecu.bin").write_bytes(b"MZ\x90\x00\x00\x00TORQUE_FW_V4\x00\xff\xfe")

    proj_b = tmp_path / "ARCHIVE_2026"
    proj_b.mkdir()
    (proj_b / "release_notes.md").write_text("# Release Notes\nAll checks passed.\n", encoding="utf-8")
    return proj_a, proj_b


@pytest.mark.asyncio
async def test_folio_app_screen_economy_and_navigation_over_real_folder(tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    for size in ((120, 34), (80, 24)):
        app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            await app.workers.wait_for_complete()
            await pilot.pause()
            await pilot.pause()

            ws_h = app.query_one("#workspace").region.height
            overhead_pct = (size[1] - ws_h) / size[1] * 100
            assert overhead_pct <= 20.0, f"Overhead {overhead_pct:.1f}% exceeded 20% budget at {size}"
            assert app.root is not None
            assert app.root.files == 3
            assert app.query_one("#tree", FolioTree).has_focus


@pytest.mark.asyncio
async def test_instant_filter_pin_jump_mark_and_copy_path(tmp_path: Path, monkeypatch):
    proj_a, proj_b = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    copied: list[str] = []

    def fake_copy(text: str, **_kwargs):
        copied.append(text)
        return ActionResult(True, "Copied", backend="mock")

    monkeypatch.setattr(app_mod, "copy_text_to_clipboard", fake_copy)

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Pin active root proj_a -> slot [1]
        await pilot.press("p")
        await pilot.pause()
        assert len(app.bookmarks.pins) == 1
        assert app.bookmarks.get_pin(1).label == "EV_MOTOR_2026"

        # Instant `/` filter narrows to torque_map.a2l (auto-expanding calibration/)
        await pilot.press("slash")
        await pilot.pause()
        app.query_one("#filter-input").value = "torque"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        tree = app.query_one("#tree", FolioTree)
        names = [e.name for e, _, _ in tree.rows]
        assert "torque_map.a2l" in names
        assert "baseline.csv" not in names

        # Move to torque_map.a2l, mark it, and copy path via `y`
        for idx, (e, _, _) in enumerate(tree.rows):
            if e.name == "torque_map.a2l":
                tree.cursor = idx
                break
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1

        await pilot.press("y")
        await pilot.pause()
        assert len(copied) == 1
        assert copied[0].endswith("torque_map.a2l")

        # Switch to proj_b — cross-folder MarkedQueue preserves torque_map.a2l!
        app.load_folder(str(proj_b))
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and app.root.name == "ARCHIVE_2026"
        assert app.marked.count == 1

        # Press `1` to jump straight back to pinned slot [1] (EV_MOTOR_2026)
        await pilot.press("1")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and app.root.name == "EV_MOTOR_2026"

        # Cycle sort, bars, palette, log drawer, help modal, Ctrl+O modal
        await pilot.press("o", "b", "t", "l")
        await pilot.pause()
        assert app.sort_mode == "name_desc"
        assert app.bar_form == "braille"
        assert app.palette_name == "darkside"
        assert app.log_open is True

        await pilot.press("escape")
        await pilot.pause()
        assert app.log_open is False

        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        await pilot.press("escape")
        await pilot.pause()

        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        await pilot.press("escape")
        await pilot.pause()


@pytest.mark.asyncio
async def test_pilot_copy_move_rename_and_new_folder_real_disk(tmp_path: Path):
    proj_a, proj_b = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    # Pre-create a colliding file in proj_b to verify KEEP BOTH end-to-end
    (proj_b / "torque_map.a2l").write_text("EXISTING\n", encoding="utf-8")

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Pin proj_a [1] and proj_b [2] so Copy modal pre-fills proj_b
        app.bookmarks.pin(str(proj_a))
        app.bookmarks.pin(str(proj_b))

        # Expand calibration and select torque_map.a2l
        tree = app.query_one("#tree", FolioTree)
        cal_uid = next(e.uid for e, _, _ in tree.rows if e.name == "calibration")
        app.expanded.add(cal_uid)
        tree.rebuild(preserve=False)
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "torque_map.a2l")
        app.refresh_surfaces()

        # 1. COPY via `c` stages clipboard -> jump to proj_b [2] -> Paste `v` triggers collision OperationReviewModal -> Alt+C commits KEEP BOTH
        await pilot.press("c")
        await pilot.pause()
        assert app._file_clipboard is not None and app._file_clipboard[0] == "COPY"
        await pilot.press("2")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("v")
        await pilot.pause()
        await pilot.press("alt+c")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_b / "torque_map.a2l").read_text(encoding="utf-8") == "EXISTING\n"
        assert (proj_b / "torque_map - copy.a2l").exists()
        await pilot.press("escape")  # clear COPY clipboard
        await pilot.press("1")  # return to proj_a (calibration stays expanded!)
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        tree = app.query_one("#tree", FolioTree)

        # 2. RENAME baseline.csv -> renamed.csv via `R`
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "baseline.csv")
        app.refresh_surfaces()
        await pilot.press("R")
        await pilot.pause()
        app.screen.query_one("#name-input").value = "renamed.csv"
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_a / "calibration" / "renamed.csv").exists()
        assert not (proj_a / "calibration" / "baseline.csv").exists()

        # 3. CUT renamed.csv via `m` -> jump to proj_b [2] -> instant Paste `v` (0 collisions, 0 modals!)
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "renamed.csv")
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1
        await pilot.press("m")
        await pilot.pause()
        assert app._file_clipboard is not None and app._file_clipboard[0] == "CUT"
        await pilot.press("2")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("v")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_b / "renamed.csv").exists()
        assert not (proj_a / "calibration" / "renamed.csv").exists()
        assert app.marked.count == 0
        assert app._file_clipboard is None
        await pilot.press("1")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # 4. NEW FOLDER via `N`
        await pilot.press("N")
        await pilot.pause()
        app.screen.query_one("#name-input").value = "dyno_pack"
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_a / "calibration" / "dyno_pack").is_dir() or (proj_a / "dyno_pack").is_dir()


@pytest.mark.asyncio
async def test_pilot_ctrl_f_content_search_and_clear(tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Enter Ctrl+F content search for a literal inside both text (.a2l) and binary (.bin)
        await pilot.press("ctrl+f")
        await pilot.pause()
        assert app.search_input_mode == "content"
        app.query_one("#filter-input").value = "TORQUE"
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert app.content_search_active is True
        assert app.sort_mode == "matches_desc"
        assert len(app.content_matches) >= 2  # torque_map.a2l + ecu.bin + baseline.csv
        tree = app.query_one("#tree", FolioTree)
        assert any(e.name == "ecu.bin" and e.matches >= 1 for e, _, _ in tree.rows)

        # Esc clears content search and restores default sort
        await pilot.press("escape")
        await pilot.pause()
        assert app.content_search_active is False
        assert app.sort_mode == "name_asc"
        assert app.content_matches == {}


@pytest.mark.asyncio
async def test_pilot_option1_group_switcher_hub_and_recent_dests(tmp_path: Path):
    proj_a, proj_b = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Assign proj_a to 'Work' via Ctrl+G modal, and pin proj_b into 'Clients'
        await pilot.press("ctrl+g")
        await pilot.pause()
        app.screen.query_one("#name-input").value = "Work"
        await pilot.press("enter")
        await pilot.pause()
        assert app.active_group == "Work"

        app.bookmarks.pin(str(proj_b), group="Clients")
        app.refresh_surfaces()

        # `]` switches active group from Work -> Clients; `1` jumps to proj_b
        await pilot.press("right_square_bracket")
        await pilot.pause()
        assert app.active_group == "Clients"

        await pilot.press("1")
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and app.root.name == "ARCHIVE_2026"

        # Open Ctrl+O Fuzzy Workspace Hub, filter to #work, archive/restore via Alt+A
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        app.screen.query_one("#hub-query").value = "#work"
        await pilot.pause()
        await pilot.press("alt+a")
        await pilot.pause()
        assert "Archive" in app.bookmarks.groups()
        await pilot.press("escape")
        await pilot.pause()

        # Copy a file from proj_b to proj_a via clipboard -> records proj_a as a remembered recent destination!
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "release_notes.md")
        app.refresh_surfaces()
        await pilot.press("c")
        await pilot.pause()
        assert app._file_clipboard is not None and app._file_clipboard[0] == "COPY"
        app.load_folder(str(proj_a))
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press("v")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        rec_dests = app.bookmarks.recent_destinations(group="Clients")
        assert len(rec_dests) == 1
        assert rec_dests[0].label == "EV_MOTOR_2026"


@pytest.mark.asyncio
async def test_pilot_persists_ui_preferences_and_shell_cd_handoff(tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    cd_out = tmp_path / "folio_cd.txt"

    # Session 1: change palette (t), bar style (b), sort order (o), then press Q on a file inside calibration/
    app1 = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, cd_file=cd_out)
    async with app1.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app1.workers.wait_for_complete()
        await pilot.pause()

        await pilot.press("t")  # corgi -> darkside
        await pilot.press("b")  # block -> braille
        await pilot.press("o")  # name_asc -> name_desc
        await pilot.pause()
        assert app1.palette_name == "darkside"
        assert app1.bar_form == "braille"
        assert app1.sort_mode == "name_desc"

        # Expand calibration/ and select baseline.csv -> Q should write calibration/ (file's parent) to cd_file
        tree = app1.query_one("#tree", FolioTree)
        cal_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "calibration")
        tree.cursor = cal_idx
        await pilot.press("right")
        await pilot.pause()
        file_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "baseline.csv")
        tree.cursor = file_idx
        app1.refresh_surfaces()

        await pilot.press("Q")
        await pilot.pause()

    assert cd_out.exists()
    assert Path(cd_out.read_text(encoding="utf-8")).resolve() == (proj_a / "calibration").resolve()

    # Session 2: fresh app restores saved preferences automatically; normal `q` leaves cd_file untouched
    cd_out2 = tmp_path / "folio_cd_none.txt"
    app2 = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, cd_file=cd_out2)
    async with app2.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app2.workers.wait_for_complete()
        assert app2.palette_name == "darkside"
        assert app2.bar_form == "braille"
        assert app2.sort_mode == "name_desc"
        await pilot.press("q")
        await pilot.pause()
    assert not cd_out2.exists()

    # Explicit CLI override beats persisted preference
    app3 = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, palette_name="ledger", bar_form="line")
    assert app3.palette_name == "ledger"
    assert app3.bar_form == "line"


@pytest.mark.asyncio
async def test_pilot_zip_create_preview_extract_and_safe_trash(monkeypatch, tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    # Isolate XDG Trash so Pilot test NEVER touches the real desktop Trash
    xdg_data = tmp_path / "isolated_xdg"
    monkeypatch.setenv("XDG_DATA_HOME", str(xdg_data))
    monkeypatch.setattr("folio.fileops.shutil.which", lambda _name: None)

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        tree = app.query_one("#tree", FolioTree)
        cal_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "calibration")
        tree.cursor = cal_idx
        await pilot.press("right")
        await pilot.pause()

        # 1. Mark baseline.csv + torque_map.a2l and press `z` -> ZipCreateModal -> Alt+C creates bundle.zip
        for target_name in ("baseline.csv", "torque_map.a2l"):
            tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == target_name)
            await pilot.press("space")
            await pilot.pause()
        assert app.marked.count == 2

        await pilot.press("z")
        await pilot.pause()
        app.screen.query_one("#op-name").value = "bundle.zip"
        app.screen.query_one("#op-dest").value = str(proj_a)
        await pilot.pause()
        await pilot.press("alt+c")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_a / "bundle.zip").exists()

        # 2. Clear marks (`X`), select bundle.zip -> verify ZIP manifest preview + press `z` -> ZipExtractModal -> Alt+C
        await pilot.press("X")
        await pilot.pause()
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "bundle.zip")
        app.refresh_surfaces()
        await pilot.pause()
        pv = app._preview_for(app.selected_entry())
        assert pv is not None and pv.encoding == "ZIP"

        await pilot.press("z")
        await pilot.pause()
        await pilot.press("alt+c")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert (proj_a / "bundle" / "baseline.csv").exists()
        assert (proj_a / "bundle" / "torque_map.a2l").exists()

        # 3. Select bundle.zip and press `D` -> TrashConfirmModal -> Alt+D moves it to isolated Trash
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "bundle.zip")
        app.refresh_surfaces()
        await pilot.press("D")
        await pilot.pause()
        await pilot.press("alt+d")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert not (proj_a / "bundle.zip").exists()
        if sys.platform == "win32":
            assert any("TRASH" in msg and "1 moved" in msg for _, _, msg in app.event_log.entries)
        else:
            assert (xdg_data / "Trash" / "files" / "bundle.zip").exists()


@pytest.mark.asyncio
async def test_pilot_send_to_tool_capture_output_and_adhoc_mode(tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    tools_file = tmp_path / "tools.json"

    # Seed a deterministic capture tool that writes a sibling marker file and prints stdout
    script = (
        "import sys; from pathlib import Path; "
        "p = Path(sys.argv[1]); "
        "(p.parent / 'tool_ran.txt').write_text(p.name, encoding='utf-8'); "
        "print('PROCESSED:' + p.name)"
    )
    tools_file.write_text(
        json.dumps(
            {
                "version": 1,
                "tools": [
                    {
                        "id": "py-mark",
                        "label": "Process File Script",
                        "kind": "argv",
                        "mode": "capture",
                        "scope": "file",
                        "argv": [sys.executable, "-c", script, "{path}"],
                        "description": "Test capture script over selected file",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, tools_path=tools_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        tree = app.query_one("#tree", FolioTree)
        cal_idx = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "calibration")
        tree.cursor = cal_idx
        await pilot.press("right")
        await pilot.pause()
        tree.cursor = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "baseline.csv")
        app.refresh_surfaces()

        # Open `s` ToolLauncherModal, verify ad-hoc mode toggle (Alt+M), then filter & run our capture tool
        await pilot.press("s")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        await pilot.press("alt+m")
        await pilot.pause()
        assert app.screen.adhoc_mode == "interactive"
        await pilot.press("alt+m")
        await pilot.pause()
        assert app.screen.adhoc_mode == "capture"

        app.screen.query_one("#hub-query").value = "Process File"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert isinstance(app.screen, CommandOutputModal)
        assert "PROCESSED:baseline.csv" in app.screen.result.stdout
        assert app.screen.result.returncode == 0
        assert (proj_a / "calibration" / "tool_ran.txt").read_text(encoding="utf-8") == "baseline.csv"

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, CommandOutputModal)


@pytest.mark.asyncio
async def test_pilot_colon_adhoc_pwsh_history_and_alt_s_promote(tmp_path: Path):
    proj_a, _ = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    tools_file = tmp_path / "tools.json"

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, tools_path=tools_file)
    app.bookmarks.record_command("Get-Content {path} -Tail 20")

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Pressing `:` opens ToolLauncherModal pre-filled with `> ` and showing MRU command history
        await pilot.press("colon")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        inp = app.screen.query_one("#hub-query")
        assert inp.value == "> "
        assert any(s.command == "Get-Content {path} -Tail 20" for s in app.screen._visible_tools)

        # Type a new ad-hoc command with inline {path} and promote it to tools.json via Alt+S
        inp.value = "> my-s19-check {path}"
        await pilot.pause()
        await pilot.press("alt+s")
        await pilot.pause()
        assert tools_file.exists()
        saved_json = json.loads(tools_file.read_text(encoding="utf-8"))
        assert any(t["command"] == "my-s19-check {path}" for t in saved_json["tools"])

        # Close and re-open via `s` -> promoted command now shows up in saved tools!
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("s")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        assert any(s.command == "my-s19-check {path}" for s in app.screen._all_tools)


def test_keymap_sections_every_entry_maps_to_real_live_action():
    """Guard against phantom keymap entries: every advertised action must exist on App, Tree, or Dock."""
    owners = (FolioApp, FolioTree, QuickDock)
    seen_actions: set[str] = set()
    for section_title, _role, rows in KEYMAP_SECTIONS:
        for key_lbl, _desc, action_name in rows:
            method = f"action_{action_name}"
            assert any(hasattr(cls, method) for cls in owners), (
                f"Phantom keymap entry in '{section_title}': {key_lbl!r} -> {method} not found"
            )
            seen_actions.add(action_name)
    for required in ("compare", "rescan", "toggle_bash_drawer"):
        assert required in seen_actions, f"HelpModal KEYMAP_SECTIONS missing required v2.x action {required!r}"


@pytest.mark.asyncio
async def test_pilot_interactive_dock_parent_nav_and_context_legend(tmp_path: Path):
    proj_a, proj_b = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    app.bookmarks.pin(str(proj_a), group="General")
    app.bookmarks.pin(str(proj_a / "calibration"), group="General")
    app.bookmarks.pin(str(proj_b), group="Work")

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Default tree KeyLegendBar surfaces ? Keys, ^O Hub, [/] Grp, Bksp Up
        legend_txt = " ".join(app.query_one("#key-legend", KeyLegendBar).render().plain.split())
        assert "? Keys" in legend_txt
        assert "^O Hub" in legend_txt
        assert "[/] Grp" in legend_txt
        assert "Bksp Up" in legend_txt

        # Focus #dock -> KeyLegendBar switches contextually to Dock actions
        dock = app.query_one("#dock", QuickDock)
        dock.focus()
        await pilot.pause()
        dock_legend = app.query_one("#key-legend", KeyLegendBar).render().plain
        assert "Open/Grp" in dock_legend

        # Navigate in Dock: cursor 0 = EV_MOTOR_2026, cursor 1 = calibration, cursor 2 = OTHER GROUPS 'Work'
        await pilot.press("down")
        await pilot.press("down")
        await pilot.pause()
        assert dock.highlighted_item() == ("group", "Work")

        # Enter switches to Work group; cursor resets to [1] ARCHIVE_2026; Enter opens it & focuses #tree
        await pilot.press("enter")
        await pilot.pause()
        assert app.active_group == "Work"
        assert dock.highlighted_item() == ("pin", str(proj_b.resolve()))

        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and app.root.name == "ARCHIVE_2026"
        assert app.focused is app.query_one("#tree", FolioTree)

        # Backspace steps cleanly up to parent folder (tmp_path)
        await pilot.press("backspace")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert app.root is not None and Path(app.root.path).resolve() == tmp_path.resolve()


@pytest.mark.asyncio
async def test_pilot_help_hub_and_tools_visual_and_keyboard_integrity(tmp_path: Path):
    proj_a, proj_b = _build_workspace(tmp_path)
    bm_file = tmp_path / "bookmarks.json"
    tools_file = tmp_path / "tools.json"
    tools_file.write_text(
        json.dumps(
            {
                "version": 1,
                "tools": [
                    {
                        "id": "demo-cli",
                        "label": "Demo Script",
                        "kind": "argv",
                        "mode": "capture",
                        "scope": "any",
                        "argv": [sys.executable, "-c", "print('ok')"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    # 1. Verify HelpModal at narrow 80x24: Close button never clips off screen, styled Text has color spans
    app_narrow = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, tools_path=tools_file)
    async with app_narrow.run_test(size=(80, 24), notifications=False) as pilot:
        await pilot.pause()
        await app_narrow.workers.wait_for_complete()
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app_narrow.screen, HelpModal)
        close_btn = app_narrow.screen.query_one("#close-btn")
        assert close_btn.region.bottom <= 24
        assert close_btn.region.right <= 80
        body_render = app_narrow.screen.query_one("#help-body").render()
        assert len(body_render.spans) >= 20
        assert "Compare folders / files" in body_render.plain
        assert "Refresh folder" in body_render.plain
        assert "Bash terminal drawer" in body_render.plain

    # 2. Verify Hub & Tool modals at 120x34: esc Close fits inside width, ↑↓ moves list while typing, badges unstripped
    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file, tools_path=tools_file)
    app.bookmarks.pin(str(proj_a), group="General")
    app.bookmarks.pin(str(proj_b), group="Work")
    app.bookmarks.record_command("my-s19-tool")

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # Ctrl+O Hub: esc Close button fits inside viewport, ↓ moves highlight while #hub-query stays focused
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        assert app.screen.query_one("#close-btn").region.right <= 120
        ol = app.screen.query_one("#hub-list")
        assert ol.highlighted == 0
        await pilot.press("down")
        await pilot.pause()
        assert ol.highlighted == 1
        assert app.screen.focused is app.screen.query_one("#hub-query")
        await pilot.press("escape")
        await pilot.pause()

        # `s` ToolLauncherModal: Option prompts are Rich Text objects preserving literal [CLI CAPT] tags
        await pilot.press("s")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        ol_tools = app.screen.query_one("#hub-list")
        first_prompt = ol_tools.get_option_at_index(0).prompt
        assert isinstance(first_prompt, Text)
        assert "[CLI CAPT]" in first_prompt.plain
        await pilot.press("escape")
        await pilot.pause()

        # `:` Ad-hoc PowerShell history preserves literal [HIST CAPT] tag in Rich Text
        await pilot.press("colon")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        ol_hist = app.screen.query_one("#hub-list")
        hist_prompt = ol_hist.get_option_at_index(0).prompt
        assert isinstance(hist_prompt, Text)
        assert "[HIST CAPT]" in hist_prompt.plain


@pytest.mark.asyncio
async def test_pilot_hub_relink_offline_and_group_rename_delete(tmp_path: Path):
    proj_a, proj_b = _build_workspace(tmp_path)
    relocated = tmp_path / "MOVED_PROJECT"
    relocated.mkdir()
    (relocated / "spec.txt").write_text("relocated ok\n", encoding="utf-8")
    offline_old = tmp_path / "GONE_DRIVE_D"
    bm_file = tmp_path / "bookmarks.json"

    app = FolioApp(initial_path=proj_a, bookmarks_path=bm_file)
    app.bookmarks.pin(str(offline_old), group="Field")
    app.bookmarks.pin(str(proj_b), group="Field")

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        # 1. Open Ctrl+O Hub, filter to offline root, press Alt+L -> relink to `relocated`
        await pilot.press("ctrl+o")
        await pilot.pause()
        assert isinstance(app.screen, FuzzyWorkspaceHubModal)
        assert app.screen.query_one("#close-btn").region.right <= 120
        app.screen.query_one("#hub-query").value = "offline"
        await pilot.pause()
        await pilot.press("alt+l")
        await pilot.pause()
        app.screen.query_one("#folder-path").value = str(relocated)
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()

        assert app.root is not None and app.root.name == "MOVED_PROJECT"
        assert all(not r.offline for r in app.bookmarks.all_roots_by_frecency())

        # 2. Rename group 'Field' -> 'Lab' via action_rename_group modal, then delete 'Lab' -> migrates to General
        app.action_rename_group("Field")
        await pilot.pause()
        app.screen.query_one("#name-input").value = "Lab"
        await pilot.press("enter")
        await pilot.pause()
        assert "Lab" in app.bookmarks.groups()
        assert "Field" not in app.bookmarks.groups()

        app.action_delete_group("Lab")
        await pilot.pause()
        assert "Lab" not in app.bookmarks.groups()
        assert len(app.bookmarks.pins_in_group("General")) == 2



