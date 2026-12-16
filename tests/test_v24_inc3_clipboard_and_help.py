"""Independent blind core test suite for folio v2.4 increment 3 (Group `core`).

Covers R-CLP-001 through R-CLP-007 and R-HLP-001 through R-HLP-002 against
`.dev-flow-v2.4/inc-3/` (`01-requirements.md`, `interfaces.md`, `graph.md`,
`03-rulings.md`) without reading the `inc-3` implementation.

All operator state (home directory, bookmarks, OS clipboard, environment,
entry-point discovery) is isolated by an autouse fixture. New `inc-3` symbols
are resolved inside test bodies via `getattr(...)` so pytest collects every
test cleanly on base commit `7963655` without collection-time ImportError.
"""
from __future__ import annotations

import asyncio
import importlib.metadata
import os
import shlex
import shutil
import signal
import threading
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Input, Static

import folio.actions as actions_mod
import folio.app as app_mod
import folio.explorer_widgets as explorer_widgets_mod
import folio.fileops as fileops_mod
import folio.op_modals as op_modals_mod
import folio.widgets as widgets_mod
from folio.actions import ActionResult
from folio.app import FolioApp, FolioCommands
from folio.explorer import DirListing, FileItem, FindHit, FolderItem
from folio.fileops import OperationOutcome
from folio.models import Entry, norm_key
from folio.op_modals import KEYMAP_SECTIONS, HelpModal, OperationReviewModal
from folio.plugins import PLUGIN_DISABLE_ENV, PLUGIN_ENTRY_POINT_GROUP
from folio.search import ContentHit, MatchExcerpt
from folio.widgets import (
    DossierInspector,
    FolioTree,
    KeyLegendBar,
    QuickDock,
    SecondaryFolderPane,
    TopBar,
)
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane


# ---------------------------------------------------------------------------
# Operator State Isolation (Role Card Rule 4 — never touch real state)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _isolate_operator_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, Any]:
    """Isolate every test from real OS clipboard, home dir, env flags, and plugins."""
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

    for mod in (app_mod, actions_mod, op_modals_mod):
        if hasattr(mod, "copy_text_to_clipboard"):
            monkeypatch.setattr(mod, "copy_text_to_clipboard", _safe_copy)

    orig_ep = importlib.metadata.entry_points

    def _isolated_entry_points(*args: Any, **kwargs: Any) -> Any:
        if kwargs.get("group") == PLUGIN_ENTRY_POINT_GROUP:
            return ()
        return orig_ep(*args, **kwargs)

    monkeypatch.setattr(importlib.metadata, "entry_points", _isolated_entry_points)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


# ---------------------------------------------------------------------------
# Reusable Workspace & Pilot Helpers
# ---------------------------------------------------------------------------


class _NonModalSecondaryScreen(Screen[None]):
    """Minimal non-modal secondary Screen (e.g., plugin screen) for stack tests."""

    def compose(self) -> ComposeResult:
        yield Static("Secondary screen active", id="secondary-label")


def _build_workspace(tmp_path: Path) -> dict[str, Path]:
    ws = tmp_path / "workspace"
    dest1 = ws / "dest1"
    dest2 = ws / "dest2"
    parent_dir = ws / "parent_dir"
    child_dir = parent_dir / "child_dir"
    dest_b = tmp_path / "pane_b_target"

    for d in (ws, dest1, dest2, child_dir, dest_b):
        d.mkdir(parents=True, exist_ok=True)

    alpha = ws / "alpha.txt"
    beta = ws / "beta.txt"
    gamma = ws / "gamma.txt"
    nested = dest1 / "nested.txt"
    b_existing = dest_b / "pane_b_note.txt"

    alpha.write_text("alpha-payload-12345\n", encoding="utf-8")
    beta.write_text("beta-payload-67890\n", encoding="utf-8")
    gamma.write_text("gamma-payload-abcde\n", encoding="utf-8")
    nested.write_text("nested-inside-dest1\n", encoding="utf-8")
    b_existing.write_text("pane-b-existing\n", encoding="utf-8")

    return {
        "ws": ws,
        "alpha": alpha,
        "beta": beta,
        "gamma": gamma,
        "dest1": dest1,
        "dest2": dest2,
        "nested": nested,
        "parent_dir": parent_dir,
        "child_dir": child_dir,
        "dest_b": dest_b,
        "b_existing": b_existing,
    }


def _make_app(
    tmp_path: Path,
    initial_path: Path | None = None,
    *,
    empty: bool = False,
    explore: bool = False,
) -> FolioApp:
    return FolioApp(
        initial_path=initial_path,
        empty=empty,
        explore=explore,
        bookmarks_path=tmp_path / "bookmarks.json",
        no_plugins=True,
        fs_watch_enabled=False,
    )


async def _wait_scan(app: FolioApp, pilot: Any) -> None:
    await pilot.pause()
    await app.workers.wait_for_complete()
    await pilot.pause()


async def _wait_paste_done(app: FolioApp, pilot: Any, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        await app.workers.wait_for_complete()
        await pilot.pause()
        if not getattr(app, "_paste_in_flight", False):
            return
        await asyncio.sleep(0.02)
    await pilot.pause()


async def _wait_for_file(path: Path, pilot: Any, timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return True
        await asyncio.sleep(0.025)
        await pilot.pause()
    return path.exists()


async def _wait_for_pid_file(path: Path, pilot: Any, timeout: float = 4.0) -> int | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            raw = path.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                return int(raw)
        await asyncio.sleep(0.025)
        await pilot.pause()
    return None


async def _wait_for_threading_event(ev: threading.Event, pilot: Any, timeout: float = 4.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if ev.is_set():
            return True
        await asyncio.sleep(0.02)
        await pilot.pause()
    return ev.is_set()


def _kill_pid_quietly(pid: int | None) -> None:
    if pid is None:
        return
    try:
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
    except OSError:
        pass


async def _focus_explorer_right(
    app: FolioApp,
    pilot: Any,
    *,
    expect_files: bool = True,
    timeout: float = 4.0,
) -> ExplorerFilesFinderPane:
    """Wait for Explorer right listing and settle focus onto #explorer-right deterministically."""
    deadline = time.monotonic() + timeout
    if expect_files:
        while not app.explorer_right_listing.files and time.monotonic() < deadline:
            await asyncio.sleep(0.02)
            await pilot.pause()
        assert app.explorer_right_listing.files, "Explorer right pane listing did not load files"
    right_pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
    for _ in range(4):
        right_pane.focus()
        await pilot.pause()
        if right_pane.has_focus:
            break
    assert right_pane.has_focus, f"Expected #explorer-right focus, got {app.focused!r}"
    return right_pane


async def _select_tree_name(app: FolioApp, pilot: Any, name: str) -> Entry:
    tree = app.query_one("#tree", FolioTree)
    for idx, (entry, _depth, _sib) in enumerate(tree.rows):
        if entry.name == name:
            tree.cursor = idx
            tree.refresh()
            app.on_selection_changed()
            await pilot.pause()
            return entry
    raise AssertionError(
        f"Entry {name!r} not found in tree rows: {[e.name for e, _, _ in tree.rows]}"
    )


async def _select_tree_path(app: FolioApp, pilot: Any, target: Path) -> Entry:
    tree = app.query_one("#tree", FolioTree)
    want = norm_key(str(target))
    for idx, (entry, _depth, _sib) in enumerate(tree.rows):
        if norm_key(entry.path) == want:
            tree.cursor = idx
            tree.refresh()
            app.on_selection_changed()
            await pilot.pause()
            return entry
    raise AssertionError(
        f"Path {target} not found in tree rows: {[e.path for e, _, _ in tree.rows]}"
    )


def _require_clipboard_attr(app: FolioApp) -> tuple[str, tuple[str, ...]] | None:
    assert hasattr(app, "_file_clipboard"), "FolioApp missing _file_clipboard attribute"
    return getattr(app, "_file_clipboard")


def _norm_clip(clip: tuple[str, tuple[str, ...]] | None) -> tuple[str, tuple[str, ...]] | None:
    if clip is None:
        return None
    mode, paths = clip
    return (mode, tuple(norm_key(p) for p in paths))


def _binding_action_pairs(bindings: Any) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for b in bindings:
        if isinstance(b, Binding):
            for k in b.key.split(","):
                out.append((k.strip(), b.action))
        elif isinstance(b, tuple) and len(b) >= 2:
            for k in str(b[0]).split(","):
                out.append((k.strip(), str(b[1])))
    return out


def _render_plain(rendered: Any) -> str:
    return rendered.plain if hasattr(rendered, "plain") else str(rendered)


def _inspector_render(app: FolioApp) -> str:
    body = app.query_one("#inspector-body", Static)
    return _render_plain(body.render())


def _keymap_action_map() -> dict[str, tuple[str, str]]:
    mapping: dict[str, tuple[str, str]] = {}
    for _title, _role, rows in KEYMAP_SECTIONS:
        for key_lbl, desc, action_name in rows:
            mapping[action_name] = (key_lbl, desc)
    return mapping


def _find_palette_item(
    items: list[tuple[str, str, Any]],
    *needles: str,
) -> tuple[str, str, Any] | None:
    for title, help_text, cb in items:
        low = title.lower()
        if all(n.lower() in low for n in needles):
            return (title, help_text, cb)
    return None


# ===========================================================================
# R-CLP-001: Non-blocking clipboard staging for Copy and Cut with dual bindings
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_001_c_stages_copy_no_modal(tmp_path: Path) -> None:
    """R-CLP-001: pressing `c` on a highlighted file stages COPY without pushing a modal."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert _require_clipboard_attr(app) is None
        gen0 = getattr(app, "_clipboard_generation", None)
        assert isinstance(gen0, int), "FolioApp missing int _clipboard_generation"

        await _select_tree_name(app, pilot, "alpha.txt")
        prev_events = len(app.event_log.entries)

        await pilot.press("c")
        await pilot.pause()

        assert len(app.screen_stack) == 1, "c must NOT push OperationReviewModal"
        assert not isinstance(app.screen, OperationReviewModal)
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["alpha"])),),
        )
        assert getattr(app, "_clipboard_generation") > gen0
        assert len(app.event_log.entries) > prev_events
        last_sev, last_msg = app.event_log.entries[-1][1], app.event_log.entries[-1][2]
        assert last_sev == "information"
        assert "\n" not in last_msg and "copy" in last_msg.lower()


@pytest.mark.asyncio
async def test_r_clp_001_ctrl_c_stages_copy_no_modal(tmp_path: Path) -> None:
    """R-CLP-001: pressing `ctrl+c` on a highlighted file stages COPY without quitting or pushing a modal."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "beta.txt")

        await pilot.press("ctrl+c")
        await pilot.pause()

        assert app.is_running is True
        assert len(app.screen_stack) == 1
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["beta"])),),
        )


@pytest.mark.asyncio
async def test_r_clp_001_m_stages_cut_no_modal(tmp_path: Path) -> None:
    """R-CLP-001: pressing `m` (and `action_move_op` alias) stages CUT without pushing a modal."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert callable(getattr(app, "action_cut_op", None)), "FolioApp missing action_cut_op"
        await _select_tree_name(app, pilot, "alpha.txt")
        prev_events = len(app.event_log.entries)

        await pilot.press("m")
        await pilot.pause()

        assert len(app.screen_stack) == 1, "m must NOT push OperationReviewModal"
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "CUT",
            (norm_key(str(f["alpha"])),),
        )
        assert len(app.event_log.entries) > prev_events
        last_msg = app.event_log.entries[-1][2]
        assert "\n" not in last_msg and ("cut" in last_msg.lower() or "move" in last_msg.lower())

        # Backward-compatible action_move_op alias delegates to action_cut_op without modal
        await _select_tree_name(app, pilot, "beta.txt")
        app.action_move_op()
        await pilot.pause()
        assert len(app.screen_stack) == 1
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "CUT",
            (norm_key(str(f["beta"])),),
        )


@pytest.mark.asyncio
async def test_r_clp_001_ctrl_x_stages_cut_no_modal(tmp_path: Path) -> None:
    """R-CLP-001: pressing `ctrl+x` on a highlighted file stages CUT without pushing a modal."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "beta.txt")

        await pilot.press("ctrl+x")
        await pilot.pause()

        assert len(app.screen_stack) == 1
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "CUT",
            (norm_key(str(f["beta"])),),
        )


@pytest.mark.asyncio
async def test_r_clp_001_marked_queue_priority_and_dedup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-001: marked queue takes priority over cursor item and deduplicates equivalent paths."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("space")
        await _select_tree_name(app, pilot, "beta.txt")
        await pilot.press("space")
        await _select_tree_name(app, pilot, "gamma.txt")
        assert app.marked.count == 2

        await pilot.press("c")
        await pilot.pause()

        clip = _norm_clip(_require_clipboard_attr(app))
        assert clip is not None
        assert clip[0] == "COPY"
        assert set(clip[1]) == {norm_key(str(f["alpha"])), norm_key(str(f["beta"]))}
        assert norm_key(str(f["gamma"])) not in clip[1]

        # Explicit deduplication guard in _collect_transfer_sources on duplicate normalized paths
        collect_fn = getattr(app, "_collect_transfer_sources", None)
        assert callable(collect_fn), "FolioApp missing _collect_transfer_sources"
        dup_path = str(f["ws"] / "." / "alpha.txt")
        monkeypatch.setattr(
            app.marked,
            "sorted_paths",
            lambda: [str(f["alpha"]), dup_path, str(f["beta"])],
        )
        deduped = collect_fn()
        assert len(deduped) == 2
        assert [norm_key(p) for p in deduped] == [
            norm_key(str(f["alpha"])),
            norm_key(str(f["beta"])),
        ]


@pytest.mark.asyncio
async def test_r_clp_001_locked_explorer_subfolder_never_stages_parent(tmp_path: Path) -> None:
    """R-CLP-001: locked or offline Explorer subfolder returns empty sources and never stages parent explorer_dir."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        collect_fn = getattr(app, "_collect_transfer_sources", None)
        assert callable(collect_fn), "FolioApp missing _collect_transfer_sources"

        for bad_access in ("denied", "offline"):
            locked_path = str(f["ws"] / f"locked_{bad_access}")
            app.explorer_center_listing = DirListing(
                path=str(f["ws"]),
                folders=(
                    FolderItem(
                        name=f"locked_{bad_access}",
                        path=locked_path,
                        access=bad_access,  # type: ignore[arg-type]
                    ),
                ),
                files=(),
            )
            app.explorer_folder_cursor = 0
            app.query_one("#explorer-center", MillerCurrentPane).focus()
            await pilot.pause()

            assert collect_fn() == (), (
                f"Locked/offline Explorer subfolder ({bad_access}) must NOT fall through to explorer_dir"
            )
            prev_events = len(app.event_log.entries)
            await pilot.press("c")
            await pilot.pause()
            assert _require_clipboard_attr(app) is None
            assert len(app.screen_stack) == 1
            assert len(app.event_log.entries) > prev_events
            assert app.event_log.entries[-1][1] == "warning"

        # F-10(1): #explorer-right focused on empty/locked listing must return () and never stage explorer_dir or center sub
        app.explorer_right_listing = DirListing(path=str(f["ws"] / "locked_denied"), folders=(), files=(), error="Access denied")
        app.explorer_right_cursor = 0
        await _focus_explorer_right(app, pilot, expect_files=False)
        assert collect_fn() == (), "#explorer-right empty/denied listing must NOT fall through to explorer_dir"

        # F-10(2): Explorer Finder or Content drawer active with 0 hits must return () (never hidden center sub or parent)
        app.explorer_center_listing = DirListing(
            path=str(f["ws"]),
            folders=(FolderItem(name="dest1", path=str(f["dest1"]), access="ok"),),
            files=(),
        )
        app.explorer_folder_cursor = 0
        app.explorer_finder_active = True
        app.explorer_find_hits = ()
        app.explorer_right_cursor = 0
        await pilot.pause()
        assert collect_fn() == (), "Empty Finder drawer must NOT fall through to hidden center subfolder or explorer_dir"

        app.explorer_finder_active = False
        app.explorer_content_active = True
        app.explorer_content_hits = ()
        await pilot.pause()
        assert collect_fn() == (), "Empty Content drawer must NOT fall through to hidden center subfolder or explorer_dir"
        app.explorer_content_active = False

    # F-10(3): Workbench denied/offline folder entry must NOT be staged
    wb_app = _make_app(tmp_path, f["ws"])
    async with wb_app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(wb_app, pilot)
        await _select_tree_name(wb_app, pilot, "dest1")
        cur = wb_app.selected_entry()
        assert cur is not None
        for bad_state in ("denied", "offline"):
            cur.state = bad_state
            assert wb_app._collect_transfer_sources() == (), (
                f"Workbench {bad_state} entry must NOT be staged into clipboard"
            )
            cur.state = "fresh"

    # F-11(1): Hostile ANSI CSI/OSC filename is CWE-150 sanitized in event log on stage
    hostile_name = "bad\x1b[31mred\x1b]0;pwn\x07.txt"
    try:
        hostile_file = f["ws"] / hostile_name
        hostile_file.write_text("ansi test\n", encoding="utf-8")
    except OSError:
        hostile_file = None
    if hostile_file is not None and hostile_file.exists():
        san_app = _make_app(tmp_path, f["ws"])
        async with san_app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_scan(san_app, pilot)
            await _select_tree_name(san_app, pilot, hostile_name)
            await pilot.press("c")
            await pilot.pause()
            last_msg = san_app.event_log.entries[-1][2]
            assert "\x1b" not in last_msg and "\x07" not in last_msg, f"Raw escape leaked to log: {last_msg!r}"


@pytest.mark.asyncio
async def test_r_clp_001_empty_or_root_selection_warns_without_clobbering(tmp_path: Path) -> None:
    """R-CLP-001: active Workbench root or empty workspace warns without clobbering existing clipboard."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()

        staged_before = _norm_clip(_require_clipboard_attr(app))
        gen_before = getattr(app, "_clipboard_generation")
        assert staged_before == ("COPY", (norm_key(str(f["alpha"])),))

        # Highlight active Workbench root (row 0) and attempt Cut and Copy
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = 0
        tree.refresh()
        app.on_selection_changed()
        await pilot.pause()
        assert app.selected_entry() is not None and app._is_active_workbench_root(app.selected_entry())

        prev_events = len(app.event_log.entries)
        await pilot.press("m")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before
        assert getattr(app, "_clipboard_generation") == gen_before
        assert len(app.screen_stack) == 1
        assert len(app.event_log.entries) > prev_events
        assert app.event_log.entries[-1][1] == "warning"

        await pilot.press("c")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before
        assert getattr(app, "_clipboard_generation") == gen_before

    # Empty workspace (no root open)
    app_empty = _make_app(tmp_path, empty=True)
    async with app_empty.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        prev_events = len(app_empty.event_log.entries)
        await pilot.press("c")
        await pilot.pause()
        assert _require_clipboard_attr(app_empty) is None
        assert len(app_empty.screen_stack) == 1
        assert len(app_empty.event_log.entries) > prev_events
        assert app_empty.event_log.entries[-1][1] == "warning"


# ===========================================================================
# R-CLP-002: Input, Bash drawer, navigation rail, and modal key isolation
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_002_filter_input_ctrl_c_x_v_preserved(tmp_path: Path) -> None:
    """R-CLP-002: `#filter-input` preserves text editing on c/m/v and ctrl+c/ctrl+x/ctrl+v without altering file clipboard."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        staged_before = _norm_clip(_require_clipboard_attr(app))
        gen_before = getattr(app, "_clipboard_generation")
        assert staged_before == ("COPY", (norm_key(str(f["alpha"])),))

        # Focus #filter-input and verify _clipboard_shortcut_blocked() is True
        await pilot.press("slash")
        await pilot.pause()
        filt = app.query_one("#filter-input", Input)
        assert app.focused is filt
        blocked_fn = getattr(app, "_clipboard_shortcut_blocked", None)
        assert callable(blocked_fn), "FolioApp missing _clipboard_shortcut_blocked"
        assert blocked_fn() is True

        # Typing c, m, v enters characters into #filter-input and does NOT mutate clipboard or paste files
        await pilot.press("c", "m", "v")
        await pilot.pause()
        assert filt.value == "cmv"
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before
        assert getattr(app, "_clipboard_generation") == gen_before

        # Pressing ctrl+c, ctrl+x, ctrl+v with text selected performs real Input text editing while file clipboard stays untouched
        filt.select_all()
        await pilot.pause()
        await pilot.press("ctrl+c")
        await pilot.pause()
        assert app.clipboard == "cmv"
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before

        await pilot.press("ctrl+x")
        await pilot.pause()
        assert filt.value == ""
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before

        await pilot.press("ctrl+v")
        await _wait_paste_done(app, pilot)
        assert filt.value == "cmv"
        assert _norm_clip(_require_clipboard_attr(app)) == staged_before
        assert getattr(app, "_clipboard_generation") == gen_before
        assert len(app.screen_stack) == 1
        assert not (f["dest1"] / "alpha.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_002_bash_input_ctrl_c_cancels_command(tmp_path: Path) -> None:
    """R-CLP-002: `#bash-input` `ctrl+c` cancels a running Bash command without staging file clipboard."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    pid_file = tmp_path / "bash_open_sleep.pid"
    child_pid: int | None = None

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            assert _require_clipboard_attr(app) is None
            assert callable(getattr(app, "_clipboard_shortcut_blocked", None))

            await pilot.press("grave_accent")
            await pilot.pause()
            assert app.bash_drawer_open is True
            inp = app.query_one("#bash-input", Input)
            assert app.focused is inp

            inp.value = f"echo $$ > {shlex.quote(str(pid_file))} && exec sleep 15"
            await pilot.press("enter")
            child_pid = await _wait_for_pid_file(pid_file, pilot, timeout=4.0)
            assert child_pid is not None, "Bash sleep process did not start"
            assert app.bash_running is True
            assert app._clipboard_shortcut_blocked() is True

            await pilot.press("ctrl+c")
            await pilot.pause()
            await pilot.pause()

            assert app.is_running is True
            assert app.bash_running is False
            assert _require_clipboard_attr(app) is None
    finally:
        app.bash_runner.cancel()
        _kill_pid_quietly(child_pid)


@pytest.mark.asyncio
async def test_r_clp_002_bash_running_closed_drawer_suppresses_and_ctrl_c_cancels(tmp_path: Path) -> None:
    """R-CLP-002: while `bash_running` is True after closing Bash drawer, clipboard keys are suppressed and `ctrl+c` cancels Bash."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    pid_file = tmp_path / "bash_closed_sleep.pid"
    child_pid: int | None = None

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")

            await pilot.press("grave_accent")
            await pilot.pause()
            inp = app.query_one("#bash-input", Input)
            inp.value = f"echo $$ > {shlex.quote(str(pid_file))} && exec sleep 15"
            await pilot.press("enter")

            child_pid = await _wait_for_pid_file(pid_file, pilot, timeout=4.0)
            assert child_pid is not None, "Bash sleep process did not start"
            assert app.bash_running is True

            # Close Bash drawer via Esc while command continues running in background
            await pilot.press("escape")
            await pilot.pause()
            assert app.bash_drawer_open is False
            assert app.bash_running is True
            app.query_one("#tree", FolioTree).focus()
            await pilot.pause()

            blocked_fn = getattr(app, "_clipboard_shortcut_blocked", None)
            assert callable(blocked_fn) and blocked_fn() is True

            # Raw clipboard keys must all be suppressed while bash_running is True
            for key in ("c", "m", "ctrl+x", "v", "ctrl+v"):
                await pilot.press(key)
                await pilot.pause()
                assert _require_clipboard_attr(app) is None, f"Key {key!r} must be suppressed while bash_running"
                assert len(app.screen_stack) == 1

            # ctrl+c with closed drawer must cancel the running Bash command and NOT stage clipboard
            await pilot.press("ctrl+c")
            await pilot.pause()
            await pilot.pause()

            assert app.is_running is True
            assert app.bash_running is False, "ctrl+c must cancel running Bash even when drawer is closed"
            assert _require_clipboard_attr(app) is None
    finally:
        app.bash_runner.cancel()
        _kill_pid_quietly(child_pid)


@pytest.mark.asyncio
async def test_r_clp_002_bash_drawer_focus_suppresses_clipboard(tmp_path: Path) -> None:
    """R-CLP-002: idle Bash drawer focus (`#bash-input` and `#bash-log`) suppresses all clipboard shortcuts."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        is_bash_fn = getattr(app, "_is_bash_focused", None)
        blocked_fn = getattr(app, "_clipboard_shortcut_blocked", None)
        assert callable(is_bash_fn), "FolioApp missing _is_bash_focused"
        assert callable(blocked_fn), "FolioApp missing _clipboard_shortcut_blocked"
        assert is_bash_fn() is False

        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert app.bash_running is False

        # Focus #bash-input
        app.query_one("#bash-input").focus()
        await pilot.pause()
        assert is_bash_fn() is True
        assert blocked_fn() is True
        for key in ("c", "m", "v", "ctrl+c", "ctrl+x", "ctrl+v"):
            await pilot.press(key)
            await pilot.pause()
            assert _require_clipboard_attr(app) is None

        # Focus #bash-log
        bash_log = app.query_one("#bash-log")
        bash_log.focus()
        await pilot.pause()
        assert app.focused is bash_log
        assert is_bash_fn() is True
        assert blocked_fn() is True
        for key in ("c", "m", "v", "ctrl+c", "ctrl+x", "ctrl+v"):
            await pilot.press(key)
            await pilot.pause()
            assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_002_dock_and_places_rail_suppress_clipboard(tmp_path: Path) -> None:
    """R-CLP-002: `#dock` focus and active Explorer Places rail focus suppress raw clipboard shortcuts."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    app.bookmarks.pin(str(f["ws"]))

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        blocked_fn = getattr(app, "_clipboard_shortcut_blocked", None)
        assert callable(blocked_fn), "FolioApp missing _clipboard_shortcut_blocked"

        # 1. Focus #dock in Workbench
        dock = app.query_one("#dock", QuickDock)
        dock.focus()
        await pilot.pause()
        assert app.focused is dock
        assert blocked_fn() is True
        for key in ("c", "ctrl+c", "m", "ctrl+x", "v", "ctrl+v"):
            await pilot.press(key)
            await pilot.pause()
            assert _require_clipboard_attr(app) is None

        # 2. Switch to Explorer, toggle Places rail (J), focus #explorer-parent
        app.query_one("#tree", FolioTree).focus()
        await pilot.press("f")
        await pilot.pause()
        await pilot.press("J")
        await pilot.pause()
        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        parent_pane.focus()
        await pilot.pause()
        assert app.explorer_is_places_rail_active() is True
        assert app.focused is parent_pane
        assert blocked_fn() is True
        for key in ("c", "ctrl+c", "m", "ctrl+x", "v", "ctrl+v"):
            await pilot.press(key)
            await pilot.pause()
            assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_002_modal_and_secondary_screen_suppress_clipboard(tmp_path: Path) -> None:
    """R-CLP-002: both `ModalScreen` and pushed non-modal secondary `Screen` suppress clipboard actions."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        blocked_fn = getattr(app, "_clipboard_shortcut_blocked", None)
        cut_fn = getattr(app, "action_cut_op", None)
        paste_fn = getattr(app, "action_paste_op", None)
        assert callable(blocked_fn) and callable(cut_fn) and callable(paste_fn)

        # 1. ModalScreen (HelpModal)
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, ModalScreen)
        assert blocked_fn() is True
        app.action_copy_op()
        cut_fn()
        paste_fn()
        await pilot.pause()
        assert _require_clipboard_attr(app) is None
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 1

        # 2. Non-modal secondary Screen (len(screen_stack) > 1, not ModalScreen)
        app.push_screen(_NonModalSecondaryScreen())
        await pilot.pause()
        assert len(app.screen_stack) == 2
        assert not isinstance(app.screen, ModalScreen)
        assert blocked_fn() is True
        assert blocked_fn(allow_input_focus=True) is True
        app.action_copy_op()
        cut_fn()
        paste_fn()
        await pilot.pause()
        assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_002_palette_explicit_invocation_from_input_allowed(tmp_path: Path) -> None:
    """R-CLP-002: explicit Command Palette clipboard commands (`allow_input_focus=True`) work while `#filter-input` has focus."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")

        # Focus #filter-input
        await pilot.press("slash")
        await pilot.pause()
        filt = app.query_one("#filter-input", Input)
        assert app.focused is filt
        assert app._clipboard_shortcut_blocked() is True
        assert app._clipboard_shortcut_blocked(allow_input_focus=True) is False

        items = FolioCommands(app.screen)._items()
        copy_item = _find_palette_item(items, "copy", "ctrl+c")
        cut_item = _find_palette_item(items, "cut", "ctrl+x")
        paste_item = _find_palette_item(items, "paste", "ctrl+v")
        assert copy_item is not None, "FolioCommands missing Copy (c / Ctrl+C)"
        assert cut_item is not None, "FolioCommands missing Cut (m / Ctrl+X)"
        assert paste_item is not None, "FolioCommands missing Paste (v / Ctrl+V)"

        # Explicit palette Copy from focused #filter-input succeeds
        copy_item[2]()
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["alpha"])),),
        )

        # Explicit palette Cut from focused #filter-input switches to CUT
        cut_item[2]()
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "CUT",
            (norm_key(str(f["alpha"])),),
        )

        # Switch staged mode back to COPY, target dest1, keep #filter-input focused, invoke palette Paste
        copy_item[2]()
        await _select_tree_name(app, pilot, "dest1")
        filt.focus()
        await pilot.pause()
        assert app.focused is filt

        paste_item[2]()
        await _wait_paste_done(app, pilot)
        assert (f["dest1"] / "alpha.txt").read_text(encoding="utf-8") == f["alpha"].read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_r_clp_002_normal_tree_focus_restores_clipboard(tmp_path: Path) -> None:
    """R-CLP-002: returning focus from `#filter-input` to `#tree` via `Esc` restores normal `c` and `v` clipboard shortcuts."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")

        # Enter #filter-input -> blocked
        await pilot.press("slash")
        await pilot.pause()
        assert app._clipboard_shortcut_blocked() is True

        # Exit #filter-input via Esc -> #tree focused -> clipboard restored
        await pilot.press("escape")
        await pilot.pause()
        assert app.focused is app.query_one("#tree", FolioTree)
        assert app._clipboard_shortcut_blocked() is False

        await pilot.press("c")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["alpha"])),),
        )

        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert (f["dest2"] / "alpha.txt").read_text(encoding="utf-8") == f["alpha"].read_text(encoding="utf-8")


# ===========================================================================
# R-CLP-003: Active folder paste destination resolution across panes
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_003_workbench_highlighted_folder(tmp_path: Path) -> None:
    """R-CLP-003: in Workbench with a folder highlighted in `#tree`, `_active_paste_destination()` returns that folder."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        await _select_tree_name(app, pilot, "dest1")
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))


@pytest.mark.asyncio
async def test_r_clp_003_workbench_highlighted_file_parent(tmp_path: Path) -> None:
    """R-CLP-003: in Workbench with an expanded nested file highlighted, `_active_paste_destination()` returns its parent dir."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        await _select_tree_name(app, pilot, "dest1")
        await pilot.press("right")
        await pilot.pause()
        await _select_tree_name(app, pilot, "nested.txt")
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))


@pytest.mark.asyncio
async def test_r_clp_003_workbench_root_and_empty_path_safe_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-003: Workbench root, None selection, and empty/invalid `cur.path` fall back to `root.path` and never return CWD `'.'`."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        # 1. Highlighted root
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = 0
        tree.refresh()
        app.on_selection_changed()
        await pilot.pause()
        assert norm_key(dest_fn()) == norm_key(str(f["ws"]))

        # 2. selected_entry() returns None
        monkeypatch.setattr(app, "selected_entry", lambda: None)
        assert norm_key(dest_fn()) == norm_key(str(f["ws"]))

        # 3. Empty, whitespace-only, or NUL cur.path NEVER becomes "." or process CWD
        for bad_path in ("", "   ", "bad\x00path"):
            bad_entry = Entry(uid="bad", name="bad", kind="file", path=bad_path, filetype="TXT")
            monkeypatch.setattr(app, "selected_entry", lambda _e=bad_entry: _e)
            resolved = dest_fn()
            assert resolved != "."
            assert norm_key(resolved) == norm_key(str(f["ws"]))

    # 4. Empty app (root is None) returns "" and never "."
    app_empty = _make_app(tmp_path, empty=True)
    async with app_empty.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dest_fn = getattr(app_empty, "_active_paste_destination", None)
        assert callable(dest_fn)
        assert dest_fn() == ""


@pytest.mark.asyncio
async def test_r_clp_003_pane_b_active_dir(tmp_path: Path) -> None:
    """R-CLP-003: when Dual Split Pane B is active, `_active_paste_destination()` returns `pane_b_dir` (even when empty or highlighting a subfolder)."""
    f = _build_workspace(tmp_path)
    empty_b = tmp_path / "pane_b_empty"
    empty_b.mkdir()
    sub_b = f["dest_b"] / "nested_sub_b"
    sub_b.mkdir()
    app = _make_app(tmp_path, f["ws"])
    app.bookmarks.pin(str(f["dest_b"]))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(f["dest_b"]))
        await pilot.press("backslash")
        await pilot.pause()

        assert app.dual_open is True
        assert app.dual_active_pane == "B"
        # Subfolder listed first in Pane B: must still target pane_b_dir itself, not fall through to selected_entry()
        assert norm_key(dest_fn()) == norm_key(str(f["dest_b"]))

        # Empty Pane B directory: must still target pane_b_dir, never Pane A's root
        app.pane_b_load_dir(str(empty_b))
        await pilot.pause()
        assert app.dual_active_pane == "B"
        assert norm_key(dest_fn()) == norm_key(str(empty_b))


@pytest.mark.asyncio
async def test_r_clp_003_explorer_center_dir(tmp_path: Path) -> None:
    """R-CLP-003: in standard Explorer mode with `#explorer-center` focused, `_active_paste_destination()` returns `explorer_dir`."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        center = app.query_one("#explorer-center", MillerCurrentPane)
        center.focus()
        await pilot.pause()
        assert app.view_mode == "explorer"
        assert norm_key(dest_fn()) == norm_key(str(f["ws"]))


@pytest.mark.asyncio
async def test_r_clp_003_explorer_right_files_dir(tmp_path: Path) -> None:
    """R-CLP-003: in Explorer mode with `#explorer-right` focused (or `#inspector` after right-pane focus), returns `explorer_right_listing.path`."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await pilot.pause()
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        # Highlight dest1 in center so right pane displays dest1's listing
        folders = app.explorer_center_listing.folders
        dest1_idx = next(i for i, fld in enumerate(folders) if fld.name == "dest1")
        app.explorer_folder_cursor = dest1_idx
        app._explorer_sync_right_listing()
        await pilot.pause()
        assert norm_key(app.explorer_right_listing.path) == norm_key(str(f["dest1"]))

        await _focus_explorer_right(app, pilot)
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))

        # Focus #inspector while last Explorer pane was right -> still targets right listing dir
        app._explorer_last_focus_pane = "right"
        app.query_one("#inspector", DossierInspector).focus()
        await pilot.pause()
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))


@pytest.mark.asyncio
async def test_r_clp_003_explorer_finder_or_content_drawer_hit_folder(tmp_path: Path) -> None:
    """R-CLP-003: Explorer Finder and Content drawer modes resolve to highlighted hit `folder_path` or search root fallback."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        dest_fn = getattr(app, "_active_paste_destination", None)
        assert callable(dest_fn), "FolioApp missing _active_paste_destination"

        # 1. Finder mode with hit -> hit.folder_path
        app.explorer_finder_active = True
        app.explorer_find_root = str(f["ws"])
        app.explorer_find_hits = [
            FindHit(
                path=str(f["nested"]),
                rel_path="dest1/nested.txt",
                name="nested.txt",
                is_dir=False,
                size=20,
                folder_path=str(f["dest1"]),
            )
        ]
        app.explorer_right_cursor = 0
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))

        # Finder mode with empty hits -> explorer_find_root fallback
        app.explorer_find_hits = []
        assert norm_key(dest_fn()) == norm_key(str(f["ws"]))
        app.explorer_finder_active = False

        # 2. Content drawer mode with hit -> hit.folder_path
        app.explorer_content_active = True
        app.explorer_content_root = str(f["ws"])
        app.explorer_content_hits = [
            ContentHit(
                path=str(f["nested"]),
                rel_path="dest1/nested.txt",
                folder_path=str(f["dest1"]),
                name="nested.txt",
                size=20,
                count=1,
                excerpts=(MatchExcerpt(location="L1", text="nested-inside-dest1", line_no=1),),
            )
        ]
        app.explorer_right_cursor = 0
        assert norm_key(dest_fn()) == norm_key(str(f["dest1"]))

        # Content drawer mode with empty hits -> explorer_content_root fallback
        app.explorer_content_hits = []
        assert norm_key(dest_fn()) == norm_key(str(f["ws"]))


# ===========================================================================
# R-CLP-004: Instant non-blocking paste with cancellation & generation safety
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_004_v_instant_copy_no_modal_keeps_clipboard(tmp_path: Path) -> None:
    """R-CLP-004: pressing `v` on a clean destination executes instant COPY off UI thread with 0 modals and keeps clipboard."""
    f = _build_workspace(tmp_path)
    expected_payload = f["alpha"].read_text(encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()

        await _select_tree_name(app, pilot, "dest1")
        prev_events = len(app.event_log.entries)
        await pilot.press("v")
        assert len(app.screen_stack) == 1, "Clean instant COPY must NOT open OperationReviewModal"
        await _wait_paste_done(app, pilot)

        copied_file = f["dest1"] / "alpha.txt"
        assert copied_file.exists()
        assert copied_file.read_text(encoding="utf-8") == expected_payload
        assert f["alpha"].exists(), "COPY must keep original source file"
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["alpha"])),),
        ), "COPY must retain clipboard for repeat paste"
        assert getattr(app, "_paste_in_flight", None) is False
        rec_paths = [norm_key(d.path) for d in app.bookmarks.recent_destinations(group=app.active_group, limit=5)]
        assert norm_key(str(f["dest1"])) in rec_paths
        assert len(app.event_log.entries) > prev_events
        assert all("\n" not in msg for _, _, msg in app.event_log.entries[prev_events:])


@pytest.mark.asyncio
async def test_r_clp_004_ctrl_v_instant_copy_repeat_paste(tmp_path: Path) -> None:
    """R-CLP-004: `ctrl+c` then `ctrl+v` into two distinct destinations pastes twice without re-staging or modals."""
    f = _build_workspace(tmp_path)
    expected_payload = f["beta"].read_text(encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "beta.txt")
        await pilot.press("ctrl+c")
        await pilot.pause()

        # First paste into dest1
        await _select_tree_name(app, pilot, "dest1")
        await pilot.press("ctrl+v")
        assert len(app.screen_stack) == 1
        await _wait_paste_done(app, pilot)
        assert (f["dest1"] / "beta.txt").read_text(encoding="utf-8") == expected_payload

        # Second paste into dest2 without re-staging
        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("ctrl+v")
        assert len(app.screen_stack) == 1
        await _wait_paste_done(app, pilot)
        assert (f["dest2"] / "beta.txt").read_text(encoding="utf-8") == expected_payload
        assert _norm_clip(_require_clipboard_attr(app)) == (
            "COPY",
            (norm_key(str(f["beta"])),),
        )


@pytest.mark.asyncio
async def test_r_clp_004_v_instant_cut_moves_and_clears_clipboard(tmp_path: Path) -> None:
    """R-CLP-004: `m` then `v` on clean destination moves the file with 0 modals and clears clipboard."""
    f = _build_workspace(tmp_path)
    expected_payload = f["alpha"].read_text(encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("m")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == ("CUT", (norm_key(str(f["alpha"])),))

        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("v")
        assert len(app.screen_stack) == 1
        await _wait_paste_done(app, pilot)

        moved_file = f["dest2"] / "alpha.txt"
        assert moved_file.exists()
        assert moved_file.read_text(encoding="utf-8") == expected_payload
        assert not f["alpha"].exists(), "CUT paste must move (remove original)"
        assert _require_clipboard_attr(app) is None, "Successful CUT paste must clear clipboard"
        assert getattr(app, "_paste_in_flight", None) is False


@pytest.mark.asyncio
async def test_r_clp_004_ctrl_v_instant_cut_clears_marked_queue(tmp_path: Path) -> None:
    """R-CLP-004: marking multiple items, staging via `ctrl+x`, and pasting via `ctrl+v` moves all and clears them from `marked`."""
    f = _build_workspace(tmp_path)
    alpha_body = f["alpha"].read_text(encoding="utf-8")
    beta_body = f["beta"].read_text(encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("space")
        await _select_tree_name(app, pilot, "beta.txt")
        await pilot.press("space")
        assert app.marked.count == 2

        await pilot.press("ctrl+x")
        await pilot.pause()

        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("ctrl+v")
        assert len(app.screen_stack) == 1
        await _wait_paste_done(app, pilot)

        assert (f["dest2"] / "alpha.txt").read_text(encoding="utf-8") == alpha_body
        assert (f["dest2"] / "beta.txt").read_text(encoding="utf-8") == beta_body
        assert not f["alpha"].exists() and not f["beta"].exists()
        assert app.marked.count == 0, "Moved entries must be discarded from marked queue"
        assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_004_worker_exception_releases_in_flight_lock(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-004: unexpected worker exception still clears `_paste_in_flight` and `_paste_cancel` so subsequent paste works."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert getattr(app_mod, "PasteFinishedMessage", None) is not None, "Missing PasteFinishedMessage"
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        await _select_tree_name(app, pilot, "dest2")

        orig_exec = fileops_mod.execute_transfer

        def _exploding_exec(*_args: Any, **_kwargs: Any) -> OperationOutcome:
            raise RuntimeError("simulated-transfer-crash")

        monkeypatch.setattr(fileops_mod, "execute_transfer", _exploding_exec)
        if hasattr(app_mod, "execute_transfer"):
            monkeypatch.setattr(app_mod, "execute_transfer", _exploding_exec)

        prev_events = len(app.event_log.entries)
        await pilot.press("v")
        await _wait_paste_done(app, pilot)

        assert getattr(app, "_paste_in_flight") is False, "_paste_in_flight must NOT deadlock after worker exception"
        assert getattr(app, "_paste_cancel") is None
        assert any(sev == "error" for _, sev, _ in app.event_log.entries[prev_events:])

        # Restore execute_transfer and verify a subsequent paste works cleanly
        monkeypatch.setattr(fileops_mod, "execute_transfer", orig_exec)
        if hasattr(app_mod, "execute_transfer"):
            monkeypatch.setattr(app_mod, "execute_transfer", orig_exec)

        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert (f["dest2"] / "alpha.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_004_generation_guard_protects_restaged_clipboard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-004: re-staging clipboard while an older CUT paste is in flight protects the new clipboard from stale completion."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    started_ev = threading.Event()
    release_ev = threading.Event()
    orig_exec = fileops_mod.execute_transfer

    def _paused_exec(plan: Any, **kwargs: Any) -> OperationOutcome:
        started_ev.set()
        release_ev.wait(timeout=5.0)
        return orig_exec(plan, **kwargs)

    monkeypatch.setattr(fileops_mod, "execute_transfer", _paused_exec)
    if hasattr(app_mod, "execute_transfer"):
        monkeypatch.setattr(app_mod, "execute_transfer", _paused_exec)

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("m")
            await pilot.pause()
            gen1 = getattr(app, "_clipboard_generation")

            await _select_tree_name(app, pilot, "dest2")
            await pilot.press("v")
            assert await _wait_for_threading_event(started_ev, pilot, timeout=4.0), "Paste worker did not start"
            assert getattr(app, "_paste_in_flight") is True

            # Re-stage (alpha.txt, beta.txt) as a newer CUT generation while gen1 alpha.txt CUT worker is in flight
            app.marked.clear()
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("space")
            await pilot.pause()
            await _select_tree_name(app, pilot, "beta.txt")
            await pilot.press("space")
            await pilot.pause()
            await pilot.press("m")
            await pilot.pause()
            gen2 = getattr(app, "_clipboard_generation")
            assert gen2 > gen1
            expected_gen2 = (
                "CUT",
                tuple(sorted((norm_key(str(f["alpha"])), norm_key(str(f["beta"]))))),
            )
            assert _norm_clip(_require_clipboard_attr(app)) == expected_gen2

            # Release the older gen1 CUT worker and wait for PasteFinishedMessage handling
            release_ev.set()
            await _wait_paste_done(app, pilot)

            assert (f["dest2"] / "alpha.txt").exists()
            assert not f["alpha"].exists()
            assert getattr(app, "_paste_in_flight") is False
            assert _norm_clip(_require_clipboard_attr(app)) == expected_gen2, (
                "Stale gen1 CUT completion must NOT mutate or prune newly staged gen2 clipboard"
            )
    finally:
        release_ev.set()


@pytest.mark.asyncio
async def test_r_clp_004_unmount_cancels_active_paste_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-004: `on_unmount()` sets the active `_paste_cancel` event and clears `_paste_cancel` to `None`."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    started_ev = threading.Event()
    observed_cancel: list[threading.Event | None] = []

    def _cancellable_exec(plan: Any, *, cancel_event: threading.Event | None = None, **_kwargs: Any) -> OperationOutcome:
        observed_cancel.append(cancel_event)
        started_ev.set()
        if cancel_event is not None:
            cancel_event.wait(timeout=4.0)
        return OperationOutcome(
            verb=plan.verb,
            destination_dir=plan.destination_dir,
            succeeded=(),
            skipped=(),
            failed=(),
            cancelled=True,
        )

    monkeypatch.setattr(fileops_mod, "execute_transfer", _cancellable_exec)
    if hasattr(app_mod, "execute_transfer"):
        monkeypatch.setattr(app_mod, "execute_transfer", _cancellable_exec)

    captured_ev: threading.Event | None = None
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("v")

        assert await _wait_for_threading_event(started_ev, pilot, timeout=4.0), "Paste worker did not start"
        captured_ev = getattr(app, "_paste_cancel", None)
        assert isinstance(captured_ev, threading.Event), "Active paste must hold threading.Event in _paste_cancel"
        assert observed_cancel and observed_cancel[0] is captured_ev
        assert captured_ev.is_set() is False

    # Exiting run_test triggers on_unmount()
    assert captured_ev is not None and captured_ev.is_set() is True
    assert getattr(app, "_paste_cancel") is None


@pytest.mark.asyncio
async def test_r_clp_004_pane_b_and_explorer_clipboard_transfers(tmp_path: Path) -> None:
    """R-CLP-004: instant clipboard transfers work Pane A -> Pane B and Explorer dir -> dir with 0 modals."""
    f = _build_workspace(tmp_path)
    alpha_body = f["alpha"].read_text(encoding="utf-8")
    nested_body = f["nested"].read_text(encoding="utf-8")

    # 1. Pane A -> Pane B instant COPY
    app_dual = _make_app(tmp_path, f["ws"])
    app_dual.bookmarks.pin(str(f["dest_b"]))
    async with app_dual.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app_dual, pilot)
        await pilot.press("S")
        await pilot.pause()
        app_dual.pane_b_load_dir(str(f["dest_b"]))
        await pilot.pause()

        app_dual.query_one("#tree", FolioTree).focus()
        await _select_tree_name(app_dual, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()

        await pilot.press("backslash")
        await pilot.pause()
        assert app_dual.dual_active_pane == "B"
        await pilot.press("v")
        assert len(app_dual.screen_stack) == 1
        await _wait_paste_done(app_dual, pilot)

        assert (f["dest_b"] / "alpha.txt").read_text(encoding="utf-8") == alpha_body
        assert f["alpha"].exists()

    # 2. Explorer right pane (dest1/nested.txt) -> Explorer center dir (dest2) instant CUT
    app_exp = _make_app(tmp_path, f["ws"], explore=True)
    async with app_exp.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.pause()
        folders = app_exp.explorer_center_listing.folders
        dest1_idx = next(i for i, fld in enumerate(folders) if fld.name == "dest1")
        app_exp.explorer_folder_cursor = dest1_idx
        app_exp._explorer_sync_right_listing()
        app_exp.explorer_right_cursor = 0
        await _focus_explorer_right(app_exp, pilot)

        await pilot.press("m")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app_exp)) == (
            "CUT",
            (norm_key(str(f["nested"])),),
        )

        app_exp.explorer_jump_to_dir(str(f["dest2"]))
        app_exp.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()

        await pilot.press("v")
        assert len(app_exp.screen_stack) == 1
        await _wait_paste_done(app_exp, pilot)

        assert (f["dest2"] / "nested.txt").read_text(encoding="utf-8") == nested_body
        assert not f["nested"].exists()
        assert _require_clipboard_attr(app_exp) is None


# ===========================================================================
# R-CLP-005: Collision, low-space, blocked transfer, invalid dest, empty safety
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_005_empty_clipboard_warns(tmp_path: Path) -> None:
    """R-CLP-005: pressing `v` or `ctrl+v` with empty clipboard warns without opening a modal."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert _require_clipboard_attr(app) is None

        for key in ("v", "ctrl+v"):
            prev_events = len(app.event_log.entries)
            await pilot.press(key)
            await pilot.pause()
            assert len(app.screen_stack) == 1
            assert getattr(app, "_paste_in_flight", None) is False
            assert len(app.event_log.entries) > prev_events
            assert app.event_log.entries[-1][1] == "warning"


@pytest.mark.asyncio
async def test_r_clp_005_paste_in_flight_reentrancy_blocked(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-005: pressing `v` or `ctrl+v` while `_paste_in_flight` is True warns without spawning a second transfer."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    started_ev = threading.Event()
    release_ev = threading.Event()
    calls: list[int] = []
    orig_exec = fileops_mod.execute_transfer

    def _gated_exec(plan: Any, **kwargs: Any) -> OperationOutcome:
        calls.append(1)
        started_ev.set()
        release_ev.wait(timeout=5.0)
        return orig_exec(plan, **kwargs)

    monkeypatch.setattr(fileops_mod, "execute_transfer", _gated_exec)
    if hasattr(app_mod, "execute_transfer"):
        monkeypatch.setattr(app_mod, "execute_transfer", _gated_exec)

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("c")
            await pilot.pause()
            await _select_tree_name(app, pilot, "dest2")

            await pilot.press("v")
            assert await _wait_for_threading_event(started_ev, pilot, timeout=4.0)
            assert getattr(app, "_paste_in_flight") is True
            assert len(calls) == 1

            for key in ("v", "ctrl+v"):
                prev_events = len(app.event_log.entries)
                await pilot.press(key)
                await pilot.pause()
                assert len(calls) == 1, f"Re-entrant {key!r} must NOT spawn a 2nd transfer"
                assert len(app.screen_stack) == 1
                assert any(sev == "warning" for _, sev, _ in app.event_log.entries[prev_events:])

            release_ev.set()
            await _wait_paste_done(app, pilot)
            assert len(calls) == 1
            assert getattr(app, "_paste_in_flight") is False
    finally:
        release_ev.set()


@pytest.mark.asyncio
async def test_r_clp_005_collision_opens_review_modal_no_auto_write(tmp_path: Path) -> None:
    """R-CLP-005: filename collision opens `OperationReviewModal` without overwriting or auto-writing before confirmation."""
    f = _build_workspace(tmp_path)
    colliding = f["dest1"] / "alpha.txt"
    colliding.write_text("EXISTING-ORIGINAL-DO-NOT-TOUCH\n", encoding="utf-8")
    before_names = sorted(p.name for p in f["dest1"].iterdir())
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert len(app.screen_stack) == 1, "c must stage clipboard without pushing modal"
        assert _norm_clip(_require_clipboard_attr(app)) == ("COPY", (norm_key(str(f["alpha"])),))
        await _select_tree_name(app, pilot, "dest1")

        await pilot.press("v")
        await pilot.pause()

        assert isinstance(app.screen, OperationReviewModal), "Collision MUST open OperationReviewModal"
        assert app.screen.current_plan is not None and app.screen.current_plan.collision_count >= 1
        assert norm_key(app.screen.initial_dest) == norm_key(str(f["dest1"]))
        assert colliding.read_text(encoding="utf-8") == "EXISTING-ORIGINAL-DO-NOT-TOUCH\n"
        assert sorted(p.name for p in f["dest1"].iterdir()) == before_names

        # Cancel modal -> still zero writes
        await pilot.press("escape")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        assert colliding.read_text(encoding="utf-8") == "EXISTING-ORIGINAL-DO-NOT-TOUCH\n"
        assert sorted(p.name for p in f["dest1"].iterdir()) == before_names


@pytest.mark.asyncio
async def test_r_clp_005_space_warning_opens_review_modal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CLP-005: non-empty `plan.space_warning` on a collision-free COPY opens `OperationReviewModal` without writing files."""
    f = _build_workspace(tmp_path)
    f["alpha"].write_text("X" * 512, encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    disk_usage_nt = shutil._ntuple_diskusage
    monkeypatch.setattr(
        fileops_mod.shutil,
        "disk_usage",
        lambda _p: disk_usage_nt(total=1024, used=1023, free=1),
    )

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert len(app.screen_stack) == 1, "c must stage clipboard without pushing modal"
        assert _norm_clip(_require_clipboard_attr(app)) == ("COPY", (norm_key(str(f["alpha"])),))
        await _select_tree_name(app, pilot, "dest2")

        await pilot.press("v")
        await pilot.pause()

        assert isinstance(app.screen, OperationReviewModal), (
            "plan.space_warning MUST open OperationReviewModal instead of instant paste"
        )
        assert app.screen.current_plan is not None
        assert norm_key(app.screen.initial_dest) == norm_key(str(f["dest2"]))
        assert bool(app.screen.current_plan.space_warning)
        assert not (f["dest2"] / "alpha.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_005_self_into_child_or_same_folder_move_opens_review_modal(tmp_path: Path) -> None:
    """R-CLP-005: same-folder MOVE and self-into-child COPY both open `OperationReviewModal` without modifying disk."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)

        # 1. Same-folder MOVE: stage alpha.txt as CUT and press v while alpha.txt is highlighted (dest == ws)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("m")
        await pilot.pause()
        assert len(app.screen_stack) == 1, "m must stage CUT without pushing modal"
        assert _norm_clip(_require_clipboard_attr(app)) == ("CUT", (norm_key(str(f["alpha"])),))
        await pilot.press("v")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)
        assert app.screen.current_plan is not None and app.screen.current_plan.blocked_count >= 1
        assert f["alpha"].exists()
        assert _norm_clip(_require_clipboard_attr(app)) == ("CUT", (norm_key(str(f["alpha"])),))
        await pilot.press("escape")
        await pilot.pause()

        # 2. Self-into-child: expand parent_dir, stage parent_dir as COPY, highlight child_dir, press v
        await _select_tree_name(app, pilot, "parent_dir")
        await pilot.press("right")
        await pilot.pause()
        await _select_tree_name(app, pilot, "parent_dir")
        await pilot.press("c")
        await pilot.pause()
        assert len(app.screen_stack) == 1
        await _select_tree_name(app, pilot, "child_dir")
        await pilot.press("v")
        await pilot.pause()

        assert isinstance(app.screen, OperationReviewModal)
        assert app.screen.current_plan is not None and app.screen.current_plan.blocked_count >= 1
        assert list(f["child_dir"].iterdir()) == []


@pytest.mark.asyncio
async def test_r_clp_005_invalid_destination_opens_review_modal(tmp_path: Path) -> None:
    """R-CLP-005: pasting into a vanished/invalid destination folder opens `OperationReviewModal` with `destination_error`."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert len(app.screen_stack) == 1, "c must stage clipboard without pushing modal"
        assert _norm_clip(_require_clipboard_attr(app)) == ("COPY", (norm_key(str(f["alpha"])),))

        # Highlight dest2, delete it on disk (fs_watch disabled so tree still points to removed dir)
        await _select_tree_name(app, pilot, "dest2")
        shutil.rmtree(f["dest2"])

        await pilot.press("v")
        await pilot.pause()

        assert isinstance(app.screen, OperationReviewModal)
        assert norm_key(app.screen.initial_dest) == norm_key(str(f["dest2"]))
        assert app.screen.current_plan is not None
        assert bool(app.screen.current_plan.destination_error)
        assert not f["dest2"].exists()


@pytest.mark.asyncio
async def test_r_clp_005_modal_commit_cut_clears_clipboard(tmp_path: Path) -> None:
    """R-CLP-005: committing `OperationReviewModal` on a colliding CUT moves the file and clears `_file_clipboard`."""
    f = _build_workspace(tmp_path)
    source_body = f["alpha"].read_text(encoding="utf-8")
    existing = f["dest1"] / "alpha.txt"
    existing.write_text("KEEP-EXISTING\n", encoding="utf-8")
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("m")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == ("CUT", (norm_key(str(f["alpha"])),))

        await _select_tree_name(app, pilot, "dest1")
        await pilot.press("v")
        await pilot.pause()
        assert isinstance(app.screen, OperationReviewModal)

        # Commit keep_both via Alt+C
        await pilot.press("alt+c")
        await _wait_paste_done(app, pilot)
        await pilot.pause()

        assert len(app.screen_stack) == 1
        assert existing.read_text(encoding="utf-8") == "KEEP-EXISTING\n"
        copy_target = f["dest1"] / "alpha - copy.txt"
        assert copy_target.exists()
        assert copy_target.read_text(encoding="utf-8") == source_body
        assert not f["alpha"].exists()
        assert _require_clipboard_attr(app) is None, "Committing CUT via review modal must clear clipboard"


# ===========================================================================
# R-CLP-006: Live clipboard indicator, width-safe Dossier strip, Esc clearing
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_006_copy_chip_over_marked_queue_within_width(tmp_path: Path) -> None:
    """R-CLP-006: `KeyLegendBar` renders `CLIP: 2 COPY` over `marked_n > 0` and `#dock` within width at 104, 120, and 150 cols."""
    f = _build_workspace(tmp_path)

    for cols, rows in ((104, 34), (120, 34), (150, 44)):
        app = _make_app(tmp_path, f["ws"])
        async with app.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("space")
            await _select_tree_name(app, pilot, "beta.txt")
            await pilot.press("space")
            assert app.marked.count == 2

            await pilot.press("c")
            await pilot.pause()

            legend = app.query_one("#key-legend", KeyLegendBar)
            rendered = legend.render()
            plain = rendered.plain
            content_w = max(38, legend.content_size.width or (legend.size.width - 2))

            assert "\n" not in plain
            assert "CLIP: 2 COPY" in plain, f"Expected CLIP: 2 COPY at {cols}x{rows}, got {plain!r}"
            assert "MARKED" not in plain, "Clipboard badge must take precedence over MARKED badge"
            assert "Paste" in plain
            assert "Clear" in plain
            assert rendered.cell_len <= content_w, (
                f"KeyLegendBar overflow at {cols}x{rows}: {rendered.cell_len} > {content_w}"
            )

            # Focus #dock -> live clipboard indicator still takes precedence
            app.query_one("#dock", QuickDock).focus()
            await pilot.pause()
            dock_rendered = legend.render()
            assert "CLIP: 2 COPY" in dock_rendered.plain
            assert dock_rendered.cell_len <= content_w


@pytest.mark.asyncio
async def test_r_clp_006_cut_chip_within_width(tmp_path: Path) -> None:
    """R-CLP-006: `KeyLegendBar` renders `CLIP: 1 CUT` with Paste and Clear chips within width at 80, 104, and 120 cols."""
    f = _build_workspace(tmp_path)

    for cols, rows in ((80, 24), (104, 34), (120, 34)):
        app = _make_app(tmp_path, f["ws"])
        async with app.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("m")
            await pilot.pause()

            legend = app.query_one("#key-legend", KeyLegendBar)
            rendered = legend.render()
            plain = rendered.plain
            content_w = max(38, legend.content_size.width or (legend.size.width - 2))

            assert "\n" not in plain
            assert "CLIP: 1 CUT" in plain, f"Expected CLIP: 1 CUT at {cols}x{rows}, got {plain!r}"
            assert "Paste" in plain
            assert "Clear" in plain
            assert rendered.cell_len <= content_w


@pytest.mark.asyncio
async def test_r_clp_006_dossier_clipboard_strip_no_wrap_workbench_and_pane_b(tmp_path: Path) -> None:
    """R-CLP-006: `DossierInspector` shows `[m] Cut` and a width-clipped clipboard strip in Workbench (80/120/150) and Pane B."""
    f = _build_workspace(tmp_path)

    # 1. Workbench at 80x24, 120x34, 150x44
    for cols, rows in ((80, 24), (120, 34), (150, 44)):
        app = _make_app(tmp_path, f["ws"])
        async with app.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("c")
            await pilot.pause()
            if cols < 96:
                await pilot.press("enter")
                await pilot.pause()
                await pilot.pause()

            insp = app.query_one("#inspector", DossierInspector)
            w = max(24, insp.size.width - 2)
            plain = _inspector_render(app)
            lines = plain.splitlines()

            assert "[m] Cut" in plain, f"Expected '[m] Cut' in Workbench dossier at {cols}x{rows}"
            assert "[m] Move" not in plain, f"Stale '[m] Move' left in Workbench dossier at {cols}x{rows}"

            strip_lines = [ln for ln in lines if "Paste" in ln and "COPY" in ln]
            assert len(strip_lines) == 1, f"Expected dedicated single-line clipboard strip at {cols}x{rows}, got {lines!r}"
            assert "[m] Cut" not in strip_lines[0], "Clipboard strip must be separate from action chip row"
            assert cell_len(strip_lines[0]) <= w, f"Clipboard strip overflow at {cols}x{rows}: {cell_len(strip_lines[0])} > {w}"
            if cols >= 120:
                assert "1 COPY" in strip_lines[0] and "Clear" in strip_lines[0]

            for chip_ln in [ln for ln in lines if "[c]" in ln or "[m]" in ln]:
                assert cell_len(chip_ln) <= w, f"Chip row overflow at {cols}x{rows}: {cell_len(chip_ln)} > {w}"

    # 2. Dual Split Pane B (_build_explorer_text) at 120x34 and 150x44
    for cols, rows in ((120, 34), (150, 44)):
        app_dual = _make_app(tmp_path, f["ws"])
        app_dual.bookmarks.pin(str(f["dest_b"]))
        async with app_dual.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app_dual, pilot)
            await pilot.press("S")
            await pilot.pause()
            app_dual.pane_b_load_dir(str(f["dest_b"]))
            await pilot.press("backslash")
            await pilot.pause()

            await pilot.press("m")
            await pilot.pause()

            insp = app_dual.query_one("#inspector", DossierInspector)
            w = max(24, insp.size.width - 2)
            plain = _inspector_render(app_dual)
            lines = plain.splitlines()

            assert "[m] Cut" in plain, f"Expected '[m] Cut' in Pane B dossier at {cols}x{rows}"
            assert "[m] Move" not in plain, f"Stale '[m] Move' left in Pane B dossier at {cols}x{rows}"

            strip_lines = [ln for ln in lines if "Paste" in ln and "CUT" in ln]
            assert len(strip_lines) == 1, f"Expected dedicated clipboard strip in Pane B at {cols}x{rows}, got {lines!r}"
            assert "[m] Cut" not in strip_lines[0]
            assert cell_len(strip_lines[0]) <= w
            assert "1 CUT" in strip_lines[0] and "Clear" in strip_lines[0]

            for chip_ln in [ln for ln in lines if "[c]" in ln or "[m]" in ln]:
                assert cell_len(chip_ln) <= w


@pytest.mark.asyncio
async def test_r_clp_006_top_bar_two_chip_preserved(tmp_path: Path) -> None:
    """R-CLP-006: staging COPY or CUT preserves the exact 2-chip TopBar invariant (`new_folder`, `refresh`)."""
    f = _build_workspace(tmp_path)

    for cols, rows in ((120, 34), (150, 44)):
        app = _make_app(tmp_path, f["ws"])
        async with app.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            top_bar = app.query_one("#top-bar", TopBar)
            assert [act for _, _, act in top_bar._action_spans] == ["new_folder", "refresh"]

            await _select_tree_name(app, pilot, "alpha.txt")
            await pilot.press("c")
            await pilot.pause()
            assert _require_clipboard_attr(app) is not None
            assert [act for _, _, act in top_bar._action_spans] == ["new_folder", "refresh"]
            assert "\n" not in top_bar.render().plain

            await pilot.press("m")
            await pilot.pause()
            assert [act for _, _, act in top_bar._action_spans] == ["new_folder", "refresh"]


@pytest.mark.asyncio
async def test_r_clp_006_command_palette_copy_cut_paste_clear_entries(tmp_path: Path) -> None:
    """R-CLP-006: `FolioCommands._items()` lists Copy, Cut, Paste, and Clear file clipboard commands."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert _require_clipboard_attr(app) is not None

        items = FolioCommands(app.screen)._items()
        copy_item = _find_palette_item(items, "copy", "ctrl+c")
        cut_item = _find_palette_item(items, "cut", "ctrl+x")
        paste_item = _find_palette_item(items, "paste", "ctrl+v")
        clear_item = _find_palette_item(items, "clear", "clipboard")

        assert copy_item is not None, f"Missing Copy (c / Ctrl+C) in palette: {[t for t, _, _ in items]}"
        assert cut_item is not None, f"Missing Cut (m / Ctrl+X) in palette: {[t for t, _, _ in items]}"
        assert paste_item is not None, f"Missing Paste (v / Ctrl+V) in palette: {[t for t, _, _ in items]}"
        assert clear_item is not None, f"Missing Clear file clipboard in palette: {[t for t, _, _ in items]}"
        assert "esc" in clear_item[0].lower()

        # Invoking Clear file clipboard clears _file_clipboard cleanly
        clear_item[2]()
        await pilot.pause()
        assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_006_esc_clears_clipboard_in_workbench_explorer_and_pane_b(tmp_path: Path) -> None:
    """R-CLP-006: `Esc` clears `_file_clipboard` across Workbench `#tree`, Dual Split `#pane-b`, and Explorer center/right panes."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    app.bookmarks.pin(str(f["dest_b"]))

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        assert callable(getattr(app, "clear_file_clipboard", None)), "FolioApp missing clear_file_clipboard"

        # 1. Workbench #tree
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert _require_clipboard_attr(app) is not None
        prev_events = len(app.event_log.entries)
        await pilot.press("escape")
        await pilot.pause()
        assert _require_clipboard_attr(app) is None
        assert any("clipboard" in msg.lower() for _, _, msg in app.event_log.entries[prev_events:])

        # 2. Dual Split Pane B
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(f["dest_b"]))
        await pilot.press("backslash")
        await pilot.pause()
        assert app.focused is app.query_one("#pane-b", SecondaryFolderPane)
        await pilot.press("m")
        await pilot.pause()
        assert _require_clipboard_attr(app) is not None
        await pilot.press("escape")
        await pilot.pause()
        assert _require_clipboard_attr(app) is None
        await pilot.press("S")
        await pilot.pause()

        # 3. Explorer center pane
        await pilot.press("f")
        await pilot.pause()
        app.explorer_jump_to_dir(str(f["ws"]))
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()
        await pilot.press("c")
        await pilot.pause()
        assert _require_clipboard_attr(app) is not None
        await pilot.press("escape")
        await pilot.pause()
        assert _require_clipboard_attr(app) is None

        # 4. Explorer right pane
        folders = app.explorer_center_listing.folders
        dest1_idx = next(i for i, fld in enumerate(folders) if fld.name == "dest1")
        app.explorer_folder_cursor = dest1_idx
        app._explorer_sync_right_listing()
        await _focus_explorer_right(app, pilot)
        await pilot.press("m")
        await pilot.pause()
        assert _require_clipboard_attr(app) is not None
        await pilot.press("escape")
        await pilot.pause()
        assert _require_clipboard_attr(app) is None


@pytest.mark.asyncio
async def test_r_clp_006_esc_higher_precedence_and_dock_focus_preserved(tmp_path: Path) -> None:
    """R-CLP-006: higher-precedence Esc states (dock, inspector, filter, log, visual, Bash, explorer-parent) dismiss before clearing clipboard."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        staged = _norm_clip(_require_clipboard_attr(app))
        assert staged == ("COPY", (norm_key(str(f["alpha"])),))

        # (a) #dock focus -> Esc returns focus to #tree without clearing clipboard
        app.query_one("#dock", QuickDock).focus()
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert app.focused is app.query_one("#tree", FolioTree)
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (b) #inspector focus -> Esc returns focus to #tree without clearing clipboard
        app.query_one("#inspector", DossierInspector).focus()
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()
        assert app.focused is app.query_one("#tree", FolioTree)
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (c) #filter-input with active filter -> 1st Esc blurs input, 2nd Esc clears filter, 3rd Esc clears clipboard
        await pilot.press("slash")
        await pilot.press("a", "l", "p")
        await pilot.pause()
        assert app.filter_query == "alp"
        await pilot.press("escape")
        await pilot.pause()
        assert app.focused is app.query_one("#tree", FolioTree)
        assert app.filter_query == "alp"
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        await pilot.press("escape")
        await pilot.pause()
        assert app.filter_query == ""
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        await pilot.press("escape")
        await pilot.pause()
        assert _require_clipboard_attr(app) is None

        # Re-stage for remaining higher-precedence guards
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (d) Event log open -> Esc closes log without clearing clipboard
        await pilot.press("l")
        await pilot.pause()
        assert app.log_open is True
        await pilot.press("escape")
        await pilot.pause()
        assert app.log_open is False
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (e) Visual mode active -> Esc exits visual mode without clearing clipboard
        await pilot.press("V")
        await pilot.pause()
        assert app.query_one("#tree", FolioTree).visual_anchor is not None
        await pilot.press("escape")
        await pilot.pause()
        assert app.query_one("#tree", FolioTree).visual_anchor is None
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (f) Bash drawer open -> Esc closes drawer without clearing clipboard
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert _norm_clip(_require_clipboard_attr(app)) == staged

        # (g) Explorer #explorer-parent focus (non-Places) -> Esc returns to #explorer-center without clearing clipboard
        await pilot.press("f")
        await pilot.pause()
        app.explorer_jump_to_dir(str(f["ws"]))
        app.explorer_places_rail = False
        parent_pane = app.query_one("#explorer-parent", MillerParentPane)
        parent_pane.focus()
        await pilot.pause()
        assert app.explorer_is_places_rail_active() is False
        assert app.focused is parent_pane
        await pilot.press("escape")
        await pilot.pause()
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)
        assert _norm_clip(_require_clipboard_attr(app)) == staged


@pytest.mark.asyncio
async def test_r_clp_006_esc_blocked_on_pushed_secondary_screen(tmp_path: Path) -> None:
    """R-CLP-006: `action_escape_back()` refuses to clear `_file_clipboard` while a non-modal secondary `Screen` is pushed."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.pause()
        staged = _norm_clip(_require_clipboard_attr(app))
        assert staged == ("COPY", (norm_key(str(f["alpha"])),))

        app.push_screen(_NonModalSecondaryScreen())
        await pilot.pause()
        assert len(app.screen_stack) == 2
        assert not isinstance(app.screen, ModalScreen)

        app.action_escape_back()
        await pilot.pause()
        assert _norm_clip(_require_clipboard_attr(app)) == staged


# ===========================================================================
# R-CLP-007: Visual range shortcut migration to Shift-V across all panes
# ===========================================================================


@pytest.mark.asyncio
async def test_r_clp_007_workbench_tree_shift_v_visual(tmp_path: Path) -> None:
    """R-CLP-007: `FolioTree` binds `V` (Shift+V) to visual range while lowercase `v` triggers Paste."""
    pairs = _binding_action_pairs(FolioTree.BINDINGS)
    assert ("V", "toggle_visual") in pairs
    assert ("v", "toggle_visual") not in pairs

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        await _select_tree_name(app, pilot, "alpha.txt")

        await pilot.press("V")
        await pilot.pause()
        assert tree.visual_anchor is not None

        await pilot.press("V")
        await pilot.pause()
        assert tree.visual_anchor is None

        # Clear marks, stage alpha.txt, highlight dest2, press lowercase v -> Paste (NOT visual mode)
        app.action_clear_marks()
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await _select_tree_name(app, pilot, "dest2")
        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert tree.visual_anchor is None
        assert (f["dest2"] / "alpha.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_007_pane_b_shift_v_visual(tmp_path: Path) -> None:
    """R-CLP-007: `SecondaryFolderPane` binds `V` (Shift+V) to visual range while lowercase `v` triggers Paste."""
    pairs = _binding_action_pairs(SecondaryFolderPane.BINDINGS)
    assert ("V", "toggle_visual") in pairs
    assert ("v", "toggle_visual") not in pairs

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    app.bookmarks.pin(str(f["dest_b"]))
    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("S")
        await pilot.pause()
        app.pane_b_load_dir(str(f["dest_b"]))
        await pilot.press("backslash")
        await pilot.pause()

        await pilot.press("V")
        await pilot.pause()
        assert app.pane_b_visual_anchor is not None

        await pilot.press("V")
        await pilot.pause()
        assert app.pane_b_visual_anchor is None

        # Stage alpha.txt from Pane A, switch to Pane B, press lowercase v -> Paste into dest_b
        app.action_clear_marks()
        await pilot.press("backslash")
        await _select_tree_name(app, pilot, "alpha.txt")
        await pilot.press("c")
        await pilot.press("backslash")
        await pilot.pause()
        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert app.pane_b_visual_anchor is None
        assert (f["dest_b"] / "alpha.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_007_explorer_center_shift_v_visual(tmp_path: Path) -> None:
    """R-CLP-007: `MillerCurrentPane` binds `V` (Shift+V) to visual range while lowercase `v` triggers Paste."""
    pairs = _binding_action_pairs(MillerCurrentPane.BINDINGS)
    assert ("V", "toggle_visual") in pairs
    assert ("v", "toggle_visual") not in pairs

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()

        await pilot.press("V")
        await pilot.pause()
        assert app.explorer_visual_anchor is not None
        assert app.explorer_visual_pane == "center"

        await pilot.press("V")
        await pilot.pause()
        assert app.explorer_visual_anchor is None

        # Stage nested.txt, jump center to dest2, press lowercase v -> Paste (not visual)
        app.action_clear_marks()
        app._file_clipboard = ("COPY", (str(f["nested"]),))
        app.explorer_jump_to_dir(str(f["dest2"]))
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()

        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert app.explorer_visual_anchor is None
        assert (f["dest2"] / "nested.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_007_explorer_right_shift_v_visual(tmp_path: Path) -> None:
    """R-CLP-007: `ExplorerFilesFinderPane` binds `V` (Shift+V) to visual range while lowercase `v` triggers Paste."""
    pairs = _binding_action_pairs(ExplorerFilesFinderPane.BINDINGS)
    assert ("V", "toggle_visual") in pairs
    assert ("v", "toggle_visual") not in pairs

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"], explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        await pilot.pause()
        folders = app.explorer_center_listing.folders
        dest1_idx = next(i for i, fld in enumerate(folders) if fld.name == "dest1")
        app.explorer_folder_cursor = dest1_idx
        app._explorer_sync_right_listing()
        await _focus_explorer_right(app, pilot)

        await pilot.press("V")
        await pilot.pause()
        assert app.explorer_visual_anchor is not None
        assert app.explorer_visual_pane == "right"

        await pilot.press("V")
        await pilot.pause()
        assert app.explorer_visual_anchor is None

        # Stage beta.txt, keep right pane focused on dest1, press lowercase v -> Paste into dest1
        app.action_clear_marks()
        app._file_clipboard = ("COPY", (str(f["beta"]),))
        await pilot.press("v")
        await _wait_paste_done(app, pilot)
        assert app.explorer_visual_anchor is None
        assert (f["dest1"] / "beta.txt").exists()


@pytest.mark.asyncio
async def test_r_clp_007_legend_bar_shows_shift_v_cue(tmp_path: Path) -> None:
    """R-CLP-007: `KeyLegendBar` renders uppercase `V` for Visual Keep and Visual Range cues (never lowercase `v`)."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await _select_tree_name(app, pilot, "alpha.txt")
        legend = app.query_one("#key-legend", KeyLegendBar)

        # 1. Visual mode active -> shows " V  Keep" (uppercase V) within width
        await pilot.press("V")
        await pilot.pause()
        vis_rendered = legend.render()
        vis_plain = vis_rendered.plain
        content_w = max(38, legend.content_size.width or (legend.size.width - 2))
        assert " V  Keep" in vis_plain, f"Expected uppercase ' V  Keep', got {vis_plain!r}"
        assert " v  Keep" not in vis_plain
        assert vis_rendered.cell_len <= content_w

        # 2. Exit visual mode keeping mark -> marked-queue legend shows " V  Range" and "Cut"
        await pilot.press("V")
        await pilot.pause()
        assert app.marked.count >= 1
        assert _require_clipboard_attr(app) is None
        mk_rendered = legend.render()
        mk_plain = mk_rendered.plain
        assert " V  Range" in mk_plain, f"Expected uppercase ' V  Range' at 150 cols, got {mk_plain!r}"
        assert " v  Range" not in mk_plain
        assert "Cut" in mk_plain and "Move" not in mk_plain


# ===========================================================================
# R-HLP-001: Complete Help modal keymap covering all live bindings
# ===========================================================================


@pytest.mark.asyncio
async def test_r_hlp_001_missing_v2x_bindings_present(tmp_path: Path) -> None:
    """R-HLP-001: previously missing v2.x bindings are present in `KEYMAP_SECTIONS` and rendered in `HelpModal`."""
    by_action = _keymap_action_map()
    alias_map = getattr(op_modals_mod, "KEYMAP_ALIAS_ACTIONS", {})

    def _row_for(action_name: str) -> tuple[str, str]:
        if action_name in by_action:
            return by_action[action_name]
        if isinstance(alias_map, Mapping) and action_name in alias_map:
            target = alias_map[action_name]
            if target in by_action:
                return by_action[target]
        raise AssertionError(f"Action {action_name!r} is undocumented in KEYMAP_SECTIONS / KEYMAP_ALIAS_ACTIONS")

    # Verify structured presence & key label cues
    assert "Alt+R" in _row_for("toggle_search_regex")[0]
    assert "Alt+E" in _row_for("focus_ext_filter")[0]
    f3_lbl = _row_for("next_content_match")[0]
    assert "F3" in f3_lbl
    prev_lbl = _row_for("prev_content_match")[0]
    assert "F3" in prev_lbl and ("⇧" in prev_lbl or "Shift" in prev_lbl)
    assert "Alt+B" in _row_for("toggle_command_shell")[0]
    assert "Alt+Y" in _row_for("bash_copy_output")[0]
    assert "Alt+!" in _row_for("open_fullscreen_bash")[0]
    assert "O" in _row_for("cycle_other_explorer_sort")[0]
    rescan_lbl = _row_for("rescan")[0]
    assert "r" in rescan_lbl and "F5" in rescan_lbl and ("^R" in rescan_lbl or "Ctrl+R" in rescan_lbl)

    # Verify rendered HelpModal text surfaces all v2.x shortcuts
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        plain = _render_plain(app.screen.query_one("#help-body", Static).render())
        for cue in ("Alt+R", "Alt+E", "F3", "Alt+B", "Alt+Y", "Alt+!"):
            assert cue in plain, f"Rendered HelpModal missing {cue!r}"
        assert "⇧F3" in plain or "Shift+F3" in plain
        assert "r/F5/^R" in plain or ("F5" in plain and ("^R" in plain or "Ctrl+R" in plain))


@pytest.mark.asyncio
async def test_r_hlp_001_clipboard_and_shift_v_bindings_present(tmp_path: Path) -> None:
    """R-HLP-001: clipboard shortcuts (`c/^C`, `m/^X`, `v/^V`) and `V / ^A` Visual Range appear in `KEYMAP_SECTIONS` and `HelpModal`."""
    by_action = _keymap_action_map()

    for action, primary_key, ctrl_variants in (
        ("copy_op", "c", ("^C", "Ctrl+C")),
        ("cut_op", "m", ("^X", "Ctrl+X")),
        ("paste_op", "v", ("^V", "Ctrl+V")),
    ):
        assert action in by_action, f"KEYMAP_SECTIONS missing primary row for {action!r}"
        lbl = by_action[action][0]
        assert primary_key in lbl and any(cv in lbl for cv in ctrl_variants), (
            f"Unexpected key label for {action!r}: {lbl!r}"
        )

    assert "toggle_visual" in by_action
    vis_lbl = by_action["toggle_visual"][0]
    assert "V" in vis_lbl and ("^A" in vis_lbl or "Ctrl+A" in vis_lbl)
    assert "v / ^A" not in vis_lbl

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        plain = _render_plain(app.screen.query_one("#help-body", Static).render())
        assert "c / ^C" in plain or "c/^C" in plain
        assert "m / ^X" in plain or "m/^X" in plain
        assert "v / ^V" in plain or "v/^V" in plain
        assert "V / ^A" in plain or "V/^A" in plain
        assert "v / ^A" not in plain


def test_r_hlp_001_key_labels_within_10_cell_width() -> None:
    """R-HLP-001: every key label across the 6 canonical `KEYMAP_SECTIONS` fits within the 10-cell key column budget."""
    assert len(KEYMAP_SECTIONS) == 6
    by_action = _keymap_action_map()
    assert "paste_op" in by_action and "cut_op" in by_action, "KEYMAP_SECTIONS must include inc-3 clipboard rows"
    for section_title, _role, rows in KEYMAP_SECTIONS:
        assert len(rows) > 0, f"Empty keymap section: {section_title!r}"
        for key_lbl, desc, action_name in rows:
            assert key_lbl.strip() != ""
            assert desc.strip() != ""
            assert action_name.strip() != ""
            assert cell_len(key_lbl) <= 10, (
                f"Key label {key_lbl!r} in {section_title!r} exceeds 10-cell budget ({cell_len(key_lbl)})"
            )


def test_r_hlp_001_right_col_le_left_col_invariant() -> None:
    """R-HLP-001: rendered 2-column height of right sections (`[3:]`) is less than or equal to left sections (`[:3]`)."""
    by_action = _keymap_action_map()
    assert "paste_op" in by_action and "toggle_search_regex" in by_action, (
        "KEYMAP_SECTIONS must include inc-3 complete bindings before verifying column balance"
    )
    left_secs = KEYMAP_SECTIONS[:3]
    right_secs = KEYMAP_SECTIONS[3:]
    left_h = sum(1 + len(rows) for _, _, rows in left_secs) + max(0, len(left_secs) - 1)
    right_h = sum(1 + len(rows) for _, _, rows in right_secs) + max(0, len(right_secs) - 1)
    assert right_h <= left_h, f"Right column ({right_h} lines) must not exceed left column ({left_h} lines)"


@pytest.mark.asyncio
async def test_r_hlp_001_help_modal_renders_120x34_and_150x44(tmp_path: Path) -> None:
    """R-HLP-001: `HelpModal` renders cleanly in 2-column mode at `120x34` and `150x44` with Close button in bounds."""
    f = _build_workspace(tmp_path)

    for cols, rows in ((120, 34), (150, 44)):
        app = _make_app(tmp_path, f["ws"])
        async with app.run_test(size=(cols, rows), notifications=False) as pilot:
            await _wait_scan(app, pilot)
            await pilot.press("question_mark")
            await pilot.pause()

            assert isinstance(app.screen, HelpModal)
            close_btn = app.screen.query_one("#close-btn")
            assert close_btn.region.bottom <= rows
            assert close_btn.region.right <= cols

            body_render = app.screen.query_one("#help-body", Static).render()
            body_plain = _render_plain(body_render)
            assert len(body_render.spans) >= 20
            lines = body_plain.splitlines()
            assert lines, "HelpModal body must not be empty"
            # 2-column mode puts left section 0 header and right section 3 header side-by-side on line 0
            assert KEYMAP_SECTIONS[0][0] in lines[0] and KEYMAP_SECTIONS[3][0] in lines[0]
            for cue in ("Alt+R", "Alt+E", "Alt+B", "Alt+Y", "Alt+!"):
                assert cue in body_plain, f"Missing {cue!r} at {cols}x{rows}"
            assert "V / ^A" in body_plain or "V/^A" in body_plain
            assert "v / ^V" in body_plain or "v/^V" in body_plain


@pytest.mark.asyncio
async def test_r_hlp_001_help_modal_renders_narrow_80x24(tmp_path: Path) -> None:
    """R-HLP-001: `HelpModal` renders cleanly in 1-column mode at `80x24` with Close button in bounds."""
    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])

    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("question_mark")
        await pilot.pause()

        assert isinstance(app.screen, HelpModal)
        close_btn = app.screen.query_one("#close-btn")
        assert close_btn.region.bottom <= 24
        assert close_btn.region.right <= 80

        body_render = app.screen.query_one("#help-body", Static).render()
        body_plain = _render_plain(body_render)
        assert len(body_render.spans) >= 20
        lines = body_plain.splitlines()
        # 1-column stacked mode: section 0 and section 3 headers are NOT on the same line
        assert KEYMAP_SECTIONS[0][0] in lines[0]
        assert KEYMAP_SECTIONS[3][0] not in lines[0]
        for sec_title, _, _ in KEYMAP_SECTIONS:
            assert sec_title in body_plain
        for cue in ("Alt+R", "Alt+E", "Alt+B", "Alt+Y", "Alt+!"):
            assert cue in body_plain
        assert "V / ^A" in body_plain or "V/^A" in body_plain
        assert "v / ^V" in body_plain or "v/^V" in body_plain


@pytest.mark.asyncio
async def test_r_hlp_001_pageup_pagedown_scroll_supported(tmp_path: Path) -> None:
    """R-HLP-001: `HelpModal` supports `pagedown` and `pageup` vertical scrolling on `#help-scroll`."""
    pairs = _binding_action_pairs(HelpModal.BINDINGS)
    assert ("pagedown", "page_down") in pairs
    assert ("pageup", "page_up") in pairs
    assert callable(getattr(HelpModal, "action_page_down", None))
    assert callable(getattr(HelpModal, "action_page_up", None))

    f = _build_workspace(tmp_path)
    app = _make_app(tmp_path, f["ws"])
    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_scan(app, pilot)
        await pilot.press("question_mark")
        await pilot.pause()
        await pilot.pause()

        assert isinstance(app.screen, HelpModal)
        scroll = app.screen.query_one("#help-scroll", VerticalScroll)
        assert scroll.max_scroll_y > 0, "1-column HelpModal at 80x24 must have scrollable overflow"
        y0 = scroll.scroll_y

        await pilot.press("pagedown")
        await pilot.pause()
        y_down = scroll.scroll_y
        assert y_down > y0, f"pagedown must advance #help-scroll (was {y0}, now {y_down})"

        await pilot.press("pageup")
        await pilot.pause()
        y_up = scroll.scroll_y
        assert y_up < y_down, f"pageup must scroll #help-scroll back up (was {y_down}, now {y_up})"


# ===========================================================================
# R-HLP-002: Automated keymap drift audit against live application bindings
# ===========================================================================


def test_r_hlp_002_shipped_keymap_zero_undocumented() -> None:
    """R-HLP-002: standing drift guard verifying `audit_keymap_coverage(FolioApp.BINDINGS)` reports zero undocumented actions."""
    audit_fn = getattr(op_modals_mod, "audit_keymap_coverage", None)
    alias_map = getattr(op_modals_mod, "KEYMAP_ALIAS_ACTIONS", None)
    assert callable(audit_fn), "folio.op_modals missing audit_keymap_coverage"
    assert isinstance(alias_map, Mapping), "folio.op_modals missing KEYMAP_ALIAS_ACTIONS mapping"

    undocumented, _phantom = audit_fn(FolioApp.BINDINGS)
    assert isinstance(undocumented, tuple)
    assert undocumented == (), f"Undocumented live FolioApp bindings detected: {undocumented!r}"


def test_r_hlp_002_shipped_keymap_zero_phantom() -> None:
    """R-HLP-002: `audit_keymap_coverage(FolioApp.BINDINGS)` reports zero phantom actions and every primary row exists on live owners."""
    audit_fn = getattr(op_modals_mod, "audit_keymap_coverage", None)
    assert callable(audit_fn), "folio.op_modals missing audit_keymap_coverage"

    _undocumented, phantom = audit_fn(FolioApp.BINDINGS)
    assert isinstance(phantom, tuple)
    assert phantom == (), f"Phantom keymap actions detected: {phantom!r}"

    # Verify every primary row resolves to a live callable handler on (FolioApp, FolioTree, QuickDock)
    core_owners = (FolioApp, FolioTree, QuickDock)
    for section_title, _role, rows in KEYMAP_SECTIONS:
        for key_lbl, _desc, action_name in rows:
            method = f"action_{action_name}"
            assert any(callable(getattr(cls, method, None)) for cls in core_owners), (
                f"Primary keymap action in {section_title!r} ({key_lbl!r}) lacks callable {method}"
            )


def test_r_hlp_002_synthetic_extra_binding_detected_undocumented() -> None:
    """R-HLP-002: synthetic undocumented non-digit binding is detected in `undocumented`, while digit pin bindings are ignored."""
    audit_fn = getattr(op_modals_mod, "audit_keymap_coverage", None)
    assert callable(audit_fn), "folio.op_modals missing audit_keymap_coverage"

    extra = list(FolioApp.BINDINGS) + [
        Binding("alt+z", "secret_undocumented_op", "Secret op", show=False),
        Binding("0", "jump_pin(0)", "Pin 0", show=False),
    ]
    undocumented, phantom = audit_fn(extra)
    assert "secret_undocumented_op" in undocumented
    assert "jump_pin" not in undocumented
    assert phantom == ()


def test_r_hlp_002_synthetic_phantom_entry_detected() -> None:
    """R-HLP-002: synthetic keymap row pointing to a missing handler is reported in `phantom`."""
    audit_fn = getattr(op_modals_mod, "audit_keymap_coverage", None)
    assert callable(audit_fn), "folio.op_modals missing audit_keymap_coverage"

    bad_sections = list(KEYMAP_SECTIONS) + [
        ("SYNTHETIC", "accent", (("Alt+9", "Ghost action", "nonexistent_ghost_action"),))
    ]
    _undocumented, phantom = audit_fn(FolioApp.BINDINGS, sections=bad_sections)
    assert "nonexistent_ghost_action" in phantom


def test_r_hlp_002_dangling_alias_detected_and_not_covering_binding() -> None:
    """R-HLP-002: dangling alias (target missing from primary rows) is reported in `phantom` AND does not cover a live binding."""
    audit_fn = getattr(op_modals_mod, "audit_keymap_coverage", None)
    alias_map = getattr(op_modals_mod, "KEYMAP_ALIAS_ACTIONS", None)
    assert callable(audit_fn), "folio.op_modals missing audit_keymap_coverage"
    assert isinstance(alias_map, Mapping), "folio.op_modals missing KEYMAP_ALIAS_ACTIONS"

    class _SyntheticOwner:
        def action_dangling_live_op(self) -> None:
            return None

    extra_bindings = list(FolioApp.BINDINGS) + [
        Binding("alt+q", "dangling_live_op", "Dangling op", show=False),
    ]
    dangling_aliases = dict(alias_map)
    dangling_aliases["dangling_live_op"] = "missing_primary_target"
    owners = (
        FolioApp,
        FolioTree,
        QuickDock,
        SecondaryFolderPane,
        MillerCurrentPane,
        ExplorerFilesFinderPane,
        _SyntheticOwner,
    )

    undocumented, phantom = audit_fn(
        extra_bindings,
        action_owners=owners,
        alias_map=dangling_aliases,
    )
    assert "dangling_live_op" in undocumented, (
        "A dangling alias whose target is absent from KEYMAP_SECTIONS must NOT cover a live binding"
    )
    assert any(
        ("dangling_live_op" in entry or "missing_primary_target" in entry)
        for entry in phantom
    ), f"Dangling alias must be reported in phantom_actions, got {phantom!r}"

    # F-14: an alias targeting a PHANTOM primary row (missing live handler) must ALSO be flagged in phantom and not cover a live binding
    phantom_sections = list(KEYMAP_SECTIONS) + [
        ("SYNTHETIC", "accent", (("Alt+9", "Ghost primary", "ghost_primary_missing"),))
    ]
    phantom_target_aliases = dict(alias_map)
    phantom_target_aliases["dangling_live_op"] = "ghost_primary_missing"
    undoc2, phan2 = audit_fn(
        extra_bindings,
        sections=phantom_sections,
        action_owners=owners,
        alias_map=phantom_target_aliases,
    )
    assert "dangling_live_op" in undoc2, "Alias to phantom primary must NOT cover a live binding"
    assert "dangling_live_op" in phan2 and "ghost_primary_missing" in phan2
