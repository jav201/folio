"""Independent blind acceptance and UI tests for folio v2.2 increment 3 (Group `ui`).

Covers R-CMPU-001 through R-CMPU-008 and R-CMPU-014 strictly from the frozen
contracts in .dev-flow-v2.2/inc-3/ (01-requirements.md, interfaces.md, graph.md,
03-rulings.md) without reading the new implementation modules.
"""
from __future__ import annotations

import asyncio
import dataclasses
import importlib
import inspect
import os
import pkgutil
import sys
import threading
from pathlib import Path
from typing import Any, Callable, Sequence

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual.screen import ModalScreen
from textual.widgets import Input, Static

import folio
import folio.app as app_mod
from folio.actions import ActionResult
from folio.app import FolioApp, FolioCommands
from folio.models import norm_key
from folio.op_modals import HelpModal
from folio.widgets import FolioTree, KeyLegendBar, SecondaryFolderPane


# ---------------------------------------------------------------------------
# Operator state isolation and deterministic Pilot helpers
# ---------------------------------------------------------------------------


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

    if hasattr(app_mod, "copy_text_to_clipboard"):
        monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _safe_copy)
    return {"folio_home": folio_home, "user_home": user_home, "copied": copied}


def _make_app(
    tmp_path: Path,
    initial_path: str | Path | None = None,
    *,
    explore: bool = False,
    layout_mode: str = "compact",
) -> FolioApp:
    return FolioApp(
        initial_path=initial_path,
        bookmarks_path=tmp_path / "bookmarks.json",
        tools_path=tmp_path / "tools.json",
        explore=explore,
        layout_mode=layout_mode,
        fs_watch_enabled=False,
    )


def _static_plain(widget: Static) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def _assert_zero_overflow(widget: Static, label: str = "widget") -> str:
    rendered = widget.render()
    plain = rendered.plain if isinstance(rendered, Text) else str(rendered)
    content_w = widget.content_region.width
    assert content_w > 0, f"{label} has non-positive content width ({content_w})"
    lines = plain.splitlines()
    assert lines, f"{label} rendered empty text"
    for idx, line in enumerate(lines):
        w = cell_len(line)
        assert w <= content_w, (
            f"{label} line {idx} overflows content_w={content_w} "
            f"(got {w} cells): {line!r}"
        )
    return plain


async def _wait_until(
    pilot: Any,
    predicate: Callable[[], bool],
    *,
    timeout: float = 6.0,
    step: float = 0.05,
    desc: str = "condition",
) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        if predicate():
            return
        if loop.time() >= deadline:
            raise AssertionError(f"Timed out after {timeout:.1f}s waiting for {desc}")
        await pilot.pause(step)


def _iter_bindings(obj: Any) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for cls in type(obj).__mro__:
        for b in getattr(cls, "BINDINGS", ()):
            if isinstance(b, tuple):
                key = str(b[0]) if len(b) > 0 else ""
                action = str(b[1]) if len(b) > 1 else ""
                desc = str(b[2]) if len(b) > 2 else ""
            else:
                key = str(getattr(b, "key", ""))
                action = str(getattr(b, "action", ""))
                desc = str(getattr(b, "description", ""))
            out.append((key, action, desc))
    return out


def _find_binding_key(
    objs: Sequence[Any],
    predicate: Callable[[str, str, str], bool],
    *,
    default: str,
) -> str:
    for obj in objs:
        for key, action, desc in _iter_bindings(obj):
            if predicate(key, action, desc):
                return key.split(",")[0].strip()
    return default


def _find_tree_row_index(tree: FolioTree, target: Path) -> int | None:
    want = norm_key(str(target))
    for idx, (entry, _depth, _parent) in enumerate(tree.rows):
        if norm_key(entry.path) == want:
            return idx
    return None


async def _mark_paths_in_tree(
    app: FolioApp,
    pilot: Any,
    targets: Sequence[Path],
) -> None:
    tree = app.query_one(FolioTree)

    def _all_present() -> bool:
        return all(_find_tree_row_index(tree, t) is not None for t in targets)

    await _wait_until(pilot, _all_present, desc=f"tree nodes {[t.name for t in targets]}")

    mark_key = _find_binding_key(
        (app, tree),
        lambda _k, a, _d: (
            "mark" in a.lower()
            and "bookmark" not in a.lower()
            and "clear" not in a.lower()
            and "unmark" not in a.lower()
        ),
        default="space",
    )
    tree.focus()
    await pilot.pause()

    for target in targets:
        idx = _find_tree_row_index(tree, target)
        assert idx is not None, f"Tree row for {target} vanished"
        tree.cursor = idx
        tree.refresh()
        await pilot.pause()
        await pilot.press(mark_key)
        await pilot.pause()

    legend = app.query_one("#key-legend", KeyLegendBar)
    expected_count = str(len(targets))
    await _wait_until(
        pilot,
        lambda: expected_count in _static_plain(legend) and "Copy" in _static_plain(legend),
        desc=f"key legend showing {expected_count} marked items (got {_static_plain(legend)!r})",
    )


async def _open_dual_split(app: FolioApp, pilot: Any) -> SecondaryFolderPane:
    dual_key = _find_binding_key(
        (app,),
        lambda _k, a, _d: "dual" in a.lower() or "split" in a.lower(),
        default="\\",
    )
    await pilot.press(dual_key)
    await pilot.pause()

    def _dual_visible() -> bool:
        panes = list(app.query(SecondaryFolderPane))
        if not panes:
            return False
        pane = panes[0]
        return bool(pane.display) and pane.styles.display != "none" and pane.size.width > 0

    await _wait_until(pilot, _dual_visible, desc=f"SecondaryFolderPane visible via key {dual_key!r}")
    return app.query_one(SecondaryFolderPane)


async def _open_compare_via_picker(
    app: FolioApp,
    pilot: Any,
    left_path: Path,
    right_path: Path,
) -> Any:
    from folio.compare_screen import ComparePickerModal, CompareScreen

    await pilot.press("C")
    await _wait_until(
        pilot,
        lambda: isinstance(app.screen, ComparePickerModal)
        and bool(app.screen.query("#cmp-left-input"))
        and bool(app.screen.query("#cmp-right-input")),
        desc="ComparePickerModal to open and mount inputs",
    )
    picker = app.screen
    picker.query_one("#cmp-left-input", Input).value = str(left_path)
    picker.query_one("#cmp-right-input", Input).value = str(right_path)
    await pilot.pause()
    await pilot.click("#cmp-start-btn")
    await _wait_until(
        pilot,
        lambda: isinstance(app.screen, CompareScreen)
        and bool(app.screen.query("#cmp-folder-table"))
        and bool(app.screen.query("#cmp-filter-input"))
        and bool(app.screen.query("#cmp-file-view")),
        desc="CompareScreen to launch and mount children from ComparePickerModal",
    )
    return app.screen


def _load_compare_modules() -> list[Any]:
    loaded: list[Any] = []
    for mod_info in pkgutil.iter_modules(folio.__path__):
        if mod_info.name.startswith("compare"):
            mod = importlib.import_module(f"folio.{mod_info.name}")
            loaded.append(mod)
    for name, mod in list(sys.modules.items()):
        if mod is not None and name.startswith("folio.compare") and mod not in loaded:
            loaded.append(mod)
    return loaded


def _patch_compare_fn(
    monkeypatch: pytest.MonkeyPatch,
    fn_name: str,
    wrapper_factory: Callable[[Callable[..., Any]], Callable[..., Any]],
) -> Callable[..., Any]:
    """Patch `fn_name` across all `folio.compare*` modules without assuming module layout."""
    mods = _load_compare_modules()
    orig: Callable[..., Any] | None = None
    targets: list[tuple[Any, str]] = []
    for mod in mods:
        obj = getattr(mod, fn_name, None)
        if callable(obj):
            if orig is None:
                orig = obj
            targets.append((mod, fn_name))
    assert orig is not None, f"Callable {fn_name!r} not found in folio.compare* modules"
    wrapped = wrapper_factory(orig)
    for mod, attr in targets:
        monkeypatch.setattr(mod, attr, wrapped)
    return orig


def _discover_max_text_bytes() -> int:
    for mod in _load_compare_modules():
        for attr in dir(mod):
            upper = attr.upper()
            if "MAX_TEXT" in upper and "BYTE" in upper:
                val = getattr(mod, attr, None)
                if isinstance(val, int) and 65536 <= val <= 32 * 1024 * 1024:
                    return val
    return 5 * 1024 * 1024


def _hit_text(hit: Any) -> str:
    parts = [
        str(getattr(hit, "text", "") or ""),
        str(getattr(hit, "help", "") or ""),
        str(getattr(hit, "match_display", "") or ""),
    ]
    return " ".join(parts)


async def _collect_palette_hits(app: FolioApp, query: str) -> list[Any]:
    provider = FolioCommands(app.screen)
    if hasattr(provider, "startup"):
        await provider.startup()
    hits: list[Any] = []
    async for hit in provider.search(query):
        hits.append(hit)
    return hits


def _try_symlink(target: Path, link_path: Path, *, target_is_directory: bool = False) -> bool:
    """Create a symlink if permitted by the OS, returning False on Windows without symlink privilege (F-8)."""
    if not hasattr(os, "symlink"):
        return False
    try:
        os.symlink(target, link_path, target_is_directory=target_is_directory)
        return True
    except (OSError, NotImplementedError):
        return False


def _sample_row_count(left: Path) -> int:
    return 5 if (left / "sym_link.txt").is_symlink() else 4


def _make_sample_folder_pair(tmp_path: Path) -> tuple[Path, Path]:
    ws = tmp_path / "ws"
    left = ws / "left_dir"
    right = ws / "right_dir"
    left.mkdir(parents=True)
    right.mkdir(parents=True)

    (left / "changed.txt").write_text("alpha\nold_val\n", encoding="utf-8")
    (right / "changed.txt").write_text("alpha\nnew_val_updated\n", encoding="utf-8")
    (left / "only_left.txt").write_text("left only\n", encoding="utf-8")
    (right / "only_right.txt").write_text("right only\n", encoding="utf-8")
    (left / "identical.txt").write_text("same content\n", encoding="utf-8")
    (right / "identical.txt").write_text("same content\n", encoding="utf-8")
    _try_symlink(left / "identical.txt", left / "sym_link.txt")
    return left, right


# ---------------------------------------------------------------------------
# R-CMPU-001: Smart compare launch
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_two_marked_folders_launch_compare(tmp_path: Path) -> None:
    """R-CMPU-001/1: Two marked folders launch folder CompareScreen directly on C."""
    from folio.compare_screen import ComparePickerModal, CompareScreen
    from folio.compare_widgets import CompareFolderTable

    ws = tmp_path / "ws"
    dir_a = ws / "release_a"
    dir_b = ws / "release_b"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "notes.txt").write_text("v1\n", encoding="utf-8")
    (dir_b / "notes.txt").write_text("v2_updated\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await _mark_paths_in_tree(app, pilot, [dir_a, dir_b])
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen from two marked folders",
        )
        assert not isinstance(app.screen, ComparePickerModal)
        table = app.screen.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "notes.txt" for r in table.rows),
            desc="notes.txt row populated in CompareFolderTable",
        )
        row = next(r for r in table.rows if r.rel_path == "notes.txt")
        assert row.status in {"diff_content", "diff_size"}


@pytest.mark.asyncio
async def test_two_marked_files_launch_direct_file_compare(tmp_path: Path) -> None:
    """R-CMPU-001/2: Two marked files launch direct file CompareScreen focused on #cmp-file-view."""
    from folio.compare_screen import ComparePickerModal, CompareScreen
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "alpha.txt"
    fb = ws / "beta.txt"
    fa.write_text("header\nvalue_one\n", encoding="utf-8")
    fb.write_text("header\nvalue_two\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await _mark_paths_in_tree(app, pilot, [fa, fb])
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen from two marked files",
        )
        assert not isinstance(app.screen, ComparePickerModal)
        file_view = app.screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: file_view.diff_result is not None,
            desc="direct file diff result to load",
        )
        assert app.focused is file_view
        plain = _static_plain(file_view)
        assert "value_one" in plain and "value_two" in plain


@pytest.mark.asyncio
async def test_dual_split_launches_folder_compare(tmp_path: Path) -> None:
    """R-CMPU-001/3: Active Dual Split folders launch folder CompareScreen directly on C."""
    from folio.compare_screen import ComparePickerModal, CompareScreen
    from folio.compare_widgets import CompareFolderTable

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "readme.txt").write_text("hello dual\n", encoding="utf-8")
    (ws / "sub_folder").mkdir()

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await _open_dual_split(app, pilot)
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen from active Dual Split panes",
        )
        assert not isinstance(app.screen, ComparePickerModal)
        table = app.screen.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "readme.txt" for r in table.rows),
            desc="Dual Split folder comparison rows populated",
        )


@pytest.mark.asyncio
async def test_picker_fallback_prefilled_and_submit(tmp_path: Path) -> None:
    """R-CMPU-001/4: Fallback C opens ComparePickerModal pre-filled with active folder and launches on submit."""
    from folio.compare_screen import ComparePickerModal, CompareScreen
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    ws = left.parent

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.pause()
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, ComparePickerModal),
            desc="ComparePickerModal fallback",
        )
        picker = app.screen
        left_inp = picker.query_one("#cmp-left-input", Input)
        right_inp = picker.query_one("#cmp-right-input", Input)
        assert app.focused is left_inp
        assert norm_key(left_inp.value) == norm_key(str(ws))

        left_inp.value = str(left)
        right_inp.value = str(right)
        await pilot.pause()
        await pilot.click("#cmp-start-btn")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen launched from ComparePickerModal submit",
        )
        table = app.screen.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "changed.txt" for r in table.rows),
            desc="folder rows after picker launch",
        )


@pytest.mark.asyncio
async def test_command_palette_exposes_compare_action(tmp_path: Path) -> None:
    """R-CMPU-001/5: Real CommandPalette (ctrl+p) exposes Compare via FolioCommands and launches it (F-11)."""
    from textual.command import CommandPalette
    from folio.compare_screen import ComparePickerModal, CompareScreen

    assert FolioCommands in FolioApp.COMMANDS
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "item.txt").write_text("x\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.pause(0.05)
        await pilot.press("ctrl+p")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CommandPalette),
            desc="CommandPalette open on ctrl+p",
        )
        await pilot.press(*"Compare folders")
        await pilot.pause(0.15)
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, (ComparePickerModal, CompareScreen)),
            desc="Compare UI opened from live CommandPalette",
        )


def test_resolve_compare_targets_priority_and_validation(tmp_path: Path) -> None:
    """R-CMPU-001/6: resolve_compare_targets honors priority and rejects invalid/symlink targets."""
    from folio.app import resolve_compare_targets

    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_c = tmp_path / "dir_c"
    dir_a.mkdir()
    dir_b.mkdir()
    dir_c.mkdir()
    file_a = tmp_path / "file_a.txt"
    file_b = tmp_path / "file_b.txt"
    file_a.write_text("a\n", encoding="utf-8")
    file_b.write_text("b\n", encoding="utf-8")
    sym_file = tmp_path / "sym_file.txt"
    has_sym = _try_symlink(file_a, sym_file)
    missing = tmp_path / "does_not_exist"

    # (1) Two marked dirs -> folder
    res, l_out, r_out = resolve_compare_targets(
        [str(dir_a), str(dir_b)],
        dual_open=False,
        pane_a_dir=str(dir_c),
        pane_b_dir=None,
        active_dir=str(dir_c),
    )
    assert res == "folder"
    assert norm_key(l_out) == norm_key(str(dir_a))
    assert norm_key(r_out) == norm_key(str(dir_b))

    # (2) Two marked files beat Dual Split -> file
    res, l_out, r_out = resolve_compare_targets(
        [str(file_a), str(file_b)],
        dual_open=True,
        pane_a_dir=str(dir_a),
        pane_b_dir=str(dir_b),
        active_dir=str(dir_c),
    )
    assert res == "file"
    assert norm_key(l_out) == norm_key(str(file_a))
    assert norm_key(r_out) == norm_key(str(file_b))

    # (3) Mixed 1 file + 1 dir -> mismatch
    res, _, _ = resolve_compare_targets(
        [str(file_a), str(dir_a)],
        dual_open=True,
        pane_a_dir=str(dir_a),
        pane_b_dir=str(dir_b),
        active_dir=str(dir_c),
    )
    assert res == "mismatch"

    # (4) Vanished or symlinked marked item never launches broken folder/file compare
    res_missing, _, _ = resolve_compare_targets(
        [str(file_a), str(missing)],
        dual_open=False,
        pane_a_dir=str(dir_a),
        pane_b_dir=None,
        active_dir=str(dir_c),
    )
    assert res_missing in {"mismatch", "picker"}

    if has_sym:
        res_sym, _, _ = resolve_compare_targets(
            [str(file_a), str(sym_file)],
            dual_open=False,
            pane_a_dir=str(dir_a),
            pane_b_dir=None,
            active_dir=str(dir_c),
        )
        assert res_sym in {"mismatch", "picker"}

    # (5) Dual Split active with 2 valid dirs and no 2 marked items -> folder
    res, l_out, r_out = resolve_compare_targets(
        [],
        dual_open=True,
        pane_a_dir=str(dir_a),
        pane_b_dir=str(dir_b),
        active_dir=str(dir_c),
    )
    assert res == "folder"
    assert norm_key(l_out) == norm_key(str(dir_a))
    assert norm_key(r_out) == norm_key(str(dir_b))

    # (6) Dual Split with invalid pane_b_dir -> falls back cleanly to picker
    res, _, _ = resolve_compare_targets(
        [],
        dual_open=True,
        pane_a_dir=str(dir_a),
        pane_b_dir=str(missing),
        active_dir=str(dir_c),
    )
    assert res == "picker"

    # (7) Single pane, no 2 marked items -> picker pre-filled with active_dir
    res, l_out, _ = resolve_compare_targets(
        [],
        dual_open=False,
        pane_a_dir=str(dir_a),
        pane_b_dir=None,
        active_dir=str(dir_c),
    )
    assert res == "picker"
    assert norm_key(l_out) == norm_key(str(dir_c))


# ---------------------------------------------------------------------------
# R-CMPU-002: Launch guards and picker hostile-path validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_compare_blocked_when_modal_active(tmp_path: Path) -> None:
    """R-CMPU-002/1: C shortcut is blocked while any ModalScreen is active."""
    from folio.compare_screen import ComparePickerModal, CompareScreen

    ws = tmp_path / "ws"
    ws.mkdir()

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.pause()
        app.push_screen(HelpModal())
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, ModalScreen),
            desc="HelpModal mounted",
        )
        depth_before = len(app.screen_stack)
        modal_before = app.screen
        await pilot.press("C")
        await pilot.pause(0.1)
        assert app.screen is modal_before
        assert len(app.screen_stack) == depth_before
        assert not isinstance(app.screen, (CompareScreen, ComparePickerModal))
        # Direct programmatic action_compare() invocation must also respect the modal guard
        app.action_compare()
        await pilot.pause(0.05)
        assert app.screen is modal_before
        assert len(app.screen_stack) == depth_before


@pytest.mark.asyncio
async def test_compare_blocked_when_filter_input_focused(tmp_path: Path) -> None:
    """R-CMPU-002/2: C shortcut is blocked while '/' filter Input has focus."""
    from folio.compare_screen import ComparePickerModal, CompareScreen

    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "Camera.txt").write_text("x\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await _wait_until(pilot, lambda: app.focused is not None, desc="FolioTree mounted and focused")
        await pilot.pause(0.05)
        await pilot.press("/")
        await _wait_until(
            pilot,
            lambda: isinstance(app.focused, Input),
            desc="'/' filter Input to receive focus",
        )
        depth_before = len(app.screen_stack)
        await pilot.press("C")
        await pilot.pause(0.1)
        assert len(app.screen_stack) == depth_before
        assert not isinstance(app.screen, (CompareScreen, ComparePickerModal))
        assert isinstance(app.focused, Input)
        # Direct programmatic action_compare() invocation must also respect the Input focus guard
        app.action_compare()
        await pilot.pause(0.05)
        assert len(app.screen_stack) == depth_before
        assert not isinstance(app.screen, (CompareScreen, ComparePickerModal))


@pytest.mark.asyncio
async def test_picker_modal_rejects_empty_missing_nul_and_mismatch(tmp_path: Path) -> None:
    """R-CMPU-002/3: ComparePickerModal rejects empty, missing/ANSI, NUL, and file-vs-folder paths inline."""
    from folio.compare_screen import ComparePickerModal

    ws = tmp_path / "ws"
    dir_a = ws / "dir_a"
    dir_a.mkdir(parents=True)
    file_a = ws / "file_a.txt"
    file_a.write_text("keep_intact\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        await pilot.pause()
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, ComparePickerModal),
            desc="ComparePickerModal open",
        )
        picker = app.screen
        left_inp = picker.query_one("#cmp-left-input", Input)
        right_inp = picker.query_one("#cmp-right-input", Input)
        err_widget = picker.query_one("#cmp-picker-error", Static)

        invalid_cases = [
            ("empty", "", ""),
            ("missing_ansi", str(ws / "no\x1b[31msuch_dir"), str(dir_a)),
            ("nul", str(dir_a) + "\x00evil", str(dir_a)),
            ("mismatch", str(file_a), str(dir_a)),
        ]
        for label, left_val, right_val in invalid_cases:
            left_inp.value = left_val
            right_inp.value = right_val
            await pilot.pause()
            await pilot.click("#cmp-start-btn")
            await pilot.pause()
            assert isinstance(app.screen, ComparePickerModal), (
                f"Picker dismissed on invalid case {label!r}"
            )
            err_text = _static_plain(err_widget).strip()
            assert err_text, f"Expected non-empty inline error for case {label!r}"
            assert "\x1b" not in err_text, f"Unsanitized ESC in error for {label!r}: {err_text!r}"
            assert "\x00" not in err_text, f"Unsanitized NUL in error for {label!r}: {err_text!r}"
            assert "\n" not in err_text, f"Multi-line error for {label!r}: {err_text!r}"

        assert file_a.read_text(encoding="utf-8") == "keep_intact\n"
        await pilot.press("escape")
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, ComparePickerModal),
            desc="ComparePickerModal dismissed on Esc",
        )


def test_validate_compare_pair_hostile_inputs(tmp_path: Path) -> None:
    """R-CMPU-002/4: validate_compare_pair rejects empty, missing, NUL, special, and mismatched paths."""
    from folio.compare_screen import validate_compare_pair

    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()
    file_a = tmp_path / "file_a.txt"
    file_b = tmp_path / "file_b.txt"
    file_a.write_text("a\n", encoding="utf-8")
    file_b.write_text("b\n", encoding="utf-8")

    # Empty / whitespace
    assert validate_compare_pair("", str(dir_b))[:3] == (None, None, None)
    assert validate_compare_pair("   ", str(dir_b))[3]

    # Missing with ANSI payload -> sanitized single-line error
    l_abs, r_abs, kind, err = validate_compare_pair(
        str(tmp_path / "missing\x1b[31m\nline2"),
        str(dir_b),
    )
    assert (l_abs, r_abs, kind) == (None, None, None)
    assert err and "\x1b" not in err and "\n" not in err

    # NUL byte path
    l_abs, r_abs, kind, err = validate_compare_pair(str(dir_a) + "\x00x", str(dir_b))
    assert (l_abs, r_abs, kind) == (None, None, None)
    assert err and "\x00" not in err

    # File vs folder mismatch (T-507)
    l_abs, r_abs, kind, err = validate_compare_pair(str(file_a), str(dir_b))
    assert (l_abs, r_abs, kind) == (None, None, None)
    assert err and ("file" in err.lower() or "folder" in err.lower() or "mismatch" in err.lower())

    # Special FIFO refused without hanging or raising
    fifo_path = tmp_path / "named_pipe"
    if hasattr(os, "mkfifo"):
        os.mkfifo(fifo_path)
        l_abs, r_abs, kind, err = validate_compare_pair(str(fifo_path), str(file_b))
        assert (l_abs, r_abs, kind) == (None, None, None)
        assert err

    # Valid folder pair
    l_abs, r_abs, kind, err = validate_compare_pair(str(dir_a), str(dir_b))
    assert kind == "folder" and err is None
    assert l_abs and r_abs and norm_key(l_abs) == norm_key(str(dir_a))

    # Valid file pair
    l_abs, r_abs, kind, err = validate_compare_pair(str(file_a), str(file_b))
    assert kind == "file" and err is None
    assert l_abs and r_abs and norm_key(l_abs) == norm_key(str(file_a))


# ---------------------------------------------------------------------------
# R-CMPU-003: Progressive background folder scan, cancellation, generation guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_folder_compare_runs_off_ui_thread_and_populates_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-003/1: Folder compare executes off the UI thread and populates #cmp-folder-table."""
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    worker_threads: list[threading.Thread] = []

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def _spy(*args: Any, **kwargs: Any) -> Any:
            worker_threads.append(threading.current_thread())
            return orig(*args, **kwargs)

        return _spy

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        want_n = _sample_row_count(left)
        await _wait_until(
            pilot,
            lambda: len(table.rows) >= want_n,
            desc="folder compare rows populated",
        )
        assert worker_threads, "compare_folders was never called"
        assert all(t is not threading.main_thread() for t in worker_threads), (
            "compare_folders ran on main UI thread instead of background worker"
        )
        rels = {r.rel_path for r in table.rows}
        expected_rels = {"changed.txt", "only_left.txt", "only_right.txt", "identical.txt"}
        if want_n == 5:
            expected_rels.add("sym_link.txt")
        assert expected_rels <= rels


@pytest.mark.asyncio
async def test_escape_cancels_inflight_scan_without_closing_screen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-003/2: First Esc cancels an in-flight folder scan via cancel_event without closing CompareScreen."""
    from folio.compare_screen import CompareScreen

    left, right = _make_sample_folder_pair(tmp_path)
    started = threading.Event()
    cancelled_seen = threading.Event()
    captured_events: list[threading.Event] = []

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def _slow_scan(*args: Any, **kwargs: Any) -> Any:
            ev = kwargs.get("cancel_event")
            if ev is None:
                for a in args:
                    if isinstance(a, threading.Event):
                        ev = a
                        break
            assert isinstance(ev, threading.Event), "CompareScreen must pass a threading.Event cancel_event"
            captured_events.append(ev)
            started.set()
            if ev.wait(timeout=5.0):
                cancelled_seen.set()
            return orig(*args, **kwargs)

        return _slow_scan

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        await _open_compare_via_picker(app, pilot, left, right)
        await _wait_until(pilot, started.is_set, desc="in-flight scan worker to start")

        # First Esc cancels worker without closing CompareScreen
        await pilot.press("escape")
        await _wait_until(pilot, cancelled_seen.is_set, desc="cancel_event to be set by Esc")
        assert captured_events[0].is_set()
        await pilot.pause(0.1)
        assert isinstance(app.screen, CompareScreen), (
            "First Esc closed CompareScreen instead of only cancelling in-flight scan"
        )

        # Second Esc dismisses CompareScreen cleanly
        await pilot.press("escape")
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, CompareScreen),
            desc="CompareScreen dismissed on second Esc",
        )


@pytest.mark.asyncio
async def test_stale_generation_worker_result_discarded_after_mode_switch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-003/3: Superseded generation worker result finishing late is discarded (T-510)."""
    from folio.compare_folder import compare_folders as real_compare_folders
    from folio.compare_widgets import CompareFolderTable

    ws = tmp_path / "ws"
    left = ws / "l"
    right = ws / "r"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "real.txt").write_text("x\n", encoding="utf-8")

    # Precompute genuine FolderCompareResult payloads via real engine
    stale_l = tmp_path / "stale_l"
    stale_r = tmp_path / "stale_r"
    stale_l.mkdir()
    stale_r.mkdir()
    (stale_l / "STALE_GEN1_ROW.txt").write_text("stale\n", encoding="utf-8")
    stale_result = real_compare_folders(str(stale_l), str(stale_r))

    fresh_l = tmp_path / "fresh_l"
    fresh_r = tmp_path / "fresh_r"
    fresh_l.mkdir()
    fresh_r.mkdir()
    (fresh_l / "FRESH_GEN2_ROW.txt").write_text("fresh\n", encoding="utf-8")
    fresh_result = real_compare_folders(str(fresh_l), str(fresh_r))

    gen1_started = threading.Event()
    release_gen1 = threading.Event()
    gen1_finished = threading.Event()
    gen2_started = threading.Event()
    call_idx = 0
    lock = threading.Lock()

    def _wrap(_orig: Callable[..., Any]) -> Callable[..., Any]:
        def _controlled(*_args: Any, **_kwargs: Any) -> Any:
            nonlocal call_idx
            with lock:
                call_idx += 1
                my_call = call_idx
            if my_call == 1:
                gen1_started.set()
                # Deliberately ignore cancel_event to simulate a late worker completing I/O
                release_gen1.wait(timeout=5.0)
                gen1_finished.set()
                return stale_result
            gen2_started.set()
            return fresh_result

        return _controlled

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        await _wait_until(pilot, gen1_started.is_set, desc="generation 1 scan to start")

        # Rapidly switch mode to trigger generation 2 while generation 1 is blocked
        await pilot.press("m")
        await _wait_until(pilot, gen2_started.is_set, desc="generation 2 scan to start")

        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "FRESH_GEN2_ROW.txt" for r in table.rows),
            desc="generation 2 rows applied",
        )

        # Now release generation 1 so it finishes AFTER generation 2
        release_gen1.set()
        await _wait_until(pilot, gen1_finished.is_set, desc="generation 1 thread exit")
        await pilot.pause(0.2)

        rels = [r.rel_path for r in table.rows]
        assert "FRESH_GEN2_ROW.txt" in rels
        assert "STALE_GEN1_ROW.txt" not in rels, (
            f"Stale generation 1 result overwrote generation 2 rows: {rels}"
        )


@pytest.mark.asyncio
async def test_unmount_cancels_active_worker_cleanly_without_errors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-003/4: Unmounting CompareScreen mid-scan cancels worker and drops late callbacks cleanly."""
    from folio.compare_folder import compare_folders as real_compare_folders
    from folio.compare_screen import CompareScreen

    left, right = _make_sample_folder_pair(tmp_path)
    precomputed = real_compare_folders(str(left), str(right))

    started = threading.Event()
    unmounted = threading.Event()
    worker_done = threading.Event()
    cancel_events: list[threading.Event] = []
    worker_errors: list[BaseException] = []

    def _wrap(_orig: Callable[..., Any]) -> Callable[..., Any]:
        def _blocked(*args: Any, **kwargs: Any) -> Any:
            try:
                ev = kwargs.get("cancel_event")
                if ev is None:
                    for a in args:
                        if isinstance(a, threading.Event):
                            ev = a
                            break
                if isinstance(ev, threading.Event):
                    cancel_events.append(ev)
                started.set()
                unmounted.wait(timeout=5.0)
                return precomputed
            except BaseException as exc:  # pragma: no cover - captured for assertion
                worker_errors.append(exc)
                raise
            finally:
                worker_done.set()

        return _blocked

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        await _wait_until(pilot, started.is_set, desc="active scan worker started")

        # Dismiss directly while worker is still running (simulates forced unmount)
        screen.dismiss(False)
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, CompareScreen),
            desc="CompareScreen unmounted",
        )
        await _wait_until(
            pilot,
            lambda: bool(cancel_events) and cancel_events[0].is_set(),
            desc="unmount to signal active folder worker cancel_event",
        )

        # Release worker AFTER unmount so late callback runs against closed screen
        unmounted.set()
        await _wait_until(pilot, worker_done.is_set, desc="worker thread completion after unmount")
        await pilot.pause(0.15)
        assert worker_errors == [], f"Worker raised error after unmount: {worker_errors}"


# ---------------------------------------------------------------------------
# R-CMPU-004: Option A symmetric folder table, responsive tucking, sanitization
# ---------------------------------------------------------------------------


def test_compute_folder_columns_breakpoints_and_invariant() -> None:
    """R-CMPU-004/1: compute_folder_columns matches T-501 and preserves zero-overflow invariant."""
    from folio.compare_widgets import WIDE_MTIME_SIDE_MIN, compute_folder_columns

    assert compute_folder_columns(150) == (67, 10, 42, 9, 12)
    assert compute_folder_columns(120) == (52, 10, 39, 9, 0)
    assert compute_folder_columns(53) == (19, 10, 6, 9, 0)
    assert compute_folder_columns(52) == (18, 10, 16, 0, 0)
    assert compute_folder_columns(40) == (12, 10, 10, 0, 0)

    for w in range(30, 221):
        side_w, stat_w, name_w, size_w, mtime_w = compute_folder_columns(w)
        assert side_w * 2 + stat_w + 5 <= max(w, 40), (
            f"Total width overflow at w={w}: {(side_w, stat_w, name_w, size_w, mtime_w)}"
        )
        used_side = 2 + name_w + (1 + size_w if size_w else 0) + (1 + mtime_w if mtime_w else 0)
        assert used_side <= side_w, (
            f"Side overflow at w={w}: used={used_side} > side_w={side_w}"
        )
        if side_w >= WIDE_MTIME_SIDE_MIN:
            assert mtime_w == 12
        else:
            assert mtime_w == 0


@pytest.mark.asyncio
async def test_wide_150x44_folder_table_shows_modified_and_badges(tmp_path: Path) -> None:
    """R-CMPU-004/2: Wide 150x44 CompareScreen renders MODIFIED dates, badges, and zero overflow."""
    from folio.compare_widgets import (
        CompareFolderTable,
        CompareHeaderBar,
        format_compare_mtime,
    )

    left, right = _make_sample_folder_pair(tmp_path)
    expected_mtime = format_compare_mtime(os.stat(left / "changed.txt").st_mtime)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(150, 44)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        header = screen.query_one("#cmp-header", CompareHeaderBar)
        await _wait_until(pilot, lambda: len(table.rows) >= _sample_row_count(left), desc="folder rows at 150x44")
        await pilot.pause()

        table_plain = _assert_zero_overflow(table, "CompareFolderTable@150x44")
        _assert_zero_overflow(header, "CompareHeaderBar@150x44")

        assert expected_mtime in table_plain, (
            f"Expected formatted MODIFIED date {expected_mtime!r} in wide 150x44 table:\n{table_plain}"
        )
        assert "DIFF" in table_plain
        assert "LEFT" in table_plain
        assert "RGHT" in table_plain
        assert "SAME" in table_plain


@pytest.mark.asyncio
async def test_laptop_120x34_folder_table_tucks_modified_zero_overflow(tmp_path: Path) -> None:
    """R-CMPU-004/3: Laptop 120x34 CompareScreen tucks MODIFIED dates with cell_len <= content_w."""
    from folio.compare_widgets import (
        CompareFolderTable,
        CompareHeaderBar,
        format_compare_mtime,
    )

    left, right = _make_sample_folder_pair(tmp_path)
    expected_mtime = format_compare_mtime(os.stat(left / "changed.txt").st_mtime)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(120, 34)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        header = screen.query_one("#cmp-header", CompareHeaderBar)
        await _wait_until(pilot, lambda: len(table.rows) >= _sample_row_count(left), desc="folder rows at 120x34")
        await pilot.pause()

        table_plain = _assert_zero_overflow(table, "CompareFolderTable@120x34")
        _assert_zero_overflow(header, "CompareHeaderBar@120x34")

        assert "MODIFIED" not in table_plain.upper(), (
            f"MODIFIED column header should be tucked at 120 cols:\n{table_plain}"
        )
        assert expected_mtime not in table_plain, (
            f"MODIFIED timestamp {expected_mtime!r} should be tucked at 120 cols:\n{table_plain}"
        )
        assert "changed.txt" in table_plain
        assert "DIFF" in table_plain

        # Resize wider then narrower to verify CompareHeaderBar & table resize cleanly
        await pilot.resize_terminal(150, 44)
        await pilot.pause()
        wide_plain = _assert_zero_overflow(table, "CompareFolderTable@resized150")
        _assert_zero_overflow(header, "CompareHeaderBar@resized150")
        assert expected_mtime in wide_plain

        await pilot.resize_terminal(120, 34)
        await pilot.pause()
        narrow_plain = _assert_zero_overflow(table, "CompareFolderTable@resized120")
        _assert_zero_overflow(header, "CompareHeaderBar@resized120")
        assert expected_mtime not in narrow_plain


@pytest.mark.asyncio
async def test_hostile_ansi_osc_filename_sanitized_in_folder_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-004/4: Hostile ANSI/OSC filenames render with zero ESC/BEL control bytes (T-504, F-8)."""
    from folio.compare_folder import FolderCompareResult, FolderCompareRow
    from folio.compare_widgets import CompareFolderTable, CompareHeaderBar

    ws = tmp_path / "ws"
    left = ws / "left"
    right = ws / "right"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    if os.name != "nt":
        (left / "a\x1b[31mb.txt").write_text("ansi payload\n", encoding="utf-8")
        (left / "c\x1b]0;pwn\x07d.txt").write_text("osc payload\n", encoding="utf-8")
    else:
        # Windows NTFS rejects 0x00..0x1F in filenames; inject hostile rows through compare_folders seam (F-8)
        def _inject_hostile(orig: Callable[..., Any]) -> Callable[..., Any]:
            def _wrapped(*args: Any, **kwargs: Any) -> FolderCompareResult:
                base = orig(*args, **kwargs)
                rows = (
                    FolderCompareRow(
                        rel_path="a\x1b[31mb.txt",
                        status="left_only",
                        phase="meta-0B",
                        left_path=str(left / "a\x1b[31mb.txt"),
                        right_path=None,
                        left_size=13,
                        right_size=None,
                        left_mtime=1734000000.0,
                        right_mtime=None,
                        left_kind="file",
                        right_kind=None,
                    ),
                    FolderCompareRow(
                        rel_path="c\x1b]0;pwn\x07d.txt",
                        status="left_only",
                        phase="meta-0B",
                        left_path=str(left / "c\x1b]0;pwn\x07d.txt"),
                        right_path=None,
                        left_size=12,
                        right_size=None,
                        left_mtime=1734000000.0,
                        right_mtime=None,
                        left_kind="file",
                        right_kind=None,
                    ),
                )
                return dataclasses.replace(
                    base,
                    rows=rows,
                    counts={**base.counts, "all": 2, "left_only": 2},
                )

            return _wrapped

        _patch_compare_fn(monkeypatch, "compare_folders", _inject_hostile)

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(120, 34)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        header = screen.query_one("#cmp-header", CompareHeaderBar)
        await _wait_until(pilot, lambda: len(table.rows) >= 2, desc="hostile filename rows loaded")
        await pilot.pause()

        table_plain = _assert_zero_overflow(table, "CompareFolderTable@hostile")
        header_plain = _assert_zero_overflow(header, "CompareHeaderBar@hostile")

        assert "\x1b" not in table_plain, f"Raw ESC leaked into table render: {table_plain!r}"
        assert "\x07" not in table_plain, f"Raw BEL leaked into table render: {table_plain!r}"
        assert "\x1b" not in header_plain, f"Raw ESC leaked into header render: {header_plain!r}"
        # Confirm sanitized filenames are still visibly displayed (not silently dropped)
        assert "b.txt" in table_plain and "d.txt" in table_plain


# ---------------------------------------------------------------------------
# R-CMPU-005: Status filter chips, inline filter, mode cycling, re-compare
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_status_filter_keys_1_to_6_without_rescan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-005/1: Keys 1..6 filter rows deterministically without re-calling compare_folders."""
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    scan_calls = 0

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def _count(*args: Any, **kwargs: Any) -> Any:
            nonlocal scan_calls
            scan_calls += 1
            return orig(*args, **kwargs)

        return _count

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        want_n = _sample_row_count(left)
        await _wait_until(pilot, lambda: len(table.rows) == want_n, desc="initial folder rows")
        assert scan_calls == 1

        all_expected = {"changed.txt", "only_left.txt", "only_right.txt", "identical.txt"}
        link_expected: set[str] = set()
        if want_n == 5:
            all_expected.add("sym_link.txt")
            link_expected.add("sym_link.txt")
        checks = [
            ("2", {"changed.txt"}),
            ("3", {"only_left.txt"}),
            ("4", {"only_right.txt"}),
            ("5", {"identical.txt"}),
            ("6", link_expected),
            ("1", all_expected),
        ]
        for key, expected in checks:
            await pilot.press(key)
            await pilot.pause()
            got = {r.rel_path for r in table.rows}
            assert got == expected, f"Filter key {key!r} expected {expected}, got {got}"

        assert scan_calls == 1, f"Filter keys re-ran compare_folders ({scan_calls} calls)"


@pytest.mark.asyncio
async def test_header_filter_chip_click_filters_without_rescan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-005/2: Clicking a header filter chip updates filter without re-scanning disk."""
    from folio.compare_widgets import CompareFolderTable, CompareHeaderBar

    left, right = _make_sample_folder_pair(tmp_path)
    scan_calls = 0

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def _count(*args: Any, **kwargs: Any) -> Any:
            nonlocal scan_calls
            scan_calls += 1
            return orig(*args, **kwargs)

        return _count

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        header = screen.query_one("#cmp-header", CompareHeaderBar)
        await _wait_until(pilot, lambda: len(table.rows) == _sample_row_count(left), desc="initial rows loaded")
        assert scan_calls == 1

        diff_spans = [
            s for s in header._action_spans if s[3] == "filter" and s[4] == "diff"
        ]
        assert diff_spans, f"No clickable 'diff' filter span recorded in {header._action_spans}"
        line_y, x0, x1, _act, _val = diff_spans[0]
        assert x1 > x0

        pad_left = header.content_region.x - header.region.x
        pad_top = header.content_region.y - header.region.y
        click_x = pad_left + x0 + max(0, (x1 - x0) // 2)
        click_y = pad_top + line_y
        await pilot.click(header, offset=(click_x, click_y))
        await pilot.pause()

        assert {r.rel_path for r in table.rows} == {"changed.txt"}
        assert scan_calls == 1


@pytest.mark.asyncio
async def test_inline_slash_filter_substring_and_shortcut_suppression(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-005/3: '/' focuses #cmp-filter-input, filters substring, suppresses 1-6/m/r/E, and Esc exits."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    scan_calls = 0

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        def _count(*args: Any, **kwargs: Any) -> Any:
            nonlocal scan_calls
            scan_calls += 1
            return orig(*args, **kwargs)

        return _count

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        filter_inp = screen.query_one("#cmp-filter-input", Input)
        await _wait_until(pilot, lambda: len(table.rows) == _sample_row_count(left), desc="initial rows loaded")
        assert scan_calls == 1

        await pilot.press("/")
        await _wait_until(
            pilot,
            lambda: app.focused is filter_inp,
            desc="#cmp-filter-input focused on '/'",
        )

        # Press shortcut keys while filter input is focused: must type text, not trigger actions
        for ch in ("2", "m", "r", "E"):
            await pilot.press(ch)
        await pilot.pause()
        assert isinstance(app.screen, CompareScreen), "E opened export modal while filter Input had focus"
        assert scan_calls == 1, "m or r triggered re-compare while filter Input had focus"
        assert "2mrE" in filter_inp.value
        # Direct action_set_filter invocation while filter Input has focus must also be suppressed
        screen.action_set_filter("diff")
        await pilot.pause()
        assert screen.active_filter == "all"

        # Now filter by real case-insensitive substring
        filter_inp.value = "ONLY_LEFT"
        await pilot.pause()
        assert {r.rel_path for r in table.rows} == {"only_left.txt"}

        # Esc exits filter input back to table without closing CompareScreen
        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, CompareScreen)
        assert app.focused is table


@pytest.mark.asyncio
async def test_mode_cycle_and_refresh_recompare(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-005/4: 'm' cycles fast -> content -> size_only -> fast and 'r' re-compares disk."""
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    modes_seen: list[str | None] = []

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(orig)

        def _spy(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            opts = bound.arguments.get("options")
            modes_seen.append(getattr(opts, "mode", None) if opts is not None else "fast")
            return orig(*args, **kwargs)

        return _spy

    _patch_compare_fn(monkeypatch, "compare_folders", _wrap)

    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(pilot, lambda: len(modes_seen) == 1 and len(table.rows) == _sample_row_count(left), desc="initial fast scan")
        assert modes_seen[-1] == "fast"

        for idx, expected_mode in enumerate(("content", "size_only", "fast"), start=2):
            await pilot.press("m")
            await _wait_until(
                pilot,
                lambda n=idx: len(modes_seen) >= n,
                desc=f"mode cycle #{idx} ({expected_mode})",
            )
            assert modes_seen[-1] == expected_mode

        # Add a new file on disk and verify 'r' refreshes
        (left / "added_live.txt").write_text("fresh\n", encoding="utf-8")
        await pilot.press("r")
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "added_live.txt" for r in table.rows),
            desc="added_live.txt discovered after pressing 'r'",
        )
        assert len(modes_seen) >= 5


@pytest.mark.asyncio
async def test_empty_filter_match_clamps_cursor_safely(tmp_path: Path) -> None:
    """R-CMPU-005/5: Empty filter match set clamps cursor cleanly without crashing."""
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    app = _make_app(tmp_path, left.parent)
    async with app.run_test(size=(140, 38)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        filter_inp = screen.query_one("#cmp-filter-input", Input)
        await _wait_until(pilot, lambda: len(table.rows) == _sample_row_count(left), desc="initial rows loaded")

        await pilot.press("/")
        filter_inp.value = "__definitely_no_matching_file_999__"
        await pilot.pause()
        await pilot.press("escape")
        await pilot.pause()

        assert len(table.rows) == 0
        assert table.cursor == 0
        assert table.selected_row() is None

        # Navigation on empty table must not raise
        table.move_cursor(5)
        table.move_cursor(-5)
        table.page_move(1)
        table.jump_first()
        table.jump_last()
        await pilot.press("down", "up", "enter")
        await pilot.pause()
        assert table.selected_row() is None
        _assert_zero_overflow(table, "CompareFolderTable@empty")


def test_filter_folder_rows_ui_link_error_and_query(tmp_path: Path) -> None:
    """R-CMPU-005/6: filter_folder_rows_ui handles link_error bucket and case-insensitive substring (T-502)."""
    from folio.compare_folder import compare_folders
    from folio.compare_widgets import filter_folder_rows_ui

    left, right = _make_sample_folder_pair(tmp_path)
    res = compare_folders(str(left), str(right))
    by_rel = {r.rel_path: r for r in res.rows}
    diff_row = by_rel["changed.txt"]
    same_row = by_rel["identical.txt"]
    link_row = by_rel.get("sym_link.txt") or dataclasses.replace(
        diff_row, rel_path="sym_link.txt", status="link", phase="link", is_link=True
    )
    error_row = dataclasses.replace(diff_row, rel_path="broken_perm.txt", status="error")

    rows = [diff_row, link_row, error_row, same_row]
    link_err = filter_folder_rows_ui(rows, kind="link_error", query="")
    assert link_err == (link_row, error_row)

    link_err_q = filter_folder_rows_ui(rows, kind="link_error", query="BROKEN")
    assert link_err_q == (error_row,)

    diff_only = filter_folder_rows_ui(rows, kind="diff", query="")
    assert diff_only == (diff_row,)

    same_only = filter_folder_rows_ui(rows, kind="same", query="IDENT")
    assert same_only == (same_row,)


# ---------------------------------------------------------------------------
# R-CMPU-006: Side-by-Side & Unified text diff + viewport-lazy spans
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_enter_drills_into_side_by_side_text_diff(tmp_path: Path) -> None:
    """R-CMPU-006/1: Enter on a changed text file row drills into full-width Side-by-Side diff."""
    from folio.compare_widgets import CompareFileDiffView, CompareFolderTable

    ws = tmp_path / "ws"
    left = ws / "l"
    right = ws / "r"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "app.py").write_text("def greet():\n    return 'old_greeting'\n", encoding="utf-8")
    (right / "app.py").write_text("def greet():\n    return 'new_greeting'\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        file_view = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: any(r.rel_path == "app.py" for r in table.rows),
            desc="app.py row loaded",
        )
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: file_view.diff_result is not None and file_view.display,
            desc="Side-by-Side text diff loaded",
        )
        assert file_view.view_mode == "split"
        assert file_view.diff_result.status == "ok"
        plain = _assert_zero_overflow(file_view, "CompareFileDiffView@split")
        assert "old_greeting" in plain and "new_greeting" in plain


@pytest.mark.asyncio
async def test_u_toggles_cached_unified_diff_view(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-006/2: 'u' toggles cached Unified view without recomputing format_unified_diff in render()."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "a.py"
    fb = ws / "b.py"
    fa.write_text("line1\nold_body\nline3\n", encoding="utf-8")
    fb.write_text("line1\nnew_body\nline3\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        file_view = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: file_view.diff_result is not None and len(file_view._unified_lines) > 0,
            desc="initial diff and cached unified lines",
        )
        assert file_view.view_mode == "split"

        # After set_file_diff has populated cache, render() in unified mode must NOT call format_unified_diff
        render_calls = 0

        def _forbid_in_render(orig: Callable[..., Any]) -> Callable[..., Any]:
            def _trap(*args: Any, **kwargs: Any) -> Any:
                nonlocal render_calls
                render_calls += 1
                return orig(*args, **kwargs)

            return _trap

        _patch_compare_fn(monkeypatch, "format_unified_diff", _forbid_in_render)

        await pilot.press("u")
        await pilot.pause()
        assert file_view.view_mode == "unified"
        plain = _assert_zero_overflow(file_view, "CompareFileDiffView@unified")
        assert "@@" in plain or ("-old_body" in plain and "+new_body" in plain)
        assert "old_body" in plain and "new_body" in plain
        assert render_calls == 0, "format_unified_diff was recomputed inside render() instead of cached"

        # Toggle back to split
        await pilot.press("u")
        await pilot.pause()
        assert file_view.view_mode == "split"
        assert 0 <= file_view.cursor_row < len(file_view.diff_result.lines)


@pytest.mark.asyncio
async def test_w_i_l_toggles_rediff_options(tmp_path: Path) -> None:
    """R-CMPU-006/3: w (whitespace), i (case), and l (EOL) toggle re-diff options accurately."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()

    # 1) Whitespace toggle (w)
    ws_a = ws / "ws_a.txt"
    ws_b = ws / "ws_b.txt"
    ws_a.write_text("alpha   beta\n", encoding="utf-8")
    ws_b.write_text("alpha beta\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, ws_a, ws_b)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="ws initial diff")
        assert fv.diff_result.status == "ok" and len(fv.diff_result.hunks) >= 1
        await pilot.press("w")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.diff_result.status == "identical",
            desc="ws toggle to identical",
        )
        await pilot.press("w")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.diff_result.status == "ok",
            desc="ws toggle back to ok",
        )

    # 2) Case toggle (i)
    ci_a = ws / "ci_a.txt"
    ci_b = ws / "ci_b.txt"
    ci_a.write_text("Hello World\n", encoding="utf-8")
    ci_b.write_text("hello world\n", encoding="utf-8")

    app2 = _make_app(tmp_path, ws)
    async with app2.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app2, pilot, ci_a, ci_b)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="case initial diff")
        assert fv.diff_result.status == "ok" and len(fv.diff_result.hunks) >= 1
        await pilot.press("i")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.diff_result.status == "identical",
            desc="case toggle to identical",
        )

    # 3) EOL toggle (l)
    eol_a = ws / "eol_a.txt"
    eol_b = ws / "eol_b.txt"
    eol_a.write_bytes(b"line1\r\nline2\r\n")
    eol_b.write_bytes(b"line1\nline2\n")

    app3 = _make_app(tmp_path, ws)
    async with app3.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app3, pilot, eol_a, eol_b)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="eol initial diff")
        first_status = fv.diff_result.status
        assert first_status in {"ok", "identical"}
        await pilot.press("l")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.diff_result.status != first_status,
            desc="eol toggle flipping status",
        )
        assert {first_status, fv.diff_result.status} == {"ok", "identical"}
        await pilot.press("l")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.diff_result.status == first_status,
            desc="eol toggle flipping back",
        )


@pytest.mark.asyncio
async def test_large_3000_line_replace_viewport_lazy_spans(tmp_path: Path) -> None:
    """R-CMPU-006/4: 3,000-line all-replace file computes intra-line spans lazily (<= 30, never 3,000)."""
    from folio.compare_widgets import MAX_SPAN_CACHE_ENTRIES, CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "big_left.txt"
    fb = ws / "big_right.txt"
    fa.write_text(
        "".join(f"record_{n:04d} = alpha_token_{n}\n" for n in range(3000)),
        encoding="utf-8",
    )
    fb.write_text(
        "".join(f"record_{n:04d} = omega_token_{n}\n" for n in range(3000)),
        encoding="utf-8",
    )

    app = _make_app(tmp_path, ws)
    # Terminal height 28 yields #cmp-file-view height ~24 (viewport ~20 rows)
    async with app.run_test(size=(120, 28)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and len(fv.diff_result.lines) >= 3000,
            desc="3000-line diff loaded",
        )
        await pilot.pause()
        _assert_zero_overflow(fv, "CompareFileDiffView@3000lines")

        assert fv.last_span_computations >= 1, (
            "Expected visible replace rows to compute at least 1 intra-line span"
        )
        assert fv.last_span_computations <= 30, (
            f"Intra-line spans computed eagerly ({fv.last_span_computations} > 30)"
        )
        assert len(fv._span_cache) <= 30
        assert len(fv._span_cache) <= MAX_SPAN_CACHE_ENTRIES


@pytest.mark.asyncio
async def test_escape_drills_back_to_folder_table(tmp_path: Path) -> None:
    """R-CMPU-006/5: Esc in drilled-in file diff returns to #cmp-folder-table without closing CompareScreen."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFileDiffView, CompareFolderTable

    ws = tmp_path / "ws"
    left = ws / "l"
    right = ws / "r"
    left.mkdir(parents=True)
    right.mkdir(parents=True)
    (left / "item.txt").write_text("left\n", encoding="utf-8")
    (right / "item.txt").write_text("right\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, left, right)
        table = screen.query_one("#cmp-folder-table", CompareFolderTable)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: len(table.rows) == 1, desc="folder table ready")

        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and fv.display,
            desc="drilled into file diff",
        )

        await pilot.press("escape")
        await pilot.pause()
        assert isinstance(app.screen, CompareScreen), "Esc dismissed CompareScreen instead of drilling back"
        assert table.display
        assert app.focused is table
        assert len(table.rows) == 1


@pytest.mark.asyncio
async def test_escape_dismisses_direct_two_file_compare(tmp_path: Path) -> None:
    """R-CMPU-006/6: Esc in direct two-file CompareScreen dismisses back to main workbench."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "left.txt"
    fb = ws / "right.txt"
    fa.write_text("one\n", encoding="utf-8")
    fb.write_text("two\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 36)) as pilot:
        await _mark_paths_in_tree(app, pilot, [fa, fb])
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="direct two-file CompareScreen",
        )
        fv = app.screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="direct file diff loaded")

        await pilot.press("escape")
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, CompareScreen),
            desc="direct two-file CompareScreen dismissed on Esc",
        )


# ---------------------------------------------------------------------------
# R-CMPU-007: Bounded 64 KB Binary Hex Diff, auto-routing, paging, widths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_binary_nul_file_auto_routes_to_hex_preserving_result(tmp_path: Path) -> None:
    """R-CMPU-007/1: NUL-byte binary file auto-routes to hex mode preserving _file_result (T-511)."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "fw_a.bin"
    fb = ws / "fw_b.bin"
    fa.write_bytes(b"\x7fELF\x00\x01\x02\x03HELLO_LEFT_12345" + b"\x00" * 64)
    fb.write_bytes(b"\x7fELF\x00\x01\xff\x03HELLO_RGHT_12345" + b"\x00" * 64)

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="auto-route to hex mode for NUL binary file",
        )
        assert screen._file_result is not None, "_file_result must be preserved after binary auto-route"
        assert screen._file_result.status == "binary"

        rendered = fv.render()
        assert isinstance(rendered, Text)
        plain = _assert_zero_overflow(fv, "CompareFileDiffView@binary")
        assert "00000000" in plain
        assert "ff" in plain.lower()
        assert len(rendered.spans) > 0, "Expected per-byte diff highlight spans in Hex Diff render"


@pytest.mark.asyncio
async def test_oversized_text_file_auto_routes_to_hex_preserving_result(tmp_path: Path) -> None:
    """R-CMPU-007/2: Oversized file (> max_text_bytes) auto-routes to bounded 64 KB hex mode."""
    from folio.compare_widgets import CompareFileDiffView

    max_bytes = _discover_max_text_bytes()
    size_bytes = max_bytes + 4096

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "huge_a.log"
    fb = ws / "huge_b.log"
    fa.write_bytes(b"A" * size_bytes)
    fb.write_bytes(b"B" + b"A" * (size_bytes - 1))

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="auto-route to hex mode for oversized file",
        )
        assert screen._file_result is not None, "_file_result must be preserved after oversized auto-route"
        assert screen._file_result.status == "oversized"
        assert fv.hex_result.offset == 0
        assert 0 < len(fv.hex_result.rows) <= 4096


@pytest.mark.asyncio
async def test_h_toggles_text_and_hex_diff_manually(tmp_path: Path) -> None:
    """R-CMPU-007/3: 'h' toggles Text <-> Hex Diff manually."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "txt_a.txt"
    fb = ws / "txt_b.txt"
    fa.write_text("ABCD_LEFT_LINE\n", encoding="utf-8")
    fb.write_text("ABCD_RGHT_LINE\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="text diff ready")
        assert fv.view_mode == "split"

        await pilot.press("h")
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="manual toggle to hex mode",
        )
        hex_plain = _assert_zero_overflow(fv, "CompareFileDiffView@manual_hex")
        assert "00000000" in hex_plain

        await pilot.press("h")
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "split",
            desc="manual toggle back to text split mode",
        )
        text_plain = _static_plain(fv)
        assert "ABCD_LEFT_LINE" in text_plain


@pytest.mark.asyncio
async def test_hex_64kb_pgdn_pgup_paging_and_exact_multiple_clamp(tmp_path: Path) -> None:
    """R-CMPU-007/4: 64 KB PgDn/PgUp shifts aligned offset and clamps on exact 64 KB multiple (F-5)."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "img_a.bin"
    fb = ws / "img_b.bin"
    # Exact multiple of 64 KB: 131072 bytes (2 * 0x10000)
    buf_a = bytearray(131072)
    buf_b = bytearray(131072)
    buf_a[0:8] = b"\x00PAGE0_A"
    buf_b[0:8] = b"\x00PAGE0_B"
    buf_a[0x10000:0x10008] = b"\x00PAGE1_A"
    buf_b[0x10000:0x10008] = b"\x00PAGE1_B"
    fa.write_bytes(bytes(buf_a))
    fb.write_bytes(bytes(buf_b))

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 36)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="initial hex page 0 loaded",
        )
        assert fv.hex_result.offset == 0

        await pilot.press("pagedown")
        await _wait_until(
            pilot,
            lambda: fv.hex_result is not None and fv.hex_result.offset == 0x10000,
            desc="PgDn shifted to 0x10000",
        )
        assert len(fv.hex_result.rows) > 0
        plain = _static_plain(fv)
        assert "00010000" in plain

        # Second PgDn at exact 2*64KB boundary must clamp at 0x10000 without empty window
        await pilot.press("pagedown")
        await pilot.pause(0.2)
        assert fv.hex_result.offset == 0x10000, (
            f"PgDn past exact 64 KB multiple did not clamp (offset={fv.hex_result.offset:#x})"
        )
        assert len(fv.hex_result.rows) > 0

        # PgUp returns to 0x0 and second PgUp clamps at 0x0
        await pilot.press("pageup")
        await _wait_until(
            pilot,
            lambda: fv.hex_result is not None and fv.hex_result.offset == 0,
            desc="PgUp returned to 0x0",
        )
        await pilot.press("pageup")
        await pilot.pause(0.15)
        assert fv.hex_result.offset == 0

        # F-9: After ']' jumps to non-64KB offset (0x15000) in final window, PgDn must NOT move backwards
        buf_a2 = bytearray(131072)
        buf_b2 = bytearray(131072)
        buf_a2[0:4] = b"\x00A00"
        buf_b2[0:4] = b"\x00A00"
        buf_a2[0x15000:0x15004] = b"OLD!"
        buf_b2[0x15000:0x15004] = b"NEW!"
        fa.write_bytes(bytes(buf_a2))
        fb.write_bytes(bytes(buf_b2))
        await pilot.press("]")
        await _wait_until(
            pilot,
            lambda: fv.hex_result is not None and fv.hex_result.offset == 0x15000,
            desc="']' jumped to non-64KB offset 0x15000",
        )
        await pilot.press("pagedown")
        await pilot.pause(0.15)
        assert fv.hex_result.offset == 0x15000, (
            f"F-9: PgDn jumped backwards from 0x15000 to {fv.hex_result.offset:#x}"
        )
        assert len(fv.hex_result.rows) > 0


@pytest.mark.asyncio
async def test_hex_diff_zero_overflow_across_widths_and_120_ascii(tmp_path: Path) -> None:
    """R-CMPU-007/5: Hex Diff renders zero overflow across widths 150, 120 (with 16-char ASCII), 100, 80."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "ascii_a.bin"
    fb = ws / "ascii_b.bin"
    fa.write_bytes(b"ABCDEFGHIJKLMNOP" + b"\x00" * 32)
    fb.write_bytes(b"ABCDEFGHIJKLMNOQ" + b"\x00" * 32)

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 34)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="hex view ready for width checks",
        )

        for width in (150, 120, 100, 80):
            await pilot.resize_terminal(width, 34)
            await pilot.pause()
            plain = _assert_zero_overflow(fv, f"CompareFileDiffView@hex_w{width}")
            if width in (150, 120):
                assert "ABCDEFGHIJKLMNOP" in plain, (
                    f"16-char left ASCII missing at width={width}:\n{plain}"
                )
                assert "ABCDEFGHIJKLMNOQ" in plain, (
                    f"16-char right ASCII missing at width={width}:\n{plain}"
                )
            else:
                assert "41" in plain.lower() and ("50" in plain.lower() or "51" in plain.lower())


# ---------------------------------------------------------------------------
# R-CMPU-008: Hunk navigation and cancellable binary diff offset jumping
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bracket_hunk_stepping_in_split_and_unified_modes(tmp_path: Path) -> None:
    """R-CMPU-008/1: ]/[ step hunks in both split and unified index spaces scrolling target into view (F-3)."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "multi_a.txt"
    fb = ws / "multi_b.txt"

    lines_a = [f"common_line_{i:03d}\n" for i in range(120)]
    lines_b = list(lines_a)
    for idx in (5, 55, 105):
        lines_a[idx] = f"LEFT_CHANGE_{idx:03d}\n"
        lines_b[idx] = f"RGHT_CHANGE_{idx:03d}\n"
    fa.write_text("".join(lines_a), encoding="utf-8")
    fb.write_text("".join(lines_b), encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(120, 26)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and len(fv.diff_result.hunks) == 3,
            desc="3 separated hunks loaded",
        )
        assert fv.view_mode == "split"
        vis = fv.visible_row_count()

        # Step forward across all 3 hunks in split mode
        split_positions: list[int] = []
        for _ in range(3):
            await pilot.press("]")
            await pilot.pause()
            split_positions.append(fv.cursor_row)
            assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + vis, (
                f"Split cursor_row={fv.cursor_row} outside [{fv.scroll_y}, {fv.scroll_y + vis})"
            )
        assert split_positions[0] < split_positions[1] < split_positions[2]
        assert split_positions[2] >= 100

        # Step backward in split mode
        await pilot.press("[")
        await pilot.pause()
        assert fv.cursor_row == split_positions[1]
        assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + vis

        # Switch to unified mode and verify separate index space stepping (F-3)
        await pilot.press("u")
        await pilot.pause()
        assert fv.view_mode == "unified"
        unified_len = len(fv._unified_lines)
        assert 0 < unified_len < 100, "Unified output should be compact compared to 120-line full file"
        assert len(fv._unified_hunk_starts) >= 3

        fv.jump_to_row(0)
        await pilot.pause()
        uni_positions: list[int] = []
        for _ in range(3):
            await pilot.press("]")
            await pilot.pause()
            assert 0 <= fv.cursor_row < unified_len, (
                f"Unified cursor_row={fv.cursor_row} out of bounds for len={unified_len}"
            )
            assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + vis
            uni_positions.append(fv.cursor_row)
        assert uni_positions[0] < uni_positions[1] < uni_positions[2]

        await pilot.press("[")
        await pilot.pause()
        assert fv.cursor_row == uni_positions[1]
        assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + vis


@pytest.mark.asyncio
async def test_zero_hunk_identical_file_boundary_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-008/2: Zero-hunk identical file displays boundary notice cleanly on ]/[ without crashing."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "same_a.txt"
    fb = ws / "same_b.txt"
    content = "".join(f"identical line {i}\n" for i in range(12))
    fa.write_text(content, encoding="utf-8")
    fb.write_text(content, encoding="utf-8")

    notices: list[str] = []
    app = _make_app(tmp_path, ws)
    orig_notify = app.notify

    def _capture_notify(message: Any, *args: Any, **kwargs: Any) -> Any:
        notices.append(str(message))
        return orig_notify(message, *args, **kwargs)

    monkeypatch.setattr(app, "notify", _capture_notify)

    async with app.run_test(size=(120, 30)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(pilot, lambda: fv.diff_result is not None, desc="identical diff loaded")
        assert fv.diff_result.status == "identical"
        assert len(fv.diff_result.hunks) == 0

        await pilot.press("]")
        await pilot.pause()
        await pilot.press("[")
        await pilot.pause()

        assert isinstance(app.screen, CompareScreen)
        surface_text = " ".join(
            notices
            + [
                _static_plain(screen.query_one("#cmp-footer", Static)),
                _static_plain(screen.query_one("#cmp-header", Static)),
                _static_plain(fv),
            ]
        ).lower()
        assert any(
            tok in surface_text
            for tok in ("no ", "hunk", "identical", "0/0", "none", "boundary", "diff")
        ), f"Expected boundary/zero-hunk notice in UI surface, got: {surface_text!r}"


@pytest.mark.asyncio
async def test_hex_next_prev_diff_jump_past_first_row_and_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-008/3: Hex ']' passes cur_row_offset+16 past differing row 0x0 to 0x20000; '[' jumps back (F-5, T-512)."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "jump_a.bin"
    fb = ws / "jump_b.bin"

    size = 0x20100
    buf_a = bytearray(size)
    buf_b = bytearray(size)
    # Differing first row at 0x00000
    buf_a[0:2] = b"\x00\xaa"
    buf_b[0:2] = b"\x00\xbb"
    # Differing later window at 0x20000
    buf_a[0x20000:0x20010] = b"\xcc" * 16
    buf_b[0x20000:0x20010] = b"\xdd" * 16
    fa.write_bytes(bytes(buf_a))
    fb.write_bytes(bytes(buf_b))

    jump_calls: list[tuple[int, str]] = []

    def _wrap(orig: Callable[..., Any]) -> Callable[..., Any]:
        sig = inspect.signature(orig)

        def _spy(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            jump_calls.append(
                (int(bound.arguments["start_offset"]), str(bound.arguments["direction"]))
            )
            return orig(*args, **kwargs)

        return _spy

    _patch_compare_fn(monkeypatch, "find_next_binary_diff_offset", _wrap)

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(150, 34)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="hex view ready at 0x0",
        )
        assert fv.current_hex_row_offset() == 0

        # ']' must pass 0x0 + 16 = 0x10 so it advances past differing row 0x0 to 0x20000
        await pilot.press("]")
        await _wait_until(
            pilot,
            lambda: fv.current_hex_row_offset() == 0x20000,
            desc="hex ']' jump to 0x20000",
        )
        assert jump_calls, "find_next_binary_diff_offset was never called"
        assert jump_calls[-1] == (0x10, "next"), (
            f"Expected (0x10, 'next') to avoid inclusive stall on row 0x0, got {jump_calls[-1]}"
        )
        assert fv.hex_result.offset == 0x20000
        assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + fv.visible_row_count()

        # '[' jumps back exclusively to 0x0
        await pilot.press("[")
        await _wait_until(
            pilot,
            lambda: fv.current_hex_row_offset() == 0,
            desc="hex '[' exclusive jump back to 0x0",
        )
        assert jump_calls[-1] == (0x20000, "prev"), (
            f"Expected (0x20000, 'prev'), got {jump_calls[-1]}"
        )
        assert fv.hex_result.offset == 0


@pytest.mark.asyncio
async def test_hex_identical_tail_boundary_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-008/4: Hex ']'/'[' on identical remaining bytes displays boundary notice cleanly."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "tail_a.bin"
    fb = ws / "tail_b.bin"
    fa.write_bytes(b"\x00\xaa" + b"\x00" * 1022)
    fb.write_bytes(b"\x00\xbb" + b"\x00" * 1022)

    notices: list[str] = []
    app = _make_app(tmp_path, ws)
    orig_notify = app.notify

    def _capture_notify(message: Any, *args: Any, **kwargs: Any) -> Any:
        notices.append(str(message))
        return orig_notify(message, *args, **kwargs)

    monkeypatch.setattr(app, "notify", _capture_notify)

    async with app.run_test(size=(150, 34)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.view_mode == "hex" and fv.hex_result is not None,
            desc="hex view ready",
        )

        # No diff after row 0x0 -> boundary notice without crash
        await pilot.press("]")
        await pilot.pause(0.25)
        assert isinstance(app.screen, CompareScreen)
        assert fv.current_hex_row_offset() == 0

        # No diff before row 0x0 -> boundary notice without crash
        await pilot.press("[")
        await pilot.pause(0.25)
        assert isinstance(app.screen, CompareScreen)
        assert fv.current_hex_row_offset() == 0

        surface = " ".join(
            notices
            + [
                _static_plain(screen.query_one("#cmp-footer", Static)),
                _static_plain(screen.query_one("#cmp-header", Static)),
            ]
        ).lower()
        assert any(
            tok in surface
            for tok in ("no ", "further", "earlier", "more", "end", "start", "boundary", "diff")
        ), f"Expected hex boundary notice in UI surface, got: {surface!r}"


@pytest.mark.asyncio
async def test_file_diff_view_jump_to_row_clamping_unit(tmp_path: Path) -> None:
    """R-CMPU-008/5: CompareFileDiffView.jump_to_row scrolls target into viewport and clamps bounds (T-506)."""
    from folio.compare_widgets import CompareFileDiffView

    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "hundred_a.txt"
    fb = ws / "hundred_b.txt"
    fa.write_text("".join(f"left_{i:03d}\n" for i in range(100)), encoding="utf-8")
    fb.write_text("".join(f"rght_{i:03d}\n" for i in range(100)), encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(120, 28)) as pilot:
        screen = await _open_compare_via_picker(app, pilot, fa, fb)
        fv = screen.query_one("#cmp-file-view", CompareFileDiffView)
        await _wait_until(
            pilot,
            lambda: fv.diff_result is not None and len(fv.diff_result.lines) >= 100,
            desc="100-line diff loaded",
        )
        vis = fv.visible_row_count()

        fv.jump_to_row(45)
        assert fv.cursor_row == 45
        assert fv.scroll_y <= 45 < fv.scroll_y + vis

        fv.jump_to_row(99999)
        assert fv.cursor_row == len(fv.diff_result.lines) - 1
        assert fv.scroll_y <= fv.cursor_row < fv.scroll_y + vis

        fv.jump_to_row(-10)
        assert fv.cursor_row == 0
        assert fv.scroll_y == 0


# ---------------------------------------------------------------------------
# R-CMPU-014: Shell discoverability cues and post-edit rescan
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_two_marked_key_legend_cmp_cue_zero_overflow(tmp_path: Path) -> None:
    """R-CMPU-014/1: Marking 2 items shows C + Cmp in #key-legend preserving Copy/Move/Zip across 80/112/120/148."""
    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "first.txt"
    fb = ws / "second.txt"
    fa.write_text("a\n", encoding="utf-8")
    fb.write_text("b\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(148, 34)) as pilot:
        legend = app.query_one("#key-legend", KeyLegendBar)
        await pilot.pause()
        # Unmarked state must not show Cmp cue
        unmarked_plain = _assert_zero_overflow(legend, "KeyLegendBar@unmarked")
        assert "Cmp" not in unmarked_plain

        await _mark_paths_in_tree(app, pilot, [fa, fb])

        for width in (148, 120, 112, 80):
            await pilot.resize_terminal(width, 34)
            await pilot.pause()
            plain = _assert_zero_overflow(legend, f"KeyLegendBar@w{width}")
            assert "C" in plain and "Cmp" in plain, (
                f"Expected 'C' and 'Cmp' in #key-legend at width={width}: {plain!r}"
            )
            for token in ("Copy", "Move", "Zip"):
                assert token in plain, (
                    f"Existing chip {token!r} dropped at width={width}: {plain!r}"
                )

        # Dual Split at width 112 (T-518)
        await pilot.resize_terminal(112, 34)
        await _open_dual_split(app, pilot)
        await pilot.pause()
        dual_plain = _assert_zero_overflow(legend, "KeyLegendBar@w112_dual")
        for token in ("C", "Cmp", "Copy", "Move", "Zip"):
            assert token in dual_plain, (
                f"Expected {token!r} in Dual Split #key-legend at w=112: {dual_plain!r}"
            )


@pytest.mark.asyncio
async def test_top_bar_preserves_exact_two_action_spans(tmp_path: Path) -> None:
    """R-CMPU-014/2: #top-bar preserves exact 2 _action_spans (+Dir N, ↻ r) across states."""
    ws = tmp_path / "ws"
    ws.mkdir()
    fa = ws / "one.txt"
    fb = ws / "two.txt"
    fa.write_text("1\n", encoding="utf-8")
    fb.write_text("2\n", encoding="utf-8")

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 34)) as pilot:
        await pilot.pause()
        top_bar = app.query_one("#top-bar", Static)
        assert len(top_bar._action_spans) == 2
        plain0 = _static_plain(top_bar)
        assert "+Dir" in plain0 and "↻" in plain0

        await _mark_paths_in_tree(app, pilot, [fa, fb])
        assert len(top_bar._action_spans) == 2

        await _open_dual_split(app, pilot)
        assert len(top_bar._action_spans) == 2


@pytest.mark.asyncio
async def test_folio_commands_exposes_compare(tmp_path: Path) -> None:
    """R-CMPU-014/3: Real CommandPalette registers FolioCommands and launches Compare (F-11)."""
    from textual.command import CommandPalette
    from folio.compare_screen import ComparePickerModal, CompareScreen

    assert FolioCommands in FolioApp.COMMANDS
    ws = tmp_path / "ws"
    ws.mkdir()

    app = _make_app(tmp_path, ws)
    async with app.run_test(size=(140, 34)) as pilot:
        await pilot.pause(0.05)
        await pilot.press("ctrl+p")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CommandPalette),
            desc="CommandPalette opened via ctrl+p",
        )
        await pilot.press(*"Compare folders")
        await pilot.pause(0.15)
        await pilot.press("enter")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, (ComparePickerModal, CompareScreen)),
            desc="ComparePickerModal launched via real CommandPalette",
        )


@pytest.mark.asyncio
async def test_compare_close_rescan_only_when_modified_true(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """R-CMPU-014/4: Closing CompareScreen with modified=True calls action_rescan(force=True); False does not."""
    from folio.compare_screen import CompareScreen
    from folio.compare_widgets import CompareFolderTable

    left, right = _make_sample_folder_pair(tmp_path)
    app = _make_app(tmp_path, left.parent)

    async with app.run_test(size=(140, 36)) as pilot:
        await _mark_paths_in_tree(app, pilot, [left, right])

        rescan_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        orig_rescan = app.action_rescan

        def _spy_rescan(*args: Any, **kwargs: Any) -> Any:
            rescan_calls.append((args, kwargs))
            return orig_rescan(*args, **kwargs)

        monkeypatch.setattr(app, "action_rescan", _spy_rescan)

        # Case 1: Close with modified=False -> no rescan
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen open (unmodified run)",
        )
        screen1 = app.screen
        table1 = screen1.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(pilot, lambda: len(table1.rows) >= _sample_row_count(left), desc="scan done (unmodified)")
        assert getattr(screen1, "modified", False) is False

        rescan_calls.clear()
        await pilot.press("escape")
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, CompareScreen),
            desc="CompareScreen closed (unmodified)",
        )
        await pilot.pause(0.15)
        assert rescan_calls == [], (
            f"action_rescan should not run when CompareScreen exits unmodified: {rescan_calls}"
        )

        # Case 2: Close with modified=True -> action_rescan(force=True)
        await pilot.press("C")
        await _wait_until(
            pilot,
            lambda: isinstance(app.screen, CompareScreen),
            desc="CompareScreen open (modified run)",
        )
        screen2 = app.screen
        table2 = screen2.query_one("#cmp-folder-table", CompareFolderTable)
        await _wait_until(pilot, lambda: len(table2.rows) >= _sample_row_count(left), desc="scan done (modified)")
        screen2.modified = True

        rescan_calls.clear()
        await pilot.press("escape")
        await _wait_until(
            pilot,
            lambda: not isinstance(app.screen, CompareScreen),
            desc="CompareScreen closed (modified)",
        )
        await _wait_until(
            pilot,
            lambda: len(rescan_calls) >= 1,
            desc="action_rescan(force=True) after modified CompareScreen exit",
        )
        assert len(rescan_calls) == 1
        args, kwargs = rescan_calls[0]
        assert kwargs.get("force") is True or args == (True,), (
            f"Expected action_rescan(force=True), got args={args!r}, kwargs={kwargs!r}"
        )
