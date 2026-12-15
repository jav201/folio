"""Independent Textual Pilot UI and cross-group acceptance tests for folio v2.1 increment 1.

Covers R-DIR-001..R-DIR-005 (Explorer, Workbench, and Dual Split Pane B folder creation,
force-create bypass during content search, and safe error handling) and
R-REF-001..R-REF-006 (keyboard refresh bindings & active-scan restart, clickable TopBar chips
with narrow collapse, KeyLegendBar & empty-Explorer discoverability cues, non-blocking local
FS auto-detection & AppFocus sync, Bash Drawer same-cwd sync, and unmount cleanup) against
the frozen contracts in .dev-flow-v2.1/inc-1/.
"""
from __future__ import annotations

import asyncio
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual import events
from textual.screen import ModalScreen
from textual.widgets import Input, Static

import folio.app as app_mod
import folio.widgets as widgets_mod
from folio.actions import ActionResult
from folio.app import FolioApp, FolioCommands
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane
from folio.models import norm_key
from folio.op_modals import HelpModal, NamePromptModal
from folio.widgets import FolioTree, KeyLegendBar, SecondaryFolderPane


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate every test from the operator's real clipboard, home folder, and config."""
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

    copied: list[str] = []

    def _safe_copy(text: str, **_kwargs: Any) -> ActionResult:
        copied.append(text)
        return ActionResult(True, "Copied (isolated)", backend="mock")

    monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _safe_copy)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


def _make_app(
    tmp_path: Path,
    initial_path: str | Path | None = None,
    *,
    explore: bool = False,
    layout_mode: str = "compact",
    bookmarks_path: Path | None = None,
    tools_path: Path | None = None,
    extra_kwargs: dict[str, Any] | None = None,
) -> FolioApp:
    folio_home = tmp_path / "_isolated_folio_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    bm = bookmarks_path or (folio_home / "bookmarks.json")
    tools = tools_path or (folio_home / "tools.json")
    kwargs: dict[str, Any] = {
        "initial_path": initial_path,
        "bookmarks_path": bm,
        "tools_path": tools,
        "explore": explore,
        "layout_mode": layout_mode,
    }
    if extra_kwargs:
        kwargs.update(extra_kwargs)
    return FolioApp(**kwargs)


def _static_plain(widget: Static) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def _slice_cells(text: str, x0: int, x1: int) -> str:
    """Return characters from text whose display cell offsets intersect [x0, x1)."""
    out: list[str] = []
    col = 0
    for ch in text:
        w = cell_len(ch)
        end = col + w
        if end > x0 and col < x1:
            out.append(ch)
        col = end
    return "".join(out)


def _chip_click_offset(top_bar: Static, token: str) -> tuple[int, int]:
    """Compute widget-relative click offset targeting the center of `token` in #top-bar."""
    plain = _static_plain(top_bar)
    assert token in plain, f"Expected chip token {token!r} in top bar text {plain!r}"
    idx = plain.index(token)
    cell_x = cell_len(plain[:idx]) + max(1, cell_len(token) // 2)
    pad_left = top_bar.content_region.x - top_bar.region.x
    pad_top = top_bar.content_region.y - top_bar.region.y
    return (pad_left + cell_x, pad_top)


async def _wait_for_scan(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not app.scan_running:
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


async def _wait_for_bash(app: FolioApp, pilot: Any, timeout: float = 5.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not getattr(app, "bash_running", False):
            await pilot.pause()
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_watch(app: FolioApp, pilot: Any, timeout: float = 3.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not getattr(app, "_fs_watch_in_flight", False):
            await pilot.pause()
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_until(
    predicate: Callable[[], bool],
    pilot: Any,
    timeout: float = 3.0,
) -> bool:
    for _ in range(int(timeout * 40)):
        if predicate():
            await pilot.pause()
            return True
        await asyncio.sleep(0.025)
        await pilot.pause()
    return predicate()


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
    app.refresh_surfaces()
    await pilot.pause()


async def _submit_name_prompt(app: FolioApp, pilot: Any, value: str) -> None:
    assert isinstance(app.screen, NamePromptModal), (
        f"Expected NamePromptModal, got {type(app.screen).__name__}"
    )
    inp = app.screen.query_one("#name-input", Input)
    inp.value = value
    await pilot.press("enter")
    await pilot.pause()


def _build_multiline_match_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "match_ws"
    (ws / "sub").mkdir(parents=True)
    lines = [f"filler line {i:03d}" for i in range(1, 60)]
    lines[4] = "first TARGET_TOKEN hit on line 5"
    lines[24] = "second TARGET_TOKEN hit on line 25"
    lines[44] = "third TARGET_TOKEN hit on line 45"
    (ws / "multi_hit.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ws / "sub" / "other.txt").write_text("no match here\n", encoding="utf-8")
    return ws


class _FakeActiveScanner:
    """Minimal stand-in scanner for active-scan cancellation tests."""

    def __init__(self) -> None:
        self.cancelled = False
        self.prioritized: list[str] = []

    def cancel(self) -> None:
        self.cancelled = True

    def prioritize(self, target: str) -> None:
        self.prioritized.append(target)


# ===========================================================================
# R-DIR-001 — Explorer center and right-pane create-folder immediate visibility
# ===========================================================================


@pytest.mark.asyncio
async def test_r_dir_001_explorer_center_create_folder_and_pane_b_sync(tmp_path: Path) -> None:
    ws = tmp_path / "exp_center_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "beta").mkdir(parents=True)
    (ws / "alpha" / "a.txt").write_text("a\n", encoding="utf-8")
    (ws / "beta" / "b.txt").write_text("b\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await pilot.pause()
        # Open Dual Split and point Pane B to the exact same folder to verify F-4 sync
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(ws))
        await pilot.pause()
        assert app.dual_open is True
        assert norm_key(app.pane_b_dir) == norm_key(str(ws))

        center = app.query_one("#explorer-center", MillerCurrentPane)
        center.focus()
        await pilot.pause()
        assert app.focused is center

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "new_center_dir")

        assert (ws / "new_center_dir").is_dir()
        center_names = [f.name for f in app.explorer_center_listing.folders]
        assert "new_center_dir" in center_names
        highlighted = app._explorer_highlighted_folder()
        assert highlighted is not None and highlighted.name == "new_center_dir"
        assert app.focused is center
        # F-4: Dual Split Pane B viewing the same folder must also show the newly created folder
        pane_b_names = [f.name for f in app.pane_b_listing.folders]
        assert "new_center_dir" in pane_b_names, (
            f"Expected Dual Split Pane B to sync newly created folder; got {pane_b_names}"
        )


@pytest.mark.asyncio
async def test_r_dir_001_explorer_right_pane_create_folder_drills_into_sub(tmp_path: Path) -> None:
    ws = tmp_path / "exp_right_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "alpha" / "a.txt").write_text("a\n", encoding="utf-8")
    (ws / "sub").mkdir(parents=True)
    (ws / "sub" / "note.txt").write_text("note\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await pilot.pause()
        center = app.query_one("#explorer-center", MillerCurrentPane)
        right = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        assert app.focused is center

        # Highlight leaf folder `sub` and glide right into #explorer-right
        while (app._explorer_highlighted_folder() is not None) and (
            app._explorer_highlighted_folder().name != "sub"
        ):
            await pilot.press("down")
            await pilot.pause()
        assert app._explorer_highlighted_folder() is not None
        assert app._explorer_highlighted_folder().name == "sub"

        await pilot.press("right")
        await pilot.pause()
        assert app.focused is right
        assert norm_key(app.explorer_dir) == norm_key(str(ws))
        assert norm_key(app.explorer_right_listing.path) == norm_key(str(ws / "sub"))

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "nested_dir")

        assert (ws / "sub" / "nested_dir").is_dir()
        # Must drill into `sub` rather than reloading parent root `ws`
        assert norm_key(app.explorer_dir) == norm_key(str(ws / "sub")), (
            f"Expected Explorer to navigate into created folder's parent {ws / 'sub'}, "
            f"still at {app.explorer_dir}"
        )
        assert "nested_dir" in [f.name for f in app.explorer_center_listing.folders]
        highlighted = app._explorer_highlighted_folder()
        assert highlighted is not None and highlighted.name == "nested_dir"
        assert app.focused is center
        assert "nested_dir" in _static_plain(center)


@pytest.mark.asyncio
async def test_r_dir_001_explorer_empty_dir_create_folder(tmp_path: Path) -> None:
    empty_ws = tmp_path / "exp_empty_ws"
    empty_ws.mkdir(parents=True)

    app = _make_app(tmp_path, empty_ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        center = app.query_one("#explorer-center", MillerCurrentPane)
        assert len(app.explorer_center_listing.folders) == 0

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "first_dir")

        assert (empty_ws / "first_dir").is_dir()
        assert [f.name for f in app.explorer_center_listing.folders] == ["first_dir"]
        highlighted = app._explorer_highlighted_folder()
        assert highlighted is not None and highlighted.name == "first_dir"
        assert app.focused is center


# ===========================================================================
# R-DIR-002 — Workbench immediate folder insertion and active-scan safety
# ===========================================================================


@pytest.mark.asyncio
async def test_r_dir_002_workbench_idle_create_folder_immediate_insert(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "wb_idle_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "alpha" / "a.txt").write_text("a\n", encoding="utf-8")
    (ws / "readme.txt").write_text("readme\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = 0
        await pilot.pause()

        # Spy on action_rescan to capture tree state strictly BEFORE any background rescan runs
        snapshots_before_rescan: list[dict[str, Any]] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(*args: Any, **kwargs: Any) -> Any:
            sel = app.selected_entry()
            snapshots_before_rescan.append(
                {
                    "args": args,
                    "kwargs": dict(kwargs),
                    "tree_names": [e.name for e, _, _ in tree.rows],
                    "selected": sel.name if sel is not None else None,
                    "expanded": set(app.expanded),
                }
            )
            return orig_rescan(*args, **kwargs)

        monkeypatch.setattr(app, "action_rescan", _spy_rescan)

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "wb_fresh")

        assert (ws / "wb_fresh").is_dir()
        assert len(snapshots_before_rescan) >= 1, "Expected action_rescan to be triggered"
        snap = snapshots_before_rescan[0]
        assert "wb_fresh" in snap["tree_names"], (
            f"Expected wb_fresh inserted into #tree.rows before rescan; got {snap['tree_names']}"
        )
        assert snap["selected"] == "wb_fresh", (
            f"Expected wb_fresh selected before rescan; got {snap['selected']!r}"
        )
        assert norm_key(str(ws)) in snap["expanded"]
        assert snap["kwargs"].get("force") is True or (len(snap["args"]) >= 1 and snap["args"][0] is True)

        await _wait_for_scan(app, pilot)
        assert "wb_fresh" in [e.name for e, _, _ in tree.rows]
        assert app.selected_entry() is not None and app.selected_entry().name == "wb_fresh"


@pytest.mark.asyncio
async def test_r_dir_002_workbench_active_scan_create_folder(tmp_path: Path) -> None:
    ws = tmp_path / "wb_active_scan_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "alpha" / "a.txt").write_text("a\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = 0
        await pilot.pause()

        fake_scanner = _FakeActiveScanner()
        gen_before = app.scan_generation
        app.active_scanner = fake_scanner
        app.scan_running = True

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "during_scan_dir")

        assert (ws / "during_scan_dir").is_dir()
        assert fake_scanner.cancelled is True, (
            "Expected active Workbench scanner to be cancelled rather than returning early"
        )
        assert app.scan_generation > gen_before, (
            f"Expected scan_generation to increment above {gen_before}, got {app.scan_generation}"
        )
        assert "during_scan_dir" in [e.name for e, _, _ in tree.rows]
        assert app.selected_entry() is not None and app.selected_entry().name == "during_scan_dir"

        await _wait_for_scan(app, pilot)
        assert "during_scan_dir" in [e.name for e, _, _ in tree.rows]
        assert app.selected_entry() is not None and app.selected_entry().name == "during_scan_dir"


@pytest.mark.asyncio
async def test_r_dir_002_workbench_file_selected_create_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "wb_file_sel_ws"
    (ws / "sub").mkdir(parents=True)
    (ws / "sub" / "item.txt").write_text("item\n", encoding="utf-8")
    (ws / "root_file.txt").write_text("root\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)

        # Expand `sub` and select `item.txt`
        await _select_tree_entry(app, pilot, "sub")
        await pilot.press("right")
        await pilot.pause()
        await _select_tree_entry(app, pilot, "item.txt")
        assert app.selected_entry() is not None and app.selected_entry().name == "item.txt"

        snapshots_before_rescan: list[dict[str, Any]] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(*args: Any, **kwargs: Any) -> Any:
            sel = app.selected_entry()
            snapshots_before_rescan.append(
                {
                    "tree_names": [e.name for e, _, _ in tree.rows],
                    "selected": sel.name if sel is not None else None,
                    "expanded": set(app.expanded),
                }
            )
            return orig_rescan(*args, **kwargs)

        monkeypatch.setattr(app, "action_rescan", _spy_rescan)

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "sibling_dir")

        created = ws / "sub" / "sibling_dir"
        assert created.is_dir()
        assert len(snapshots_before_rescan) >= 1
        snap = snapshots_before_rescan[0]
        assert "sibling_dir" in snap["tree_names"], (
            f"Expected sibling_dir inserted under sub before rescan; got {snap['tree_names']}"
        )
        assert snap["selected"] == "sibling_dir", (
            f"Expected sibling_dir selected before rescan; got {snap['selected']!r}"
        )
        assert norm_key(str(ws / "sub")) in snap["expanded"]
        assert "sibling_dir" in [e.name for e, _, _ in tree.rows]
        assert app.selected_entry() is not None and app.selected_entry().name == "sibling_dir"
        assert norm_key(app.selected_entry().path) == norm_key(str(created))

        await _wait_for_scan(app, pilot)
        assert "sibling_dir" in [e.name for e, _, _ in tree.rows]
        assert app.selected_entry() is not None and app.selected_entry().name == "sibling_dir"


@pytest.mark.asyncio
async def test_r_dir_002_workbench_filtered_create_folder_logs_hidden_notice(tmp_path: Path) -> None:
    ws = tmp_path / "wb_filter_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "target_only.txt").write_text("target\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)

        # Activate a name filter that hides the folder we are about to create
        await pilot.press("slash")
        await pilot.pause()
        finp = app.query_one("#filter-input", Input)
        finp.value = "target_only"
        await pilot.press("enter")
        await pilot.pause()
        tree.focus()
        await pilot.pause()
        assert app.filter_query == "target_only"

        ev_before = len(app.event_log.entries)
        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "filtered_out_dir")

        created = ws / "filtered_out_dir"
        assert created.is_dir()
        assert norm_key(str(created)) in app.nodes_by_key
        new_msgs = [msg for _, _, msg in app.event_log.entries[ev_before:]]
        assert any(
            "filtered_out_dir" in m and "hidden by active filter/search" in m
            for m in new_msgs
        ), f"Expected F-9 hidden-by-filter notice in event log; got {new_msgs!r}"
        await _wait_for_scan(app, pilot)


# ===========================================================================
# R-DIR-003 — Dual Pane B create-folder immediate visibility and Pane A sync
# ===========================================================================


@pytest.mark.asyncio
async def test_r_dir_003_pane_b_create_folder_refreshes_and_selects(tmp_path: Path) -> None:
    dir_a = tmp_path / "pane_a_sep"
    dir_b = tmp_path / "pane_b_sep"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "a.txt").write_text("a\n", encoding="utf-8")
    (dir_b / "b.txt").write_text("b\n", encoding="utf-8")

    app = _make_app(tmp_path, dir_a, explore=False)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(dir_b))
        await pilot.pause()
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        pane_b.focus()
        await pilot.pause()
        assert app._is_pane_b_active() is True

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "pane_b_new")

        assert (dir_b / "pane_b_new").is_dir()
        assert "pane_b_new" in [f.name for f in app.pane_b_listing.folders]
        sel = app.selected_entry()
        assert sel is not None and sel.name == "pane_b_new"
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_a))


@pytest.mark.asyncio
async def test_r_dir_003_pane_b_overlapping_explorer_sync_and_prefix_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_dir = tmp_path / "app"
    app2_dir = tmp_path / "app2"
    (app_dir / "sub").mkdir(parents=True)
    (app_dir / "sub" / "s.txt").write_text("s\n", encoding="utf-8")
    (app_dir / "a.txt").write_text("a\n", encoding="utf-8")
    app2_dir.mkdir(parents=True)
    (app2_dir / "other.txt").write_text("other\n", encoding="utf-8")

    # Verify F-4 path-boundary overlap helper rejects prefix collisions like app vs app2
    assert hasattr(app_mod, "_paths_overlap"), "Expected boundary-safe _paths_overlap helper in folio.app"
    assert app_mod._paths_overlap(str(app_dir), str(app2_dir)) is False
    assert app_mod._paths_overlap(str(app_dir), str(app_dir)) is True
    assert app_mod._paths_overlap(str(app_dir), str(app_dir / "sub")) is True

    app = _make_app(tmp_path, app_dir, explore=True)
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("S")
        await pilot.pause()
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)

        # 1. Non-overlapping sibling prefix `app2` must NOT falsely reload Explorer Pane A (`app`)
        app.pane_b_load_dir(str(app2_dir))
        await pilot.pause()
        pane_b.focus()
        await pilot.pause()

        explorer_reloads: list[str] = []
        quiet_syncs: list[tuple[str, ...]] = []
        orig_load = app._explorer_load_dir
        orig_quiet = app._apply_quiet_fs_changes

        def _spy_load(path: str, *args: Any, **kwargs: Any) -> Any:
            explorer_reloads.append(path)
            return orig_load(path, *args, **kwargs)

        def _spy_quiet(changed_dirs: Any, *args: Any, **kwargs: Any) -> Any:
            quiet_syncs.append(tuple(changed_dirs))
            return orig_quiet(changed_dirs, *args, **kwargs)

        monkeypatch.setattr(app, "_explorer_load_dir", _spy_load)
        monkeypatch.setattr(app, "_apply_quiet_fs_changes", _spy_quiet)

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "sibling_only")

        assert (app2_dir / "sibling_only").is_dir()
        assert "sibling_only" in [f.name for f in app.pane_b_listing.folders]
        assert explorer_reloads == [], (
            f"Pane B create in sibling app2 must not trigger Pane A reload for app; got {explorer_reloads}"
        )
        assert quiet_syncs == [], (
            f"Pane B create in sibling app2 must not trigger Pane A quiet sync for app; got {quiet_syncs}"
        )

        # 2. Overlapping Explorer center dir `app` -> Pane B create MUST refresh both Pane B and Pane A
        app.pane_b_load_dir(str(app_dir))
        await pilot.pause()
        pane_b.focus()
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "shared_exp_dir")

        assert (app_dir / "shared_exp_dir").is_dir()
        assert "shared_exp_dir" in [f.name for f in app.pane_b_listing.folders]
        assert app.selected_entry() is not None and app.selected_entry().name == "shared_exp_dir"
        assert "shared_exp_dir" in [f.name for f in app.explorer_center_listing.folders], (
            "Expected overlapping Explorer Pane A center listing to show shared_exp_dir"
        )

        # 3. Overlapping Explorer right-pane target `app/sub` -> Pane B create syncs Pane A right listing
        center = app.query_one("#explorer-center", MillerCurrentPane)
        center.focus()
        await pilot.pause()
        while (app._explorer_highlighted_folder() is not None) and (
            app._explorer_highlighted_folder().name != "sub"
        ):
            await pilot.press("down")
            await pilot.pause()
        await pilot.pause()
        assert norm_key(app.explorer_right_listing.path) == norm_key(str(app_dir / "sub"))

        app.pane_b_load_dir(str(app_dir / "sub"))
        await pilot.pause()
        pane_b.focus()
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "right_synced_dir")

        assert (app_dir / "sub" / "right_synced_dir").is_dir()
        assert "right_synced_dir" in [f.name for f in app.pane_b_listing.folders]
        synced = await _wait_until(
            lambda: "right_synced_dir" in [f.name for f in app.explorer_right_listing.folders],
            pilot,
            timeout=2.0,
        )
        assert synced, (
            f"Expected overlapping Explorer right pane listing to sync right_synced_dir; "
            f"got {[f.name for f in app.explorer_right_listing.folders]}"
        )


@pytest.mark.asyncio
async def test_r_dir_003_pane_b_overlapping_workbench_sync(tmp_path: Path) -> None:
    ws = tmp_path / "dual_wb_overlap"
    (ws / "sub").mkdir(parents=True)
    (ws / "a.txt").write_text("a\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(ws))
        await pilot.pause()
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        pane_b.focus()
        await pilot.pause()

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "wb_shared_new")
        await _wait_for_scan(app, pilot)

        assert (ws / "wb_shared_new").is_dir()
        assert "wb_shared_new" in [f.name for f in app.pane_b_listing.folders]
        assert app.selected_entry() is not None and app.selected_entry().name == "wb_shared_new"
        tree = app.query_one("#tree", FolioTree)
        assert "wb_shared_new" in [e.name for e, _, _ in tree.rows], (
            f"Expected overlapping Workbench Pane A tree to include wb_shared_new; "
            f"got {[e.name for e, _, _ in tree.rows]}"
        )


# ===========================================================================
# R-DIR-004 — Force-create bypass for explicit New Folder during content search
# ===========================================================================


@pytest.mark.asyncio
async def test_r_dir_004_keyboard_shift_n_steps_prev_content_match(tmp_path: Path) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(140, 38), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        # 1. Workbench: keyboard `N` steps content match backward without opening NamePromptModal
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await _select_tree_entry(app, pilot, "multi_hit.txt")
        assert app.content_match_cursor == 0

        await pilot.press("n")
        await pilot.pause()
        assert app.content_match_cursor == 1

        await pilot.press("N")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 0

        # 2. Explorer: keyboard `N` also steps content match backward
        await pilot.press("f")
        await pilot.pause()
        app._explorer_load_dir(str(ws))
        await pilot.pause()

        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)

        multi_idx = next(i for i, h in enumerate(app.explorer_content_hits) if h.name == "multi_hit.txt")
        app.explorer_set_right_cursor(multi_idx)
        await pilot.pause()
        assert app.content_match_cursor == 0

        await pilot.press("n")
        await pilot.pause()
        assert app.content_match_cursor == 1

        await pilot.press("N")
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 0


@pytest.mark.asyncio
async def test_r_dir_004_forced_create_topbar_and_palette_bypass_content_match(
    tmp_path: Path,
) -> None:
    ws = _build_multiline_match_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(140, 38), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert hasattr(widgets_mod, "TopBar"), "Expected TopBar widget in folio.widgets"

        # Activate Workbench content search and advance match cursor to 1
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_wb_search(app, pilot)
        await _select_tree_entry(app, pilot, "multi_hit.txt")
        await pilot.press("n")
        await pilot.pause()
        assert app.content_match_cursor == 1

        # 1. Command Palette "New folder" callback must open NamePromptModal instead of stepping match
        provider = FolioCommands(app.screen)
        new_folder_cbs = [
            cb
            for label, desc, cb in provider._items()
            if "new folder" in f"{label} {desc}".lower()
        ]
        assert len(new_folder_cbs) >= 1, "Missing New folder command in FolioCommands._items()"
        new_folder_cbs[0]()
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal), (
            "Command Palette New folder callback must bypass content-match stepping and open NamePromptModal"
        )
        assert app.content_match_cursor == 1
        await pilot.press("escape")
        await pilot.pause()

        # 2. Clicking TopBar `+Dir N` chip during content search must open NamePromptModal & create folder
        top_bar = app.query_one("#top-bar", widgets_mod.TopBar)
        offset = _chip_click_offset(top_bar, "+Dir N")
        await pilot.click("#top-bar", offset=offset)
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal), (
            "Clicking TopBar +Dir chip must bypass content-match stepping and open NamePromptModal"
        )
        assert app.content_match_cursor == 1
        await _submit_name_prompt(app, pilot, "from_topbar_during_search")
        assert (ws / "from_topbar_during_search").is_dir()

        # 3. Direct action_new_folder(force_create=True) in Explorer during active content search
        await pilot.press("f")
        await pilot.pause()
        app._explorer_load_dir(str(ws))
        await pilot.pause()
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp.value = "TARGET_TOKEN"
        await pilot.press("enter")
        await _wait_for_explorer_content(app, pilot)
        multi_idx = next(i for i, h in enumerate(app.explorer_content_hits) if h.name == "multi_hit.txt")
        app.explorer_set_right_cursor(multi_idx)
        await pilot.pause()
        await pilot.press("n")
        await pilot.pause()
        assert app.content_match_cursor == 1

        offset_exp = _chip_click_offset(top_bar, "+Dir N")
        await pilot.click("#top-bar", offset=offset_exp)
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        assert app.content_match_cursor == 1
        await pilot.press("escape")
        await pilot.pause()


# ===========================================================================
# R-DIR-005 — Create-folder error reporting without state corruption
# ===========================================================================


@pytest.mark.asyncio
async def test_r_dir_005_invalid_folder_name_logs_error_and_preserves_state(tmp_path: Path) -> None:
    ws = tmp_path / "err_invalid_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "beta").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dir_before = norm_key(app.explorer_dir)
        cur_before = app._explorer_highlighted_folder().name

        # 1. Path-separator name `bad/name` is rejected inline by NamePromptModal without creating anything
        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "bad/name")
        assert not (ws / "bad").exists()
        if isinstance(app.screen, NamePromptModal):
            err_txt = _static_plain(app.screen.query_one("#modal-error", Static))
            assert err_txt.strip() != "", "Expected inline validation error for 'bad/name'"
            await pilot.press("escape")
            await pilot.pause()

        # 2. Invalid reserved-char name `bad:name` reaches safe_create_folder -> FileOpError -> error log event
        ev_before = len(app.event_log.entries)
        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "bad:name")

        assert not (ws / "bad:name").exists()
        new_events = app.event_log.entries[ev_before:]
        assert any(sev == "error" for _, sev, _ in new_events), (
            f"Expected error event logged for invalid folder name 'bad:name'; got {new_events!r}"
        )
        assert norm_key(app.explorer_dir) == dir_before
        assert app._explorer_highlighted_folder() is not None
        assert app._explorer_highlighted_folder().name == cur_before


@pytest.mark.asyncio
async def test_r_dir_005_duplicate_folder_name_logs_error_and_preserves_state(
    tmp_path: Path,
) -> None:
    ws = tmp_path / "err_dup_ws"
    (ws / "existing_dir").mkdir(parents=True)
    (ws / "existing_dir" / "keep.txt").write_text("keep\n", encoding="utf-8")
    (ws / "z_other").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dir_before = norm_key(app.explorer_dir)
        ev_before = len(app.event_log.entries)

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "existing_dir")

        assert (ws / "existing_dir" / "keep.txt").is_file()
        new_events = app.event_log.entries[ev_before:]
        assert any(sev == "error" for _, sev, _ in new_events), (
            f"Expected error event logged for duplicate folder name; got {new_events!r}"
        )
        assert norm_key(app.explorer_dir) == dir_before
        assert "existing_dir" in [f.name for f in app.explorer_center_listing.folders]


@pytest.mark.asyncio
async def test_r_dir_005_missing_parent_logs_error_and_preserves_state(tmp_path: Path) -> None:
    vanishing = tmp_path / "vanishing_parent"
    vanishing.mkdir(parents=True)

    app = _make_app(tmp_path, vanishing, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dir_before = norm_key(app.explorer_dir)

        await pilot.press("N")
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)

        # Remove target parent folder before submitting modal
        os.rmdir(vanishing)
        ev_before = len(app.event_log.entries)
        await _submit_name_prompt(app, pilot, "orphan_dir")

        new_events = app.event_log.entries[ev_before:]
        assert any(sev == "error" for _, sev, _ in new_events), (
            f"Expected error event logged when parent folder is missing; got {new_events!r}"
        )
        assert norm_key(app.explorer_dir) == dir_before
        assert not isinstance(app.screen, NamePromptModal)


# ===========================================================================
# R-REF-001 — Keyboard refresh bindings and Workbench active-scan restart
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_001_bindings_palette_and_zero_arg_compat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bindings_by_key = {b.key: b.action for b in FolioApp.BINDINGS}
    assert bindings_by_key.get("r") == "rescan"
    assert bindings_by_key.get("f5") == "rescan", (
        f"Expected 'f5' bound to 'rescan' in FolioApp.BINDINGS; got {bindings_by_key.get('f5')!r}"
    )
    assert bindings_by_key.get("ctrl+r") == "rescan", (
        f"Expected 'ctrl+r' bound to 'rescan' in FolioApp.BINDINGS; got {bindings_by_key.get('ctrl+r')!r}"
    )

    ws = tmp_path / "ref_palette_ws"
    (ws / "alpha").mkdir(parents=True)
    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        provider = FolioCommands(app.screen)
        items = provider._items()
        refresh_items = [
            (label, desc, cb)
            for label, desc, cb in items
            if ("refresh" in label.lower() or "rescan" in label.lower())
            and re.search(r"(?i)\bf5\b", f"{label} {desc}")
            and re.search(r"(?i)\bctrl\+r\b", f"{label} {desc}")
        ]
        assert len(refresh_items) >= 1, (
            f"Expected Command Palette refresh entry advertising r / F5 / Ctrl+R; "
            f"got {[(l, d) for l, d, _ in items]}"
        )

        calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        orig_rescan = app.action_rescan

        def _spy(*args: Any, **kwargs: Any) -> Any:
            calls.append((args, dict(kwargs)))
            return orig_rescan(*args, **kwargs)

        monkeypatch.setattr(app, "action_rescan", _spy)
        refresh_items[0][2]()
        await _wait_for_scan(app, pilot)
        assert len(calls) == 1
        args, kwargs = calls[0]
        assert kwargs.get("force") is True or (len(args) >= 1 and args[0] is True), (
            f"Expected palette Refresh callback to pass force=True; got args={args}, kwargs={kwargs}"
        )

        # F-10: 0-arg action_rescan() compatibility (used by action_open_fullscreen_bash)
        orig_rescan()
        await _wait_for_scan(app, pilot)


@pytest.mark.asyncio
async def test_r_ref_001_f5_and_ctrl_r_invalidate_health_cache_before_pane_b(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dir_a = tmp_path / "ref_dual_a"
    dir_b = tmp_path / "ref_dual_b"
    (dir_a / "a_orig").mkdir(parents=True)
    (dir_b / "sub_ok").mkdir(parents=True)

    app = _make_app(tmp_path, dir_a, explore=True)
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(dir_b))
        await pilot.pause()

        call_order: list[str] = []
        orig_invalidate = app.health_cache.invalidate
        orig_pane_b_refresh = app.pane_b_refresh

        def _spy_invalidate(path: Any = None) -> Any:
            call_order.append("invalidate")
            return orig_invalidate(path)

        def _spy_pane_b_refresh(*args: Any, **kwargs: Any) -> Any:
            call_order.append("pane_b_refresh")
            return orig_pane_b_refresh(*args, **kwargs)

        monkeypatch.setattr(app.health_cache, "invalidate", _spy_invalidate)
        monkeypatch.setattr(app, "pane_b_refresh", _spy_pane_b_refresh)

        for key, tag in (("f5", "f5"), ("ctrl+r", "ctrlr")):
            call_order.clear()
            app.health_cache.set(str(dir_b / "sub_ok"), "denied")
            app._preview_cache["stale_key"] = object()  # type: ignore[assignment]
            os.mkdir(dir_a / f"ext_{tag}_a")
            os.mkdir(dir_b / f"ext_{tag}_b")

            await pilot.press(key)
            await pilot.pause()
            await pilot.pause()

            assert "invalidate" in call_order and "pane_b_refresh" in call_order, (
                f"Expected health_cache.invalidate and pane_b_refresh on {key}; got {call_order}"
            )
            assert call_order.index("invalidate") < call_order.index("pane_b_refresh"), (
                f"Expected health_cache.invalidate BEFORE pane_b_refresh on {key}; got {call_order}"
            )
            assert "stale_key" not in app._preview_cache
            assert f"ext_{tag}_a" in [f.name for f in app.explorer_center_listing.folders]
            assert f"ext_{tag}_b" in [f.name for f in app.pane_b_listing.folders]
            sub_ok_entry = next(f for f in app.pane_b_listing.folders if f.name == "sub_ok")
            assert sub_ok_entry.access == "ok"


@pytest.mark.asyncio
async def test_r_ref_001_explorer_refresh_preserves_right_pane_file_cursor(tmp_path: Path) -> None:
    ws = tmp_path / "ref_exp_cursor_ws"
    (ws / "sub").mkdir(parents=True)
    (ws / "sub" / "a_first.txt").write_text("1\n", encoding="utf-8")
    (ws / "sub" / "b_second.txt").write_text("2\n", encoding="utf-8")
    (ws / "sub" / "c_third.txt").write_text("3\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await pilot.pause()
        # Glide into right pane for `sub` and select `b_second.txt`
        await pilot.press("right")
        await pilot.pause()
        assert app.focused is app.query_one("#explorer-right", ExplorerFilesFinderPane)
        await pilot.press("down")
        await pilot.pause()
        sel_before = app.selected_entry()
        assert sel_before is not None and sel_before.name == "b_second.txt"

        # Add an external file sorting before `b_second.txt` and an external root subfolder
        (ws / "sub" / "aa_external.txt").write_text("ext\n", encoding="utf-8")
        os.mkdir(ws / "ext_root_dir")

        await pilot.press("f5")
        await pilot.pause()
        refreshed = await _wait_until(
            lambda: "aa_external.txt" in [f.name for f in app.explorer_right_listing.files],
            pilot,
            timeout=2.0,
        )
        assert refreshed, (
            f"Expected F5 to refresh right pane files; got {[f.name for f in app.explorer_right_listing.files]}"
        )
        assert "ext_root_dir" in [f.name for f in app.explorer_center_listing.folders]
        sel_after = app.selected_entry()
        assert sel_after is not None and sel_after.name == "b_second.txt", (
            f"Expected F5 Explorer refresh to preserve right-pane file cursor 'b_second.txt'; "
            f"got {sel_after.name if sel_after else None!r}"
        )


@pytest.mark.asyncio
async def test_r_ref_001_workbench_active_scan_cancel_and_restart(tmp_path: Path) -> None:
    ws = tmp_path / "ref_wb_restart_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "alpha" / "a.txt").write_text("a\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(130, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        for key in ("r", "f5", "ctrl+r"):
            fake_scanner = _FakeActiveScanner()
            gen_before = app.scan_generation
            app.active_scanner = fake_scanner
            app.scan_running = True

            await pilot.press(key)
            await pilot.pause()

            assert fake_scanner.cancelled is True, (
                f"Expected {key!r} to cancel active Workbench scanner instead of returning early"
            )
            assert app.scan_generation > gen_before, (
                f"Expected {key!r} to increment scan_generation above {gen_before}, got {app.scan_generation}"
            )
            await _wait_for_scan(app, pilot)


# ===========================================================================
# R-REF-002 — Option A clickable top-bar chips with narrow-width collapse
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_002_topbar_wide_and_96_cjk_dual_chips(tmp_path: Path) -> None:
    cjk_ws = tmp_path / "项目_テスト_ディレクトリ"
    (cjk_ws / "sub").mkdir(parents=True)
    (cjk_ws / "sub" / "a.txt").write_text("a\n", encoding="utf-8")

    # 1. Width 96 with DUAL badge + CJK folder name (F-8 exact cell budget check)
    app_96 = _make_app(tmp_path, cjk_ws, explore=True)
    async with app_96.run_test(size=(96, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(widgets_mod, "TopBar"), "Expected TopBar class in folio.widgets"
        TopBar = widgets_mod.TopBar
        top_bar = app_96.query_one("#top-bar")
        assert isinstance(top_bar, TopBar), f"Expected #top-bar to be TopBar, got {type(top_bar).__name__}"
        assert top_bar.can_focus is False

        await pilot.press("S")
        await pilot.pause()
        assert app_96.dual_open is True

        plain_96 = _static_plain(top_bar)
        content_w_96 = top_bar.content_size.width
        assert "\n" not in plain_96
        assert cell_len(plain_96) <= content_w_96, (
            f"TopBar overflow at w=96: {cell_len(plain_96)} > {content_w_96} ({plain_96!r})"
        )
        assert "+Dir N" in plain_96, f"Missing +Dir N chip at w=96 DUAL+CJK: {plain_96!r}"
        assert "↻ r" in plain_96, f"Missing refresh chip at w=96 DUAL+CJK: {plain_96!r}"

        spans_96 = getattr(top_bar, "_action_spans", getattr(top_bar, "action_spans", None))
        assert spans_96 is not None and len(spans_96) == 2
        by_action_96 = {act: (x0, x1) for x0, x1, act in spans_96}
        assert set(by_action_96) == {"new_folder", "refresh"}
        for act, (x0, x1) in by_action_96.items():
            assert 0 <= x0 < x1 <= content_w_96
            sliced = _slice_cells(plain_96, x0, x1)
            if act == "new_folder":
                assert "+Dir" in sliced, f"Span ({x0}, {x1}) sliced {sliced!r} instead of +Dir"
            else:
                assert "↻" in sliced or "r" in sliced, f"Span ({x0}, {x1}) sliced {sliced!r} instead of refresh"

    # 2. Width 120 across both Explorer and Workbench (T-214)
    app_120 = _make_app(tmp_path, cjk_ws, explore=True)
    async with app_120.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        TopBar = widgets_mod.TopBar
        top_bar = app_120.query_one("#top-bar", TopBar)

        for mode_label in ("explorer", "workbench"):
            plain = _static_plain(top_bar)
            content_w = top_bar.content_size.width
            assert cell_len(plain) <= content_w
            assert "+Dir N" in plain, f"Missing +Dir N in {mode_label} at w=120: {plain!r}"
            assert "↻ r" in plain, f"Missing refresh chip in {mode_label} at w=120: {plain!r}"
            spans = getattr(top_bar, "_action_spans", getattr(top_bar, "action_spans", None))
            assert spans is not None and {act for _, _, act in spans} == {"new_folder", "refresh"}
            if mode_label == "explorer":
                await pilot.press("f")
                await _wait_for_scan(app_120, pilot)
                assert app_120.view_mode == "workbench"


@pytest.mark.asyncio
async def test_r_ref_002_topbar_click_new_folder_and_ignore_padding(tmp_path: Path) -> None:
    ws = tmp_path / "topbar_click_dir_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(widgets_mod, "TopBar"), "Expected TopBar class in folio.widgets"
        top_bar = app.query_one("#top-bar", widgets_mod.TopBar)

        # 1. Left-clicking +Dir N chip opens NamePromptModal
        dir_offset = _chip_click_offset(top_bar, "+Dir N")
        await pilot.click("#top-bar", offset=dir_offset)
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal), (
            "Clicking TopBar +Dir N chip did not open NamePromptModal"
        )
        await pilot.press("escape")
        await pilot.pause()

        # 2. Right-clicking (non-primary button=3) on +Dir N chip does nothing
        await pilot.click("#top-bar", offset=dir_offset, button=3)
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal)

        # 3. F-8 CSS padding trap: span at content cell 0 must NOT trigger on padding click x=0
        pad_left = top_bar.content_region.x - top_bar.region.x
        pad_top = top_bar.content_region.y - top_bar.region.y
        assert pad_left >= 1, f"Expected #top-bar horizontal CSS padding >= 1, got {pad_left}"
        top_bar.set_bar_content(Text("+Dir N"), [(0, 6, "new_folder")])
        await pilot.pause()

        await pilot.click("#top-bar", offset=(0, pad_top))
        await pilot.pause()
        assert not isinstance(app.screen, NamePromptModal), (
            "Clicking CSS padding x=0 (get_content_offset is None) must be ignored"
        )

        # Clicking inside content cell 0..5 triggers the span
        await pilot.click("#top-bar", offset=(pad_left + 1, pad_top))
        await pilot.pause()
        assert isinstance(app.screen, NamePromptModal)
        await pilot.press("escape")
        await pilot.pause()


@pytest.mark.asyncio
async def test_r_ref_002_topbar_click_refresh_triggers_rescan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "topbar_click_ref_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(widgets_mod, "TopBar"), "Expected TopBar class in folio.widgets"
        top_bar = app.query_one("#top-bar", widgets_mod.TopBar)

        calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(*args: Any, **kwargs: Any) -> Any:
            calls.append((args, dict(kwargs)))
            return orig_rescan(*args, **kwargs)

        monkeypatch.setattr(app, "action_rescan", _spy_rescan)
        os.mkdir(ws / "from_chip_refresh")

        ref_offset = _chip_click_offset(top_bar, "↻ r")
        await pilot.click("#top-bar", offset=ref_offset)
        await pilot.pause()

        assert len(calls) >= 1, "Clicking TopBar refresh chip did not trigger action_rescan"
        args, kwargs = calls[-1]
        assert kwargs.get("force") is True or (len(args) >= 1 and args[0] is True)
        assert "from_chip_refresh" in [f.name for f in app.explorer_center_listing.folders]


@pytest.mark.asyncio
async def test_r_ref_002_topbar_narrow_width_omits_chips(tmp_path: Path) -> None:
    ws = tmp_path / "topbar_narrow_ws"
    (ws / "alpha").mkdir(parents=True)

    for width in (95, 80):
        app = _make_app(tmp_path, ws, explore=True)
        async with app.run_test(size=(width, 34), notifications=False) as pilot:
            await pilot.pause()
            assert hasattr(widgets_mod, "TopBar"), "Expected TopBar class in folio.widgets"
            top_bar = app.query_one("#top-bar", widgets_mod.TopBar)
            plain = _static_plain(top_bar)
            assert "+Dir" not in plain, f"Expected +Dir omitted at w={width}; got {plain!r}"
            assert "↻ r" not in plain, f"Expected refresh chip omitted at w={width}; got {plain!r}"
            assert cell_len(plain) <= top_bar.content_size.width
            spans = getattr(top_bar, "_action_spans", getattr(top_bar, "action_spans", ()))
            assert tuple(spans) == (), f"Expected empty action_spans at w={width}; got {spans!r}"


# ===========================================================================
# R-REF-003 — KeyLegendBar and Explorer empty-folder discoverability cues
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_003_key_legend_explorer_widths_and_cues(tmp_path: Path) -> None:
    ws = tmp_path / "legend_exp_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "beta").mkdir(parents=True)

    for width in (112, 120, 148, 200):
        app = _make_app(tmp_path, ws, explore=True)
        async with app.run_test(size=(width, 34), notifications=False) as pilot:
            await pilot.pause()
            legend = app.query_one("#key-legend", KeyLegendBar)

            # Explorer single mode
            raw_single = legend.render().plain
            norm_single = " ".join(raw_single.split())
            assert "\n" not in raw_single
            assert cell_len(raw_single) <= legend.content_size.width, (
                f"Explorer single KeyLegendBar overflow at w={width}: "
                f"{cell_len(raw_single)} > {legend.content_size.width} ({raw_single!r})"
            )
            for chip in ("f Work", "/ Find", "J Places", "^L Path", "o Sort", "d Drives", "N +Dir", "r Refr", "? Keys", "q Quit"):
                assert chip in norm_single, f"Missing {chip!r} in Explorer single legend at w={width}: {norm_single!r}"
            if width >= 148:
                for chip in ("p Pin", "↵ Open", "w Mode", "l Console", "S Split"):
                    assert chip in norm_single, f"Missing {chip!r} in Explorer single legend at w={width}: {norm_single!r}"
            if width >= 200:
                for chip in ("Tab Pane", "Spc Mark"):
                    assert chip in norm_single, f"Missing {chip!r} in Explorer single legend at w={width}: {norm_single!r}"

            # Explorer Dual Split (Pane A focused)
            await pilot.press("S")
            await pilot.pause()
            app.query_one("#explorer-center", MillerCurrentPane).focus()
            await pilot.pause()

            raw_dual = legend.render().plain
            norm_dual = " ".join(raw_dual.split())
            assert "\n" not in raw_dual
            assert cell_len(raw_dual) <= legend.content_size.width, (
                f"Explorer dual KeyLegendBar overflow at w={width}: "
                f"{cell_len(raw_dual)} > {legend.content_size.width} ({raw_dual!r})"
            )
            for chip in ("f Work", "\\ Pane B", "S Split", "J Places", "^L Path", "N +Dir", "r Refr", "o Sort", "? Keys", "q Quit"):
                assert chip in norm_dual, f"Missing {chip!r} in Explorer dual legend at w={width}: {norm_dual!r}"
            if width >= 148:
                for chip in ("/ Find", "p Pin", "↵ Open", "d Drives"):
                    assert chip in norm_dual, f"Missing {chip!r} in Explorer dual legend at w={width}: {norm_dual!r}"
            if width >= 200:
                for chip in ("Spc Mark", "Del Trash"):
                    assert chip in norm_dual, f"Missing {chip!r} in Explorer dual legend at w={width}: {norm_dual!r}"


@pytest.mark.asyncio
async def test_r_ref_003_key_legend_workbench_and_dual_widths(tmp_path: Path) -> None:
    ws = tmp_path / "legend_wb_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "beta").mkdir(parents=True)

    for width in (112, 120, 148, 200):
        app = _make_app(tmp_path, ws, explore=False)
        async with app.run_test(size=(width, 34), notifications=False) as pilot:
            await _wait_for_scan(app, pilot)
            legend = app.query_one("#key-legend", KeyLegendBar)

            # Workbench single mode
            raw_wb = legend.render().plain
            norm_wb = " ".join(raw_wb.split())
            assert "\n" not in raw_wb
            assert cell_len(raw_wb) <= legend.content_size.width, (
                f"Workbench KeyLegendBar overflow at w={width}: "
                f"{cell_len(raw_wb)} > {legend.content_size.width} ({raw_wb!r})"
            )
            for chip in ("f Expl", "[/] Grp", "^O Hub", "Bksp Up", "/ Filter", "N +Dir", "r Refr", "? Keys", "q Quit"):
                assert chip in norm_wb, f"Missing {chip!r} in Workbench legend at w={width}: {norm_wb!r}"
            if width >= 120:
                assert "s Tools" in norm_wb, f"Missing 's Tools' in Workbench legend at w={width}: {norm_wb!r}"
            if width >= 148:
                for chip in (": PS", "w Mode", "l Console", "S Split"):
                    assert chip in norm_wb, f"Missing {chip!r} in Workbench legend at w={width}: {norm_wb!r}"
            if width >= 200:
                for chip in ("Spc Mark", "1-9 Pins", "^P Cmds"):
                    assert chip in norm_wb, f"Missing {chip!r} in Workbench legend at w={width}: {norm_wb!r}"

            # Dual Split Workbench / Pane B focused
            await pilot.press("S")
            await pilot.pause()
            app.query_one("#pane-b", SecondaryFolderPane).focus()
            await pilot.pause()

            raw_pb = legend.render().plain
            norm_pb = " ".join(raw_pb.split())
            assert "\n" not in raw_pb
            assert cell_len(raw_pb) <= legend.content_size.width, (
                f"Dual Split Pane B KeyLegendBar overflow at w={width}: "
                f"{cell_len(raw_pb)} > {legend.content_size.width} ({raw_pb!r})"
            )
            for chip in ("\\ Pane A", "S Unsplit", "c Copy->A", "m Move->A", "Del Trash", "n/N New", "r Refr", "? Keys", "q Quit"):
                assert chip in norm_pb, f"Missing {chip!r} in Dual Pane B legend at w={width}: {norm_pb!r}"
            if width >= 120:
                assert "o Sort" in norm_pb, f"Missing 'o Sort' in Dual Pane B legend at w={width}: {norm_pb!r}"
            if width >= 148:
                for chip in ("Spc Mark", "1-9 Pins", "s Tools"):
                    assert chip in norm_pb, f"Missing {chip!r} in Dual Pane B legend at w={width}: {norm_pb!r}"


@pytest.mark.asyncio
async def test_r_ref_003_empty_explorer_center_hints_fit_width(tmp_path: Path) -> None:
    empty_ws = tmp_path / "empty_hints_ws"
    empty_ws.mkdir(parents=True)

    for size in ((96, 24), (120, 34), (150, 44)):
        app = _make_app(tmp_path, empty_ws, explore=True)
        async with app.run_test(size=size, notifications=False) as pilot:
            await pilot.pause()
            pane = app.query_one("#explorer-center", MillerCurrentPane)
            plain = _static_plain(pane)
            assert "N New dir" in plain, f"Missing 'N New dir' hint at {size}: {plain!r}"
            assert "r / F5 Refresh" in plain, f"Missing 'r / F5 Refresh' hint at {size}: {plain!r}"
            content_w = pane.content_size.width
            for line in plain.splitlines():
                assert cell_len(line) <= content_w, (
                    f"Empty MillerCurrentPane line clipped at {size}: "
                    f"cell_len={cell_len(line)} > width={content_w} ({line!r})"
                )


# ===========================================================================
# R-REF-004 — Non-blocking background auto-detection and AppFocus sync
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_004_explorer_external_mkdir_watch_and_focus_regain(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "watch_exp_ws"
    (ws / "alpha").mkdir(parents=True)
    (ws / "beta").mkdir(parents=True)
    (ws / "beta" / "mark_me.txt").write_text("m\n", encoding="utf-8")

    # 1. fs_watch_enabled=False leaves _fs_watch_timer as None
    app_off = _make_app(tmp_path, ws, explore=True, extra_kwargs={"fs_watch_enabled": False})
    async with app_off.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app_off._fs_watch_timer is None

    # 2. fs_watch_enabled=True starts timer and detects external mkdir right after mount via AppFocus (F-1)
    app = _make_app(tmp_path, ws, explore=True, extra_kwargs={"fs_watch_enabled": True})
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        assert app._fs_watch_timer is not None
        os.mkdir(ws / "ext_after_mount")
        app.post_message(events.AppFocus())
        found_mount = await _wait_until(
            lambda: "ext_after_mount" in [f.name for f in app.explorer_center_listing.folders],
            pilot,
            timeout=3.0,
        )
        assert found_mount, (
            f"Expected AppFocus immediately after mount to detect ext_after_mount; "
            f"got {[f.name for f in app.explorer_center_listing.folders]}"
        )
        await _wait_for_watch(app, pilot)

        # Highlight `beta`, mark a file, keep #explorer-center focused
        center = app.query_one("#explorer-center", MillerCurrentPane)
        center.focus()
        await pilot.pause()
        while (app._explorer_highlighted_folder() is not None) and (
            app._explorer_highlighted_folder().name != "beta"
        ):
            await pilot.press("down")
            await pilot.pause()
        assert app._explorer_highlighted_folder().name == "beta"
        # Mark a file via right pane then return focus to center
        await pilot.press("right")
        await pilot.pause()
        await pilot.press("space")
        await pilot.pause()
        await pilot.press("left")
        await pilot.pause()
        assert app.marked.count == 1
        assert app.focused is center
        assert app._explorer_highlighted_folder().name == "beta"

        # F-2: Quiet watch poll must NOT call health_cache.invalidate()
        invalidate_calls: list[Any] = []
        orig_inv = app.health_cache.invalidate

        def _spy_inv(path: Any = None) -> Any:
            invalidate_calls.append(path)
            return orig_inv(path)

        monkeypatch.setattr(app.health_cache, "invalidate", _spy_inv)

        os.mkdir(ws / "a_ext_by_timer")
        app._dispatch_fs_watch_poll(reason="timer")
        found_timer = await _wait_until(
            lambda: "a_ext_by_timer" in [f.name for f in app.explorer_center_listing.folders],
            pilot,
            timeout=3.0,
        )
        assert found_timer, "Expected background watch poll to detect a_ext_by_timer in Explorer"
        assert app.focused is center, "Quiet Explorer watch sync must preserve focus"
        assert app._explorer_highlighted_folder() is not None
        assert app._explorer_highlighted_folder().name == "beta", (
            "Quiet Explorer watch sync must preserve highlighted folder target 'beta'"
        )
        assert app.marked.count == 1, "Quiet Explorer watch sync must preserve marked queue"
        assert invalidate_calls == [], (
            f"Quiet Explorer watch sync must call health_cache.invalidate() 0 times; got {invalidate_calls}"
        )

        # 3. F-1: External mkdir immediately after action_rescan detected via AppFocus
        app.action_rescan()
        os.mkdir(ws / "ext_after_rescan")
        app.post_message(events.AppFocus())
        found_post_rescan = await _wait_until(
            lambda: "ext_after_rescan" in [f.name for f in app.explorer_center_listing.folders],
            pilot,
            timeout=3.0,
        )
        assert found_post_rescan, (
            f"Expected AppFocus immediately after action_rescan to detect ext_after_rescan; "
            f"got {[f.name for f in app.explorer_center_listing.folders]}"
        )


@pytest.mark.asyncio
async def test_r_ref_004_workbench_external_mkdir_quiet_tree_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "watch_wb_ws"
    (ws / "keep_alpha").mkdir(parents=True)
    (ws / "keep_alpha" / "a.txt").write_text("a\n", encoding="utf-8")
    (ws / "keep_beta").mkdir(parents=True)
    (ws / "keep_beta" / "b.txt").write_text("b\n", encoding="utf-8")
    (ws / "other.txt").write_text("other\n", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        await _wait_for_watch(app, pilot)
        assert hasattr(app, "_dispatch_fs_watch_poll"), "Expected _dispatch_fs_watch_poll on FolioApp"
        tree = app.query_one("#tree", FolioTree)

        # Expand keep_alpha, mark keep_alpha/a.txt, filter by "keep", select keep_beta
        await _select_tree_entry(app, pilot, "keep_alpha")
        await pilot.press("right")
        await pilot.pause()
        await _select_tree_entry(app, pilot, "a.txt")
        await pilot.press("space")
        await pilot.pause()
        assert app.marked.count == 1

        await pilot.press("slash")
        await pilot.pause()
        app.query_one("#filter-input", Input).value = "keep"
        await pilot.press("enter")
        await pilot.pause()
        await _select_tree_entry(app, pilot, "keep_beta")
        assert app.filter_query == "keep"
        assert app.selected_entry() is not None and app.selected_entry().name == "keep_beta"

        invalidate_calls: list[Any] = []
        rescan_calls: list[Any] = []
        orig_inv = app.health_cache.invalidate
        orig_rescan = app.action_rescan
        monkeypatch.setattr(
            app.health_cache, "invalidate", lambda p=None: (invalidate_calls.append(p), orig_inv(p))[1]
        )
        monkeypatch.setattr(
            app, "action_rescan", lambda *a, **kw: (rescan_calls.append((a, kw)), orig_rescan(*a, **kw))[1]
        )

        # 1. Watch timer poll detects external mkdir `keep_gamma`
        os.mkdir(ws / "keep_gamma")
        app._dispatch_fs_watch_poll(reason="timer")
        found_gamma = await _wait_until(
            lambda: "keep_gamma" in [e.name for e, _, _ in tree.rows],
            pilot,
            timeout=3.0,
        )
        assert found_gamma, (
            f"Expected quiet Workbench watch sync to insert keep_gamma; got {[e.name for e, _, _ in tree.rows]}"
        )
        assert app.focused is tree
        assert app.selected_entry() is not None and app.selected_entry().name == "keep_beta"
        assert norm_key(str(ws / "keep_alpha")) in app.expanded
        assert app.filter_query == "keep"
        assert app.marked.count == 1
        assert invalidate_calls == []
        assert rescan_calls == []

        # 2. AppFocus detects external mkdir `keep_delta`
        os.mkdir(ws / "keep_delta")
        app.post_message(events.AppFocus())
        found_delta = await _wait_until(
            lambda: "keep_delta" in [e.name for e, _, _ in tree.rows],
            pilot,
            timeout=3.0,
        )
        assert found_delta, "Expected AppFocus to detect keep_delta in Workbench"
        assert invalidate_calls == []
        assert rescan_calls == []


@pytest.mark.asyncio
async def test_r_ref_004_pane_b_external_mkdir_quiet_sync(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dir_a = tmp_path / "watch_pb_a"
    dir_b = tmp_path / "watch_pb_b"
    dir_a.mkdir(parents=True)
    (dir_b / "b_one").mkdir(parents=True)
    (dir_b / "b_two").mkdir(parents=True)
    (dir_b / "b_file.txt").write_text("file\n", encoding="utf-8")

    app = _make_app(tmp_path, dir_a, explore=True)
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(app, "_dispatch_fs_watch_poll"), "Expected _dispatch_fs_watch_poll on FolioApp"
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(dir_b))
        await pilot.pause()
        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        pane_b.focus()
        await pilot.pause()

        # Mark b_file.txt and place cursor on b_two
        entries_b = app._pane_b_entries()
        idx_file = next(i for i, e in enumerate(entries_b) if e.name == "b_file.txt")
        app.pane_b_set_cursor(idx_file)
        await pilot.press("space")
        await pilot.pause()
        idx_two = next(i for i, e in enumerate(entries_b) if e.name == "b_two")
        app.pane_b_set_cursor(idx_two)
        await pilot.pause()
        assert app.marked.count == 1
        assert app.selected_entry() is not None and app.selected_entry().name == "b_two"
        await _wait_for_watch(app, pilot)

        invalidate_calls: list[Any] = []
        orig_inv = app.health_cache.invalidate
        monkeypatch.setattr(
            app.health_cache, "invalidate", lambda p=None: (invalidate_calls.append(p), orig_inv(p))[1]
        )

        # Create folder sorting BEFORE b_two to verify cursor target preservation
        os.mkdir(dir_b / "a_ext_pane_b")
        app._dispatch_fs_watch_poll(reason="timer")
        found = await _wait_until(
            lambda: "a_ext_pane_b" in [f.name for f in app.pane_b_listing.folders],
            pilot,
            timeout=3.0,
        )
        assert found, (
            f"Expected watch poll to detect a_ext_pane_b in Pane B; "
            f"got {[f.name for f in app.pane_b_listing.folders]}"
        )
        assert app.focused is pane_b
        assert app.selected_entry() is not None and app.selected_entry().name == "b_two"
        assert app.marked.count == 1
        assert invalidate_calls == []


@pytest.mark.asyncio
async def test_r_ref_004_modal_suppression_and_stale_generation_discard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "watch_modal_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await _wait_for_watch(app, pilot)

        assert hasattr(app_mod, "FsWatchChangeMessage"), "Expected FsWatchChangeMessage in folio.app"
        FsWatchChangeMessage = app_mod.FsWatchChangeMessage
        assert FsWatchChangeMessage.handler_name == "on_fs_watch_change_message"

        # 1. ModalScreen suppresses timer poll dispatch and change application
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal) and isinstance(app.screen, ModalScreen)

        os.mkdir(ws / "behind_modal_dir")
        rc = app._dispatch_fs_watch_poll(reason="timer")
        assert rc == 0, f"Expected timer watch poll suppressed while modal open (0), got {rc}"

        app.post_message(
            FsWatchChangeMessage(app._fs_watch_generation, "timer", {}, (str(ws),))
        )
        await pilot.pause()
        await pilot.pause()
        assert "behind_modal_dir" not in [f.name for f in app.explorer_center_listing.folders], (
            "Modal screen must suppress quiet refresh behind modal"
        )

        # Close modal
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ModalScreen)

        # 2. Stale-generation FsWatchChangeMessage is discarded without clobbering newer in-flight state (F-5)
        applied: list[Any] = []
        orig_apply = app._apply_quiet_fs_changes
        monkeypatch.setattr(
            app,
            "_apply_quiet_fs_changes",
            lambda dirs, **kw: (applied.append(dirs), orig_apply(dirs, **kw))[1],
        )

        cur_gen = app._fs_watch_generation
        app._fs_watch_in_flight = True
        app.post_message(FsWatchChangeMessage(cur_gen - 1, "timer", {}, (str(ws),)))
        await pilot.pause()
        await pilot.pause()

        assert applied == [], f"Stale generation message must not apply changes; got {applied}"
        assert app._fs_watch_in_flight is True, (
            "Stale generation message must not clear _fs_watch_in_flight for a newer poll (F-5)"
        )
        app._fs_watch_in_flight = False


@pytest.mark.asyncio
async def test_r_ref_004_remote_share_excluded_zero_probes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "watch_remote_local"
    denied_dir = tmp_path / "watch_denied_dir"
    fake_remote_dir = tmp_path / "watch_fake_remote"
    for p in (ws / "alpha", denied_dir, fake_remote_dir):
        p.mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await pilot.pause()
        await _wait_for_watch(app, pilot)
        assert hasattr(app, "_collect_watched_local_dirs"), (
            "Expected _collect_watched_local_dirs on FolioApp"
        )
        await pilot.press("S")
        await pilot.pause()

        import folio.fs_watch as fs_watch_mod

        remote_unc = r"\\remote-srv\share\proj"
        app.pane_b_dir = remote_unc
        app.health_cache.set(str(denied_dir), "denied")

        watched = app._collect_watched_local_dirs(extra_paths=[remote_unc, str(denied_dir)])
        watched_keys = {norm_key(p) for p in watched}
        assert norm_key(str(ws)) in watched_keys
        assert not any("remote-srv" in p for p in watched), (
            f"Remote UNC share leaked into watched dirs: {watched!r}"
        )
        assert norm_key(str(denied_dir)) not in watched_keys, (
            f"Cached denied dir leaked into watched dirs: {watched!r}"
        )

        scanned_paths: list[str] = []
        orig_scandir = os.scandir

        def _spy_scandir(path: Any = ".") -> Any:
            p_str = str(os.fspath(path))
            scanned_paths.append(p_str)
            return orig_scandir(path)

        invalidate_calls: list[Any] = []
        orig_inv = app.health_cache.invalidate
        monkeypatch.setattr(os, "scandir", _spy_scandir)
        monkeypatch.setattr(
            app.health_cache, "invalidate", lambda p=None: (invalidate_calls.append(p), orig_inv(p))[1]
        )

        app._dispatch_fs_watch_poll(reason="timer")
        await _wait_for_watch(app, pilot)
        app.post_message(events.AppFocus())
        await _wait_for_watch(app, pilot)

        assert not any("remote-srv" in p for p in scanned_paths), (
            f"Watch worker scanned remote UNC path: {scanned_paths!r}"
        )
        assert not any(norm_key(p) == norm_key(str(denied_dir)) for p in scanned_paths), (
            f"Watch worker scanned denied-cached dir: {scanned_paths!r}"
        )
        assert invalidate_calls == [], (
            f"Watch poll must not call health_cache.invalidate(); got {invalidate_calls!r}"
        )

        # Also verify remote-classified mount/drive directory is excluded with 0 scandir calls
        orig_is_net = fs_watch_mod.is_network_path
        fake_remote_key = norm_key(str(fake_remote_dir))
        monkeypatch.setattr(
            fs_watch_mod,
            "is_network_path",
            lambda p, *a, **kw: norm_key(str(p)) == fake_remote_key or orig_is_net(p, *a, **kw),
        )
        app.pane_b_dir = str(fake_remote_dir)
        os.mkdir(fake_remote_dir / "ext_remote")
        scanned_paths.clear()

        watched2 = app._collect_watched_local_dirs()
        assert fake_remote_key not in {norm_key(p) for p in watched2}
        app._dispatch_fs_watch_poll(reason="timer")
        await _wait_for_watch(app, pilot)
        app.post_message(events.AppFocus())
        await _wait_for_watch(app, pilot)

        assert not any(norm_key(p) == fake_remote_key for p in scanned_paths), (
            f"Watch worker scanned remote-classified dir {fake_remote_dir}: {scanned_paths!r}"
        )
        assert invalidate_calls == []


# ===========================================================================
# R-REF-005 — Bash Drawer post-command same-directory change sync
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_005_bash_same_cwd_mkdir_syncs_explorer_keeps_focus(tmp_path: Path) -> None:
    ws = tmp_path / "bash_sync_exp_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await _wait_for_watch(app, pilot)
        assert app._fs_watch_timer is None, "Background timer must be off so Bash completion trigger is isolated"

        await pilot.press("grave_accent")
        await pilot.pause()
        inp = app.query_one("#bash-input", Input)
        assert app.focused is inp

        inp.value = "mkdir from_bash_exp"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert (ws / "from_bash_exp").is_dir()

        appeared = await _wait_until(
            lambda: "from_bash_exp" in [f.name for f in app.explorer_center_listing.folders],
            pilot,
            timeout=2.5,
        )
        assert appeared, (
            f"Expected 'from_bash_exp' to appear in Explorer after same-cwd Bash mkdir; "
            f"got {[f.name for f in app.explorer_center_listing.folders]}"
        )
        assert norm_key(app.explorer_dir) == norm_key(str(ws))
        assert app.focused is inp, "Same-cwd Bash refresh must not steal focus from #bash-input"


@pytest.mark.asyncio
async def test_r_ref_005_bash_same_cwd_mkdir_syncs_workbench_keeps_focus(tmp_path: Path) -> None:
    ws = tmp_path / "bash_sync_wb_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=False)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        await _wait_for_watch(app, pilot)
        assert app._fs_watch_timer is None, "Background timer must be off so Bash completion trigger is isolated"

        await pilot.press("grave_accent")
        await pilot.pause()
        inp = app.query_one("#bash-input", Input)
        assert app.focused is inp

        inp.value = "mkdir from_bash_wb"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert (ws / "from_bash_wb").is_dir()

        tree = app.query_one("#tree", FolioTree)
        appeared = await _wait_until(
            lambda: "from_bash_wb" in [e.name for e, _, _ in tree.rows],
            pilot,
            timeout=2.5,
        )
        assert appeared, (
            f"Expected 'from_bash_wb' to appear in Workbench #tree.rows after same-cwd Bash mkdir; "
            f"got {[e.name for e, _, _ in tree.rows]}"
        )
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(ws))
        assert app.focused is inp, "Same-cwd Bash refresh must not steal focus from #bash-input"


# ===========================================================================
# R-REF-006 — Watch timer and worker cleanup on application unmount
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_006_unmount_stops_watch_timer_and_signals_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = tmp_path / "watch_unmount_ws"
    (ws / "alpha").mkdir(parents=True)

    stop_calls: list[str] = []
    timer_stop_calls: list[str] = []
    cancel_ev = threading.Event()

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(app, "_stop_fs_watch"), "Expected _stop_fs_watch on FolioApp"
        assert app._fs_watch_timer is not None, "Expected active _fs_watch_timer on mounted FolioApp"

        orig_stop_watch = app._stop_fs_watch
        orig_timer_stop = app._fs_watch_timer.stop

        def _spy_stop_watch() -> Any:
            stop_calls.append("stop_watch")
            return orig_stop_watch()

        def _spy_timer_stop() -> Any:
            timer_stop_calls.append("timer_stop")
            return orig_timer_stop()

        monkeypatch.setattr(app, "_stop_fs_watch", _spy_stop_watch)
        monkeypatch.setattr(app._fs_watch_timer, "stop", _spy_timer_stop)

        app._fs_watch_cancel = cancel_ev
        app._fs_watch_in_flight = True

    # Exiting `async with app.run_test(...)` triggers on_unmount
    assert len(stop_calls) >= 1, "Expected on_unmount to call _stop_fs_watch()"
    assert len(timer_stop_calls) >= 1, "Expected _fs_watch_timer.stop() to be called on unmount"
    assert app._fs_watch_timer is None
    assert cancel_ev.is_set() is True, "Expected active _fs_watch_cancel event to be set on unmount"
    assert app._fs_watch_in_flight is False


@pytest.mark.asyncio
async def test_r_ref_006_stop_fs_watch_is_idempotent(tmp_path: Path) -> None:
    ws = tmp_path / "watch_idempotent_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(app, "_stop_fs_watch"), "Expected _stop_fs_watch on FolioApp"

        cancel_ev = threading.Event()
        app._fs_watch_cancel = cancel_ev
        app._fs_watch_in_flight = True
        gen_0 = app._fs_watch_generation

        app._stop_fs_watch()
        assert app._fs_watch_timer is None
        assert cancel_ev.is_set() is True
        assert app._fs_watch_in_flight is False
        gen_1 = app._fs_watch_generation
        assert gen_1 > gen_0

        # Calling a second time with already-stopped state must be a safe no-op without raising
        app._stop_fs_watch()
        assert app._fs_watch_timer is None
        assert app._fs_watch_in_flight is False
        assert app._fs_watch_generation > gen_1



# ===========================================================================
# E5 Regression Tests — F-11, F-12, F-13, F-15, F-17
# ===========================================================================


@pytest.mark.asyncio
async def test_r_ref_001_action_rescan_works_programmatically_while_modal_open(tmp_path: Path) -> None:
    """F-11: Programmatic action_rescan() while a ModalScreen is open must still refresh Explorer."""
    from folio.op_modals import HelpModal

    ws = tmp_path / "modal_rescan_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        app.push_screen(HelpModal())
        await pilot.pause()
        assert isinstance(app.screen, ModalScreen)

        (ws / "created_during_modal").mkdir()
        app.action_rescan()
        await pilot.pause()

        names = [f.name for f in app.explorer_center_listing.folders]
        assert "created_during_modal" in names, (
            f"Programmatic action_rescan() during ModalScreen must refresh Explorer; got {names}"
        )


@pytest.mark.asyncio
async def test_r_ref_002_topbar_chips_recompute_cleanly_on_resize(tmp_path: Path) -> None:
    """F-12: Shrinking 140->96 and growing 96->140 keeps +Dir N and refresh chips within live content_w."""
    from folio.widgets import TopBar

    ws = tmp_path / "resize_topbar_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    app.fs_watch_enabled = False
    async with app.run_test(size=(140, 34), notifications=False) as pilot:
        await pilot.pause()
        tb = app.query_one("#top-bar", TopBar)

        # Shrink 140 -> 96: both chips must stay inside live 94-cell content width
        await pilot.resize_terminal(96, 34)
        await pilot.pause(0.1)
        plain_96 = tb.render().plain
        cw_96 = tb.content_size.width or 94
        assert cell_len(plain_96) <= cw_96, f"TopBar overflowed after 140->96 resize: {cell_len(plain_96)} > {cw_96}"
        assert "+Dir N" in plain_96 and "↻ r" in plain_96
        assert len(tb._action_spans) == 2
        for x0, x1, _act in tb._action_spans:
            assert 0 <= x0 < x1 <= cw_96, f"Chip span {(x0, x1)} outside live content_w={cw_96} after shrink"

        # Grow 96 -> 140: chips must move right toward live 138-cell content width
        await pilot.resize_terminal(140, 34)
        await pilot.pause(0.1)
        plain_140 = tb.render().plain
        cw_140 = tb.content_size.width or 138
        assert cell_len(plain_140) <= cw_140
        assert len(tb._action_spans) == 2
        last_x1 = max(x1 for _, x1, _ in tb._action_spans)
        assert last_x1 > 100, f"Chips stranded at stale offset after 96->140 grow: spans={tb._action_spans}"


@pytest.mark.asyncio
async def test_r_ref_004_modal_suppression_preserves_baseline_for_post_modal_sync(tmp_path: Path) -> None:
    """F-13: External change arriving while ModalScreen is open must not be absorbed into baseline."""
    from folio.app import FsWatchChangeMessage
    from folio.fs_watch import capture_many_snapshots
    from folio.op_modals import HelpModal

    ws = tmp_path / "modal_lost_update_ws"
    (ws / "alpha").mkdir(parents=True)

    app = _make_app(tmp_path, ws, explore=True)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await _wait_for_watch(app, pilot)
        assert norm_key(str(ws)) in app._fs_watch_snapshots

        app.push_screen(HelpModal())
        await pilot.pause()
        assert isinstance(app.screen, ModalScreen)

        # Create folder externally while modal is open and deliver realistic in-flight watch message
        (ws / "arrived_during_modal").mkdir()
        new_snaps = capture_many_snapshots([str(ws)])
        app.on_fs_watch_change_message(
            FsWatchChangeMessage(
                generation=app._fs_watch_generation,
                reason="timer",
                snapshots=new_snaps,
                changed_dirs=(str(ws),),
            )
        )
        await pilot.pause()
        assert "arrived_during_modal" not in [f.name for f in app.explorer_center_listing.folders]

        # Close modal -> next normal timer poll must STILL detect `arrived_during_modal`
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ModalScreen)

        app.fs_watch_enabled = True
        app._dispatch_fs_watch_poll(reason="timer")
        appeared = await _wait_until(
            lambda: "arrived_during_modal" in [f.name for f in app.explorer_center_listing.folders],
            pilot,
            timeout=2.0,
        )
        assert appeared, (
            f"External folder created during ModalScreen was lost after modal closed; "
            f"folders={[f.name for f in app.explorer_center_listing.folders]}"
        )


@pytest.mark.asyncio
async def test_r_ref_004_scan_single_dir_metadata_caps_entries_and_rejects_symlink_dir(tmp_path: Path) -> None:
    """F-15: _scan_single_dir_metadata rejects symlink dirs and aborts safely above watch entry cap."""
    from folio.fs_watch import DEFAULT_WATCH_MAX_ENTRIES

    ws = tmp_path / "single_dir_guard_ws"
    real_dir = ws / "real_dir"
    real_dir.mkdir(parents=True)
    (real_dir / "ok.txt").write_text("hi", encoding="utf-8")

    link_dir = ws / "link_dir"
    os.symlink(str(real_dir), str(link_dir))

    big_dir = ws / "big_dir"
    big_dir.mkdir()
    for i in range(DEFAULT_WATCH_MAX_ENTRIES + 50):
        (big_dir / f"f_{i:04d}.txt").touch()

    app = _make_app(tmp_path, ws, explore=False)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app._scan_single_dir_metadata(str(real_dir)) is not None
        assert app._scan_single_dir_metadata(str(link_dir)) is None, (
            "_scan_single_dir_metadata must not follow a symlinked target directory"
        )
        assert app._scan_single_dir_metadata(str(big_dir)) is None, (
            "_scan_single_dir_metadata must abort cleanly when directory exceeds DEFAULT_WATCH_MAX_ENTRIES"
        )


@pytest.mark.asyncio
async def test_on_scan_message_after_unmount_and_dom_teardown_never_raises_no_matches(
    tmp_path: Path,
) -> None:
    """Regression: queued ScanMessage delivered during app shutdown must not crash with NoMatches('#tree')."""
    from folio.app import ScanMessage
    from folio.scanner import DirectoryMetadata, ScanFinished, ScanUpdate

    ws = tmp_path / "scan_teardown_ws"
    ws.mkdir()
    (ws / "sample.txt").write_text("ok", encoding="utf-8")

    app = _make_app(tmp_path, ws, explore=False)
    app.fs_watch_enabled = False
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        gen_before = app.scan_generation
        meta = DirectoryMetadata(
            path=str(ws),
            entries=(),
            direct_files=1,
            direct_bytes=2,
            direct_buckets=(),
            discovered_directories=1,
            scanned_directories=1,
            issues=0,
            scanned_at=0.0,
        )
        # Simulate #tree already removed during shutdown while generation still matches
        await app.query_one("#tree").remove()
        await pilot.pause()
        app.on_scan_message(ScanMessage(ScanUpdate(generation=gen_before, event=meta)))
        app.on_scan_message(
            ScanMessage(
                ScanUpdate(
                    generation=gen_before,
                    event=ScanFinished(
                        path=str(ws),
                        discovered_directories=1,
                        scanned_directories=1,
                        issues=0,
                        finished_at=0.0,
                        cancelled=True,
                    ),
                )
            )
        )
        # Verify on_unmount also bumps scan_generation to discard stale in-flight messages
        app.on_unmount()
        assert app.scan_generation > gen_before


@pytest.mark.asyncio
async def test_r_dir_001_explorer_create_folder_skips_unrelated_pane_b_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-17: Explorer Pane A folder create must not refresh unrelated or remote Pane B."""
    ws = tmp_path / "pane_a_no_unrelated_b_ws"
    dir_a = ws / "dir_a"
    dir_b = ws / "dir_b"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)

    app = _make_app(tmp_path, dir_a, explore=True)
    app.fs_watch_enabled = False
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await pilot.pause()
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(dir_b))
        await pilot.pause()
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()

        pane_b_calls: list[str] = []
        orig_refresh = app.pane_b_refresh

        def _spy_pane_b(*args: Any, **kwargs: Any) -> Any:
            pane_b_calls.append(app.pane_b_dir)
            return orig_refresh(*args, **kwargs)

        monkeypatch.setattr(app, "pane_b_refresh", _spy_pane_b)

        await pilot.press("N")
        await pilot.pause()
        await _submit_name_prompt(app, pilot, "only_in_a")

        assert (dir_a / "only_in_a").is_dir()
        assert pane_b_calls == [], (
            f"Explorer Pane A create in dir_a must not refresh unrelated Pane B (dir_b); got {pane_b_calls}"
        )
