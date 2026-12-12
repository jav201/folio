"""Independent UI & Pilot tests for folio increment 3 (ui file group).

Covers R-JMP-001, R-JMP-002, R-JMP-003, R-NAV-001, and R-PL-006 against the
frozen contracts in .dev-flow/inc-3/interfaces.md and E3 rulings.
"""
from __future__ import annotations

import errno
import json
import os
import threading
import time
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static

import folio.app as app_mod
import folio.op_modals as op_modals_mod
from folio.app import FolioApp, FolioCommands
from folio.bookmarks import BookmarkStore, RootSummary
from folio.explorer_widgets import MillerCurrentPane
from folio.fs_safe import PathHealthCache
from folio.models import norm_key
from folio.op_modals import KEYMAP_SECTIONS, HelpModal
from folio.widgets import FolioTree, SecondaryFolderPane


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

    # Headless display removal keeps Linux clipboard probing at 0ms without touching OS clipboard.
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


async def _wait_workers(app: FolioApp, pilot) -> None:
    """Drain Textual workers and queued messages cleanly."""
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()


def _require_path_jump_modal():
    cls = getattr(op_modals_mod, "PathJumpModal", None)
    assert cls is not None, "PathJumpModal is not defined in folio.op_modals"
    return cls


def _require_places_discovered_message():
    cls = getattr(app_mod, "PlacesDiscoveredMessage", None)
    assert cls is not None, "PlacesDiscoveredMessage is not defined in folio.app"
    return cls


def _require_places_module():
    try:
        import folio.places as places_mod
    except ModuleNotFoundError as exc:
        pytest.fail(f"folio.places module is not available: {exc}")
    return places_mod


def _plain_text(renderable: object) -> str:
    return renderable.plain if hasattr(renderable, "plain") else str(renderable)


def _static_plain(widget: Static) -> str:
    return _plain_text(widget.render())


def _option_texts(ol: OptionList) -> list[str]:
    texts: list[str] = []
    for idx in range(ol.option_count):
        opt = ol.get_option_at_index(idx)
        texts.append(_plain_text(opt.prompt))
    return texts


def _strip_win_prefix(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _setup_denied_dir(
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cleanup_paths: list[Path],
) -> None:
    """Make `path` truly unreadable via chmod 0o000; fall back to os.scandir fault if running as root or on Windows."""
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o000)
    cleanup_paths.append(path)
    try:
        with os.scandir(path):
            pass
    except PermissionError:
        return

    denied_key = norm_key(_strip_win_prefix(str(path)))
    orig_scandir = os.scandir

    def _wrapped_scandir(target="."):
        raw = os.fspath(target)
        if norm_key(_strip_win_prefix(str(raw))) == denied_key:
            raise PermissionError(errno.EACCES, "Permission denied", raw)
        return orig_scandir(target)

    monkeypatch.setattr(os, "scandir", _wrapped_scandir)


def _restore_modes(paths: Iterable[Path]) -> None:
    for p in paths:
        if p.exists():
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# R-JMP-001: Live Path Jump modal fuzzy filter, clipboard chip, and Tab completion
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_jmp_001_fuzzy_filter_dedup_and_escape_sanitization(tmp_path: Path):
    PathJumpModal = _require_path_jump_modal()
    places_mod = _require_places_module()
    SmartPlace = getattr(places_mod, "SmartPlace")
    ClipboardPath = getattr(places_mod, "ClipboardPath")

    root = tmp_path / "wb_root"
    ecu_dir = tmp_path / "ecu_diagnostics"
    other_dir = tmp_path / "alpha_bravo"
    for d in (root, ecu_dir, other_dir):
        d.mkdir()

    smart_places = (
        SmartPlace(
            label="ECU\x1b]52;c;dGVzdA==\x1b\\\x1b[31mRed\x1b[0m\nLine",
            path=str(ecu_dir),
            source="repo",
            badge="[GIT]",
            score=10.0,
            is_remote=False,
        ),
        SmartPlace(
            label="AlphaBravo",
            path=str(other_dir),
            source="known",
            badge="[OS]",
            score=5.0,
            is_remote=False,
        ),
    )
    pinned = (
        RootSummary(
            label="ECU\x9b2JPin",
            path=str(ecu_dir),
            group="Work",
            pinned=True,
            archived=False,
            offline=False,
            visits=4,
            last_opened="",
        ),
    )
    recents = (
        RootSummary(
            label="ECU Recent\r\nRow",
            path=str(ecu_dir) + os.sep,
            group="Work",
            pinned=False,
            archived=False,
            offline=False,
            visits=2,
            last_opened="",
        ),
    )
    clip = ClipboardPath(
        path=str(ecu_dir),
        target_dir=str(ecu_dir),
        is_file=False,
        is_remote=False,
    )

    dismissed: list[str | None] = []
    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        modal = PathJumpModal(
            current_dir=str(root),
            smart_places=smart_places,
            pinned=pinned,
            recents=recents,
            clipboard_path=clip,
            health_cache=app.health_cache,
        )
        app.push_screen(modal, dismissed.append)
        await pilot.pause()

        assert app.screen is modal
        ol = modal.query_one("#jump-list", OptionList)
        visible_paths = list(modal._visible_paths)
        visible_keys = [norm_key(p) for p in visible_paths]

        # F-2: deduplicated by normalized path across Clipboard, SmartPlaces, Pins, and Recents
        assert len(visible_keys) == len(set(visible_keys)), f"Duplicate paths leaked: {visible_paths!r}"
        assert visible_keys.count(norm_key(str(ecu_dir))) == 1
        assert norm_key(str(other_dir)) in visible_keys

        # F-2: index-based Option IDs (never raw paths) prevent DuplicateID
        assert ol.option_count == len(visible_paths)
        opt_ids = [ol.get_option_at_index(i).id for i in range(ol.option_count)]
        assert opt_ids == [str(i) for i in range(ol.option_count)]

        # ANSI/OSC/CSI escapes and embedded newlines stripped from rendered rows and clipboard chip
        for row_txt in _option_texts(ol):
            assert "\x1b" not in row_txt
            assert "\x9b" not in row_txt
            assert "]52;" not in row_txt
            assert "[31m" not in row_txt
            assert "\n" not in row_txt
            assert "\r" not in row_txt
        for chip in modal.query("#jump-clip-chip"):
            chip_txt = _plain_text(chip.render())
            assert "\x1b" not in chip_txt and "\x9b" not in chip_txt
            assert "\n" not in chip_txt and "\r" not in chip_txt

        # T-97: fuzzy query "ecu" filters live to the matching Smart Place
        inp = modal.query_one("#jump-input", Input)
        inp.focus()
        await pilot.pause()
        await pilot.press("e", "c", "u")
        await pilot.pause()

        filtered_keys = [norm_key(p) for p in modal._visible_paths]
        assert norm_key(str(ecu_dir)) in filtered_keys
        assert norm_key(str(other_dir)) not in filtered_keys
        for row_txt in _option_texts(ol):
            assert "\x1b" not in row_txt
            assert "\x9b" not in row_txt
            assert "\n" not in row_txt
            assert "\r" not in row_txt

        # Confirming fuzzy query picks the highlighted matching Smart Place
        await pilot.press("enter")
        await pilot.pause()
        assert dismissed and dismissed[-1] is not None
        assert norm_key(dismissed[-1]) == norm_key(str(ecu_dir))


@pytest.mark.asyncio
async def test_r_jmp_001_real_tab_completion_keeps_input_focus(tmp_path: Path):
    demo = tmp_path / "demo"
    alpha = demo / "alpha"
    beta = demo / "beta"
    gamma_one = demo / "gamma_one"
    gamma_two = demo / "gamma_two"
    for d in (demo, alpha, beta, gamma_one, gamma_two):
        d.mkdir(parents=True, exist_ok=True)
    # Regular file matching prefix must not prevent unique directory completion
    (demo / "alp_notes.txt").write_text("file", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=demo)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal), f"Expected PathJumpModal, got {app.screen!r}"
        modal = app.screen
        inp = modal.query_one("#jump-input", Input)
        assert modal.focused is inp

        # T-98 negative control: real Tab keypress completes unique directory prefix and keeps focus
        inp.value = str(demo / "alp")
        inp.cursor_position = len(inp.value)
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()

        assert modal.focused is inp, "Tab stole focus away from #jump-input"
        assert norm_key(inp.value) == norm_key(str(alpha)), f"Expected {alpha}, got {inp.value!r}"
        assert "alpha" in inp.value
        assert inp.cursor_position == len(inp.value)

        # Common-prefix completion across multiple matching directories
        inp.value = str(demo / "gam")
        inp.cursor_position = len(inp.value)
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()

        assert modal.focused is inp, "Tab stole focus away from #jump-input on common prefix"
        assert inp.value.rstrip(os.sep).endswith("gamma_"), f"Expected common prefix gamma_, got {inp.value!r}"
        assert inp.cursor_position == len(inp.value)


@pytest.mark.asyncio
async def test_r_jmp_001_clipboard_chip_visible_alt_v_and_click(tmp_path: Path):
    PathJumpModal = _require_path_jump_modal()
    places_mod = _require_places_module()
    ClipboardPath = getattr(places_mod, "ClipboardPath")

    root = tmp_path / "wb_root"
    clip_dir = tmp_path / "clip_target"
    root.mkdir()
    clip_dir.mkdir()
    clip_file = clip_dir / "report.txt"
    clip_file.write_text("payload", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        # T-99: clipboard chip visible and Alt+V dismisses with clipboard_path.target_dir
        alt_v_results: list[str | None] = []
        modal_alt = PathJumpModal(
            current_dir=str(root),
            clipboard_path=ClipboardPath(
                path=str(clip_file),
                target_dir=str(clip_dir),
                is_file=True,
                is_remote=False,
            ),
            health_cache=app.health_cache,
        )
        app.push_screen(modal_alt, alt_v_results.append)
        await pilot.pause()

        chip = modal_alt.query_one("#jump-clip-chip")
        assert chip.display
        assert chip.region.height >= 1

        await pilot.press("alt+v")
        await pilot.pause()
        assert app.screen is not modal_alt
        assert alt_v_results and alt_v_results[-1] is not None
        assert norm_key(alt_v_results[-1]) == norm_key(str(clip_dir))

        # Clicking #jump-clip-chip also dismisses with clipboard_path.target_dir
        click_results: list[str | None] = []
        modal_click = PathJumpModal(
            current_dir=str(root),
            clipboard_path=ClipboardPath(
                path=str(clip_dir),
                target_dir=str(clip_dir),
                is_file=False,
                is_remote=False,
            ),
            health_cache=app.health_cache,
        )
        app.push_screen(modal_click, click_results.append)
        await pilot.pause()

        await pilot.click("#jump-clip-chip")
        await pilot.pause()
        assert app.screen is not modal_click
        assert click_results and click_results[-1] is not None
        assert norm_key(click_results[-1]) == norm_key(str(clip_dir))

        # Absent clipboard_path hides/omits chip cleanly and Alt+V is a safe no-op
        no_clip_results: list[str | None] = []
        modal_none = PathJumpModal(
            current_dir=str(root),
            clipboard_path=None,
            health_cache=app.health_cache,
        )
        app.push_screen(modal_none, no_clip_results.append)
        await pilot.pause()

        chips = list(modal_none.query("#jump-clip-chip"))
        assert not chips or not chips[0].display
        await pilot.press("alt+v")
        await pilot.pause()
        assert app.screen is modal_none
        assert no_clip_results == []


@pytest.mark.asyncio
async def test_r_jmp_001_modal_fits_cleanly_at_80x24(tmp_path: Path):
    root = tmp_path / "wb_root"
    root.mkdir()
    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    for idx in range(5):
        p = tmp_path / f"pin_folder_{idx}"
        p.mkdir()
        store.pin(str(p), label=f"Pin{idx}")

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal), f"Expected PathJumpModal, got {app.screen!r}"
        modal = app.screen
        dialog = modal.query_one("#jump-dialog")
        inp = modal.query_one("#jump-input", Input)
        ol = modal.query_one("#jump-list", OptionList)
        _ = modal.query_one("#jump-error", Static)

        assert dialog.region.x >= 0 and dialog.region.y >= 0
        assert dialog.region.right <= 80, f"Dialog overflows 80 cols: {dialog.region}"
        assert dialog.region.bottom <= 24, f"Dialog overflows 24 rows: {dialog.region}"
        assert inp.region.height == 1, f"Expected #jump-input height 1 at 80x24, got {inp.region.height}"
        assert ol.region.height >= 1 and ol.region.bottom <= dialog.region.bottom

        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ModalScreen)


# ---------------------------------------------------------------------------
# R-JMP-002: Live Path Jump target validation and restricted-folder refusal
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_jmp_002_empty_submission_with_smart_places_stays_open(
    tmp_path: Path,
    _isolate_operator_state: tuple[Path, Path],
):
    _folio_home, user_home = _isolate_operator_state
    (user_home / "Documents").mkdir(parents=True, exist_ok=True)
    (user_home / "Desktop").mkdir(parents=True, exist_ok=True)
    root = tmp_path / "wb_root"
    root.mkdir()

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert getattr(app, "smart_places", ()), "Expected real Smart Places discovered from isolated home"

        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal)
        modal = app.screen
        inp = modal.query_one("#jump-input", Input)
        ol = modal.query_one("#jump-list", OptionList)

        assert inp.value == ""
        assert ol.option_count >= 1, "Expected non-empty #jump-list options from Smart Places"

        # T-100 & F-2: Enter on "" without navigating the list MUST show error and stay open
        await pilot.press("enter")
        await pilot.pause()

        assert app.screen is modal, "PathJumpModal dismissed on empty submission despite non-empty smart_places"
        err_empty = _static_plain(modal.query_one("#jump-error", Static)).strip()
        assert err_empty, "Expected inline validation error in #jump-error on empty submission"
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(root))

        # Whitespace-only submission also stays open with inline error
        inp.value = "   "
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()

        assert app.screen is modal
        err_ws = _static_plain(modal.query_one("#jump-error", Static)).strip()
        assert err_ws
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(root))


@pytest.mark.asyncio
async def test_r_jmp_002_nul_and_missing_paths_stay_open_with_sanitized_error(tmp_path: Path):
    root = tmp_path / "wb_root"
    root.mkdir()

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal)
        modal = app.screen
        inp = modal.query_one("#jump-input", Input)

        invalid_inputs = (
            "bad\x00path",
            '"bad\x00path"',
            f"{tmp_path / 'does_not_exist'}_\x1b[31mred\ninjected",
        )
        for bad in invalid_inputs:
            inp.focus()
            inp.value = bad
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()

            assert app.screen is modal, f"Modal dismissed on invalid input: {bad!r}"
            err = _static_plain(modal.query_one("#jump-error", Static)).strip()
            assert err, f"Expected non-empty #jump-error for {bad!r}"
            assert "\x1b" not in err and "\x9b" not in err
            assert "\n" not in err and "\r" not in err
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(root))


@pytest.mark.asyncio
async def test_r_jmp_002_chmod_000_target_refused_despite_readable_sibling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    secret = tmp_path / "secret"
    secret_public = tmp_path / "secret_public"
    root.mkdir()
    secret_public.mkdir()
    _setup_denied_dir(secret, monkeypatch, cleanup)

    try:
        app = _make_app(tmp_path, initial_path=root)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            await pilot.press("ctrl+l")
            await pilot.pause()

            PathJumpModal = _require_path_jump_modal()
            assert isinstance(app.screen, PathJumpModal)
            modal = app.screen
            inp = modal.query_one("#jump-input", Input)

            inp.value = str(secret)
            inp.cursor_position = len(inp.value)
            await pilot.pause()

            # Verify the E3 trap condition: readable sibling is visible in live completions
            visible_keys = {norm_key(p) for p in modal._visible_paths}
            assert norm_key(str(secret_public)) in visible_keys, (
                f"Expected readable sibling {secret_public} in [DIR] options, got {modal._visible_paths!r}"
            )

            # T-100 negative control: Enter submits the typed path, refuses chmod 000, never jumps to sibling
            await pilot.press("enter")
            await pilot.pause()

            assert app.screen is modal, "PathJumpModal dismissed on chmod 000 directory target"
            err = _static_plain(modal.query_one("#jump-error", Static)).strip()
            assert err, "Expected inline validation error in #jump-error for chmod 000 target"
            assert "\x1b" not in err and "\x9b" not in err and "\n" not in err and "\r" not in err
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(root))
            assert app.health_cache.get(str(secret)) == "denied"

            # F-10 regression (Side B): relative chmod 000 child name inside current_dir must also be refused
            # (never fall through to a sibling or Smart Place)
            inp.value = "secret"
            inp.cursor_position = len(inp.value)
            await pilot.pause()
            await pilot.press("enter")
            await pilot.pause()
            assert app.screen is modal
            assert _static_plain(modal.query_one("#jump-error", Static)).strip()

            # F-10 regression (Side A): fuzzy query matching a Smart Place whose name exists in process CWD
            # (but NOT in current_dir) MUST jump to the Smart Place instead of failing against CWD!
            cwd_clash = tmp_path / "cwd_host"
            (cwd_clash / "Documents").mkdir(parents=True)
            real_docs = tmp_path / "smart_docs"
            real_docs.mkdir()
            from folio.places import SmartPlace
            modal.smart_places = (SmartPlace("Documents", str(real_docs), "known", "[OS]", 80.0),)
            orig_cwd = os.getcwd()
            try:
                os.chdir(cwd_clash)
                inp.value = "Documents"
                inp.cursor_position = len(inp.value)
                await pilot.pause()
                await pilot.press("enter")
                await _wait_workers(app, pilot)
            finally:
                os.chdir(orig_cwd)
            assert app.screen is not modal
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(real_docs))
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_jmp_002_existing_file_resolves_to_parent_dir(tmp_path: Path):
    root = tmp_path / "wb_root"
    dest_dir = tmp_path / "file_parent_dir"
    root.mkdir()
    dest_dir.mkdir()
    dest_file = dest_dir / "artifact.txt"
    dest_file.write_text("content", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal)
        inp = app.screen.query_one("#jump-input", Input)
        inp.value = f'"{dest_file}"'
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        assert not isinstance(app.screen, ModalScreen)
        assert app.root is not None
        assert norm_key(app.root.path) == norm_key(str(dest_dir))


# ---------------------------------------------------------------------------
# R-JMP-003: Active-pane Path Jump routing via Ctrl+L
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_jmp_003_ctrl_l_routes_workbench_and_explorer_with_focus_and_history(tmp_path: Path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_c = tmp_path / "dir_c"
    for d in (dir_a, dir_b, dir_c):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=dir_a)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        # 1. Workbench route + F-6 ModalScreen guard
        await pilot.press("ctrl+l")
        await pilot.pause()
        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal)

        stack_depth = len(app.screen_stack)
        app.action_path_jump()
        await pilot.pause()
        assert len(app.screen_stack) == stack_depth, "action_path_jump stacked a second modal over active ModalScreen"

        inp = app.screen.query_one("#jump-input", Input)
        inp.value = str(dir_b)
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        assert not isinstance(app.screen, ModalScreen)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_b))
        assert app.focused is app.query_one("#tree", FolioTree)

        # Confirm jump recorded dir_a in Workbench back history
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_a))

        # 2. Explorer route (when Pane B is not active)
        app.action_toggle_explorer()
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer" and not app._is_pane_b_active()
        exp_before = norm_key(app.explorer_dir)

        await pilot.press("ctrl+l")
        await pilot.pause()
        assert isinstance(app.screen, PathJumpModal)
        inp_exp = app.screen.query_one("#jump-input", Input)
        inp_exp.value = str(dir_c)
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        assert not isinstance(app.screen, ModalScreen)
        assert norm_key(app.explorer_dir) == norm_key(str(dir_c))
        assert app.focused is app.query_one("#explorer-center", MillerCurrentPane)

        # Confirm jump recorded previous Explorer folder in Explorer back history
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == exp_before


@pytest.mark.asyncio
async def test_r_jmp_003_ctrl_l_routes_dual_pane_b_in_workbench_and_explorer_dual(tmp_path: Path):
    wb_dir = tmp_path / "wb_dir"
    pb_target_1 = tmp_path / "pb_target_1"
    pb_target_2 = tmp_path / "pb_target_2"
    for d in (wb_dir, pb_target_1, pb_target_2):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=wb_dir)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        PathJumpModal = _require_path_jump_modal()

        # 1. T-101 negative control: Dual Pane B active in Workbench+Dual
        app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.dual_open and app.dual_active_pane == "B"

        await pilot.press("ctrl+l")
        await pilot.pause()
        assert isinstance(app.screen, PathJumpModal)
        inp = app.screen.query_one("#jump-input", Input)
        inp.value = str(pb_target_1)
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        assert norm_key(app.pane_b_dir) == norm_key(str(pb_target_1))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(wb_dir))
        assert app.focused is app.query_one("#pane-b", SecondaryFolderPane)

        # 2. F-1 precedence: Dual Pane B active in Explorer+Dual routes strictly to Pane B
        app.action_toggle_explorer()
        await _wait_workers(app, pilot)
        if not app.dual_open:
            app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer" and app.dual_open and app.dual_active_pane == "B"
        exp_before = norm_key(app.explorer_dir)

        await pilot.press("ctrl+l")
        await pilot.pause()
        assert isinstance(app.screen, PathJumpModal)
        inp2 = app.screen.query_one("#jump-input", Input)
        inp2.value = str(pb_target_2)
        await pilot.pause()
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        assert norm_key(app.pane_b_dir) == norm_key(str(pb_target_2))
        assert norm_key(app.explorer_dir) == exp_before, "Explorer dir mutated while Pane B was active"
        assert app.focused is app.query_one("#pane-b", SecondaryFolderPane)


@pytest.mark.asyncio
async def test_r_jmp_003_action_path_jump_zero_sync_isdir_on_uncached_unc_bookmark(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    root.mkdir()
    unc_bookmark = r"\\nas-unreachable\share\docs"
    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    bm_file.write_text(
        json.dumps(
            {
                "version": 2,
                "last_root": str(root),
                "pins": [
                    {
                        "label": "NasDocs",
                        "path": unc_bookmark,
                        "group": "General",
                        "archived": False,
                        "visits": 4,
                        "last_opened": "",
                    }
                ],
                "recents": [],
                "destinations": [],
                "preferences": {},
                "recent_commands": [],
                "dismissed_places": [],
            }
        ),
        encoding="utf-8",
    )

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # Ensure UNC bookmark is strictly uncached before opening Path Jump
        app.health_cache.invalidate()
        assert app.health_cache.get(unc_bookmark) is None

        orig_os_isdir = os.path.isdir
        orig_path_is_dir = Path.is_dir
        orig_stat = os.stat
        orig_scandir = os.scandir

        def _forbid_os_isdir(path):
            if "nas-unreachable" in str(path):
                raise AssertionError(f"Synchronous os.path.isdir called on uncached UNC bookmark: {path}")
            return orig_os_isdir(path)

        def _forbid_path_is_dir(self):
            if "nas-unreachable" in str(self):
                raise AssertionError(f"Synchronous Path.is_dir called on uncached UNC bookmark: {self}")
            return orig_path_is_dir(self)

        def _forbid_stat(path, *args, **kwargs):
            if "nas-unreachable" in str(path):
                raise AssertionError(f"Synchronous os.stat called on uncached UNC bookmark: {path}")
            return orig_stat(path, *args, **kwargs)

        def _forbid_scandir(path="."):
            if "nas-unreachable" in str(os.fspath(path)):
                raise AssertionError(f"Synchronous os.scandir called on uncached UNC bookmark: {path}")
            return orig_scandir(path)

        monkeypatch.setattr(os.path, "isdir", _forbid_os_isdir)
        monkeypatch.setattr(Path, "is_dir", _forbid_path_is_dir)
        monkeypatch.setattr(os, "stat", _forbid_stat)
        monkeypatch.setattr(os, "scandir", _forbid_scandir)

        await pilot.press("ctrl+l")
        await pilot.pause()

        PathJumpModal = _require_path_jump_modal()
        assert isinstance(app.screen, PathJumpModal)


@pytest.mark.asyncio
async def test_r_jmp_003_keymap_sections_and_command_palette_register_inc3_bindings(tmp_path: Path):
    # 1. FolioApp.BINDINGS registers ctrl+l, alt+left, alt+right
    bindings_by_key = {b.key: b.action for b in FolioApp.BINDINGS}
    assert bindings_by_key.get("ctrl+l") == "path_jump"
    assert bindings_by_key.get("alt+left") == "nav_back"
    assert bindings_by_key.get("alt+right") == "nav_forward"

    # 2. KEYMAP_SECTIONS registers ctrl+l, alt+left, alt+right
    keymap_rows = [
        (key_lbl, desc, action_name)
        for _title, _role, rows in KEYMAP_SECTIONS
        for key_lbl, desc, action_name in rows
    ]
    by_action = {action_name: (key_lbl, desc) for key_lbl, desc, action_name in keymap_rows}
    assert "path_jump" in by_action, "path_jump missing from KEYMAP_SECTIONS"
    pj_lbl = by_action["path_jump"][0].casefold()
    assert "ctrl+l" in pj_lbl or "^l" in pj_lbl, f"Unexpected key label for path_jump: {by_action['path_jump']!r}"

    assert "nav_back" in by_action, "nav_back missing from KEYMAP_SECTIONS"
    nb_lbl = by_action["nav_back"][0].casefold()
    assert "alt" in nb_lbl and ("left" in nb_lbl or "←" in nb_lbl)
    if "nav_forward" in by_action:
        nf_lbl = by_action["nav_forward"][0].casefold()
        assert "alt" in nf_lbl and ("right" in nf_lbl or "→" in nf_lbl)
    else:
        assert "right" in nb_lbl or "→" in nb_lbl, (
            "nav_forward missing from KEYMAP_SECTIONS and nav_back does not document forward key"
        )

    # 3. FolioCommands exposes all three inc-3 actions
    root = tmp_path / "wb_root"
    root.mkdir()
    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        provider = FolioCommands(app.screen)
        items = provider._items()
        callbacks = {cb for _title, _help, cb in items}
        assert getattr(app, "action_path_jump", None) in callbacks
        assert getattr(app, "action_nav_back", None) in callbacks
        assert getattr(app, "action_nav_forward", None) in callbacks


# ---------------------------------------------------------------------------
# R-NAV-001: Per-pane Back and Forward navigation history
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_nav_001_back_forward_replay_no_duplicates_and_new_visit_clears_forward(tmp_path: Path):
    dir_a = tmp_path / "nav_a"
    dir_b = tmp_path / "nav_b"
    dir_c = tmp_path / "nav_c"
    for d in (dir_a, dir_b, dir_c):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=dir_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "_nav_back") and hasattr(app, "_nav_forward") and hasattr(app, "_nav_current")

        app.load_folder(str(dir_b))
        await _wait_workers(app, pilot)
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]
        assert app._nav_forward["workbench"] == []
        assert norm_key(app._nav_current["workbench"]) == norm_key(str(dir_b))

        # T-102 negative control: Alt+Left returns to A with B on forward stack and ZERO duplicate back entries
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_a))
        assert app._nav_back["workbench"] == [], (
            f"Duplicate entry pushed onto back stack on replay: {app._nav_back['workbench']!r}"
        )
        assert [norm_key(p) for p in app._nav_forward["workbench"]] == [norm_key(str(dir_b))]
        assert norm_key(app._nav_current["workbench"]) == norm_key(str(dir_a))

        # T-103: Alt+Right returns to B cleanly with exact stacks
        await pilot.press("alt+right")
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_b))
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]
        assert app._nav_forward["workbench"] == []
        assert norm_key(app._nav_current["workbench"]) == norm_key(str(dir_b))

        # Revisiting identical current folder does not push a duplicate back entry
        app.load_folder(str(dir_b))
        await _wait_workers(app, pilot)
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]

        # Going Back to A then visiting new folder C clears forward stack
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert [norm_key(p) for p in app._nav_forward["workbench"]] == [norm_key(str(dir_b))]

        app.load_folder(str(dir_c))
        await _wait_workers(app, pilot)
        assert app._nav_forward["workbench"] == [], "New visit failed to clear forward stack"
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]
        assert norm_key(app._nav_current["workbench"]) == norm_key(str(dir_c))


@pytest.mark.asyncio
async def test_r_nav_001_independent_stacks_workbench_pane_b_explorer_and_explorer_dual(tmp_path: Path):
    wb_a = tmp_path / "wb_a"
    wb_b = tmp_path / "wb_b"
    pb_a = tmp_path / "pb_a"
    pb_b = tmp_path / "pb_b"
    pb_c = tmp_path / "pb_c"
    exp_a = tmp_path / "exp_a"
    exp_b = tmp_path / "exp_b"
    for d in (wb_a, wb_b, pb_a, pb_b, pb_c, exp_a, exp_b):
        d.mkdir()

    app = _make_app(tmp_path, initial_path=wb_a)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)

        # 1. Workbench visits wb_a -> wb_b
        app.load_folder(str(wb_b))
        await _wait_workers(app, pilot)

        # 2. Dual Pane B visits pb_a -> pb_b independently of Workbench
        app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.pane_b_load_dir(str(pb_a))
        assert app.pane_b_load_dir(str(pb_b))
        await _wait_workers(app, pilot)

        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(pb_a))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(wb_b))

        await pilot.press("alt+right")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(pb_b))

        # 3. Explorer (Pane B inactive) visits exp_a -> exp_b independently and clears explorer_finder_active on replay
        app.action_toggle_explorer()
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer" and not app._is_pane_b_active()
        app.explorer_jump_to_dir(str(exp_a))
        app.explorer_jump_to_dir(str(exp_b))
        await _wait_workers(app, pilot)

        app.explorer_finder_active = True
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(exp_a))
        assert not app.explorer_finder_active, "F-1: Explorer history replay must clear explorer_finder_active"
        assert norm_key(app.pane_b_dir) == norm_key(str(pb_b))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(wb_b))

        await pilot.press("alt+right")
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(exp_b))

        # 4. F-1 precedence: Explorer+Dual with Pane B active routes Alt+Left / Alt+Right strictly to Pane B
        if not app.dual_open:
            app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer" and app.dual_open and app.dual_active_pane == "B"
        assert app.pane_b_load_dir(str(pb_c))
        await _wait_workers(app, pilot)

        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(pb_b))
        assert norm_key(app.explorer_dir) == norm_key(str(exp_b))

        await pilot.press("alt+right")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(pb_c))
        assert norm_key(app.explorer_dir) == norm_key(str(exp_b))

        # 5. Return to Workbench (Pane B inactive): Workbench stack survived untouched
        app.action_toggle_explorer()
        await _wait_workers(app, pilot)
        assert app.view_mode == "workbench" and not app._is_pane_b_active()
        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(wb_a))


@pytest.mark.asyncio
async def test_r_nav_001_history_stack_bounded_at_64_entries(tmp_path: Path):
    dirs = [tmp_path / f"hist_{i:02d}" for i in range(70)]
    for d in dirs:
        d.mkdir()

    app = _make_app(tmp_path, initial_path=dirs[0])
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "_nav_back")

        app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)

        for idx, target in enumerate(dirs):
            ok = app.pane_b_load_dir(str(target), refresh=(idx == len(dirs) - 1))
            assert ok
        await _wait_workers(app, pilot)

        back_stack = app._nav_back["pane_b"]
        assert len(back_stack) == 64, f"Expected back stack capped at 64, got {len(back_stack)}"
        back_keys = [norm_key(p) for p in back_stack]
        assert norm_key(str(dirs[0])) not in back_keys, "Oldest entry should have been evicted"
        assert back_keys[-1] == norm_key(str(dirs[68]))

        await pilot.press("alt+left")
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(dirs[68]))
        assert len(app._nav_back["pane_b"]) == 63


@pytest.mark.asyncio
async def test_r_nav_001_offline_or_chmod_000_history_refused_without_corrupting_stacks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    dir_early = tmp_path / "dir_early"
    dir_gone = tmp_path / "dir_gone"
    dir_locked = tmp_path / "dir_locked"
    dir_cur = tmp_path / "dir_cur"
    for d in (dir_early, dir_gone, dir_locked, dir_cur):
        d.mkdir()

    try:
        app = _make_app(tmp_path, initial_path=dir_early)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert hasattr(app, "_nav_back") and hasattr(app, "_nav_forward")

            for d in (dir_gone, dir_locked, dir_cur):
                app.load_folder(str(d))
                await _wait_workers(app, pilot)

            assert [norm_key(p) for p in app._nav_back["workbench"]] == [
                norm_key(str(dir_early)),
                norm_key(str(dir_gone)),
                norm_key(str(dir_locked)),
            ]
            assert app._nav_forward["workbench"] == []

            # Now lock dir_locked (chmod 000) and delete dir_gone
            _setup_denied_dir(dir_locked, monkeypatch, cleanup)
            dir_gone.rmdir()

            # 1st Alt+Left hits chmod 000 dir_locked: refuse with warning, drop dead entry, keep cur & empty forward
            ev_before_1 = len(app.event_log.entries)
            await pilot.press("alt+left")
            await _wait_workers(app, pilot)
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_cur))
            assert app._nav_forward["workbench"] == []
            assert [norm_key(p) for p in app._nav_back["workbench"]] == [
                norm_key(str(dir_early)),
                norm_key(str(dir_gone)),
            ]
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before_1:])

            # 2nd Alt+Left hits deleted dir_gone: refuse with warning, drop dead entry, keep cur & empty forward
            ev_before_2 = len(app.event_log.entries)
            await pilot.press("alt+left")
            await _wait_workers(app, pilot)
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_cur))
            assert app._nav_forward["workbench"] == []
            assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_early))]
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before_2:])

            # 3rd Alt+Left reaches earlier valid folder dir_early cleanly
            await pilot.press("alt+left")
            await _wait_workers(app, pilot)
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_early))
            assert app._nav_back["workbench"] == []
            assert [norm_key(p) for p in app._nav_forward["workbench"]] == [norm_key(str(dir_cur))]

            # Forward refusal: lock dir_cur, press Alt+Right -> refuses cleanly without pushing dir_early to back
            _setup_denied_dir(dir_cur, monkeypatch, cleanup)
            ev_before_3 = len(app.event_log.entries)
            await pilot.press("alt+right")
            await _wait_workers(app, pilot)
            assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_early))
            assert app._nav_back["workbench"] == []
            assert app._nav_forward["workbench"] == []
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[ev_before_3:])
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_nav_001_focused_filter_input_and_modal_block_history_keys(tmp_path: Path):
    dir_a = tmp_path / "dir_a"
    dir_b = tmp_path / "dir_b"
    dir_a.mkdir()
    dir_b.mkdir()

    app = _make_app(tmp_path, initial_path=dir_a)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "_nav_back") and hasattr(app, "_nav_forward")

        app.load_folder(str(dir_b))
        await _wait_workers(app, pilot)
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]

        # F-6 guard: focused #filter-input blocks Alt+Left / Alt+Right
        await pilot.press("slash")
        await pilot.pause()
        filter_inp = app.query_one("#filter-input", Input)
        assert app.focused is filter_inp

        await pilot.press("alt+left")
        await pilot.press("alt+right")
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_b))
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]
        assert app._nav_forward["workbench"] == []

        # F-6 guard: active ModalScreen also blocks Alt+Left / Alt+Right
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)

        await pilot.press("alt+left")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(dir_b))
        assert [norm_key(p) for p in app._nav_back["workbench"]] == [norm_key(str(dir_a))]


# ---------------------------------------------------------------------------
# R-PL-006: Background Smart Places refresh and unmount cancellation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_pl_006_dispatch_increments_cancels_and_passes_immutable_health_snapshot(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    pin_off = tmp_path / "pin_off"
    root.mkdir()
    pin_off.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(pin_off), label="PinOff")

    main_tid = threading.get_ident()
    off_thread_cache_calls: list[tuple[str, int]] = []
    seen_health_args: list[object] = []

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "places_generation"), "FolioApp.places_generation missing"
        assert hasattr(app, "_dispatch_places_refresh"), "FolioApp._dispatch_places_refresh missing"
        assert hasattr(app, "_places_cancel"), "FolioApp._places_cancel missing"

        places_mod = _require_places_module()
        orig_discover = getattr(app_mod, "discover_places", getattr(places_mod, "discover_places"))

        app.health_cache.set(str(pin_off), "offline")
        orig_get = app.health_cache.get
        orig_set = app.health_cache.set
        orig_get_or_probe = app.health_cache.get_or_probe

        def _spy_get(path):
            if threading.get_ident() != main_tid:
                off_thread_cache_calls.append(("get", threading.get_ident()))
            return orig_get(path)

        def _spy_set(path, state):
            if threading.get_ident() != main_tid:
                off_thread_cache_calls.append(("set", threading.get_ident()))
            return orig_set(path, state)

        def _spy_get_or_probe(path, probe_fn=None):
            if threading.get_ident() != main_tid:
                off_thread_cache_calls.append(("get_or_probe", threading.get_ident()))
            return orig_get_or_probe(path, probe_fn=probe_fn)

        def _spy_discover(*args, **kwargs):
            hc = kwargs.get("health_cache")
            seen_health_args.append(hc)
            return orig_discover(*args, **kwargs)

        monkeypatch.setattr(app.health_cache, "get", _spy_get)
        monkeypatch.setattr(app.health_cache, "set", _spy_set)
        monkeypatch.setattr(app.health_cache, "get_or_probe", _spy_get_or_probe)
        if hasattr(app_mod, "discover_places"):
            monkeypatch.setattr(app_mod, "discover_places", _spy_discover)
        monkeypatch.setattr(places_mod, "discover_places", _spy_discover)

        # T-104: consecutive dispatches increment places_generation and cancel prior worker
        g0 = app.places_generation
        g1 = app._dispatch_places_refresh()
        cancel_1 = app._places_cancel
        assert g1 == g0 + 1
        assert app.places_generation == g1
        assert cancel_1 is not None

        g2 = app._dispatch_places_refresh()
        assert g2 == g1 + 1
        assert app.places_generation == g2
        assert cancel_1.is_set(), "Prior discovery worker was not cancelled on second dispatch"

        await _wait_workers(app, pilot)

        # F-3: zero off-thread calls to shared app.health_cache and detached Mapping snapshot passed
        assert off_thread_cache_calls == [], f"Worker touched app.health_cache off-thread: {off_thread_cache_calls}"
        assert seen_health_args, "discover_places was never invoked by _dispatch_places_refresh"
        for hc in seen_health_args:
            assert isinstance(hc, Mapping), f"Expected Mapping snapshot, got {type(hc)!r}"
            assert hc is not app.health_cache
            assert not isinstance(hc, PathHealthCache)
        assert any("offline" in hc.values() for hc in seen_health_args if isinstance(hc, Mapping))


@pytest.mark.asyncio
async def test_r_pl_006_message_discards_stale_applies_matching_and_refilters_remote_health(tmp_path: Path):
    PlacesDiscoveredMessage = _require_places_discovered_message()
    assert getattr(PlacesDiscoveredMessage, "handler_name", "") == "on_places_discovered_message"

    places_mod = _require_places_module()
    SmartPlace = getattr(places_mod, "SmartPlace")

    root = tmp_path / "wb_root"
    local_ok = tmp_path / "local_ok"
    root.mkdir()
    local_ok.mkdir()

    stale_place = SmartPlace(
        label="StalePlace",
        path=str(local_ok),
        source="known",
        badge="[OS]",
        score=5.0,
        is_remote=False,
    )
    fresh_local = SmartPlace(
        label="FreshLocal",
        path=str(local_ok),
        source="repo",
        badge="[GIT]",
        score=9.0,
        is_remote=False,
    )
    fresh_remote_ok = SmartPlace(
        label="RemoteOK",
        path=r"\\nas\share\ok",
        source="vscode",
        badge="[VS]",
        score=8.0,
        is_remote=True,
    )
    fresh_remote_off = SmartPlace(
        label="RemoteOff",
        path=r"\\nas\share\off",
        source="vscode",
        badge="[VS]",
        score=7.0,
        is_remote=True,
    )
    fresh_remote_denied = SmartPlace(
        label="RemoteDenied",
        path=r"\\nas\share\denied",
        source="vscode",
        badge="[VS]",
        score=6.0,
        is_remote=True,
    )

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "smart_places") and hasattr(app, "places_generation")

        app.smart_places = ()
        app.places_generation = 2
        app.health_cache.set(r"\\nas\share\off", "offline")
        app.health_cache.set(r"\\nas\share\denied", "denied")

        # T-105 negative control: stale generation 1 discarded while active is 2
        app.post_message(PlacesDiscoveredMessage(generation=1, places=(stale_place,)))
        await pilot.pause()
        assert app.smart_places == (), f"Stale generation 1 overwrote smart_places: {app.smart_places!r}"

        # T-106 + F-3: matching generation 2 applied and re-filtered against UI-thread health_cache
        app.post_message(
            PlacesDiscoveredMessage(
                generation=2,
                places=(fresh_local, fresh_remote_ok, fresh_remote_off, fresh_remote_denied),
            )
        )
        await pilot.pause()

        labels = [p.label for p in app.smart_places]
        assert "FreshLocal" in labels
        assert "RemoteOK" in labels
        assert "RemoteOff" not in labels, "Cached offline remote place was not re-filtered on UI thread"
        assert "RemoteDenied" not in labels, "Cached denied remote place was not re-filtered on UI thread"


@pytest.mark.asyncio
async def test_r_pl_006_mount_rescan_dispatch_and_unmount_cancels_worker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    root.mkdir()

    # Unmounted app guard (F-8): _dispatch_places_refresh increments generation and returns cleanly
    unmounted_app = _make_app(tmp_path, initial_path=root)
    assert hasattr(unmounted_app, "_dispatch_places_refresh"), "FolioApp._dispatch_places_refresh missing"
    assert hasattr(unmounted_app, "places_generation"), "FolioApp.places_generation missing"
    g_unmounted = unmounted_app._dispatch_places_refresh()
    assert g_unmounted >= 1 and unmounted_app.places_generation == g_unmounted

    places_mod = _require_places_module()
    orig_discover = getattr(app_mod, "discover_places", getattr(places_mod, "discover_places"))

    gate = threading.Event()
    gate.set()  # Open during mount and rescan checks; closed right before unmount
    started_gated = threading.Event()

    def _gated_discover(*args, **kwargs):
        cancel_ev = kwargs.get("cancel_event")
        if not gate.is_set():
            started_gated.set()
            deadline = time.monotonic() + 2.0
            while not gate.is_set() and time.monotonic() < deadline:
                if cancel_ev is not None and cancel_ev.is_set():
                    break
                time.sleep(0.01)
        return orig_discover(*args, **kwargs)

    if hasattr(app_mod, "discover_places"):
        monkeypatch.setattr(app_mod, "discover_places", _gated_discover)
    monkeypatch.setattr(places_mod, "discover_places", _gated_discover)

    active_cancel: threading.Event | None = None
    gen_before_unmount = 0

    try:
        app = _make_app(tmp_path, initial_path=root)
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            # 1. on_mount dispatched Smart Places discovery
            assert app.places_generation >= 1

            # 2. action_rescan re-dispatches Smart Places discovery
            gen_before_rescan = app.places_generation
            app.action_rescan()
            await _wait_workers(app, pilot)
            assert app.places_generation > gen_before_rescan

            # 3. Start a live gated discovery worker right before exiting run_test (on_unmount)
            gate.clear()
            app._dispatch_places_refresh()
            active_cancel = app._places_cancel
            gen_before_unmount = app.places_generation
            assert active_cancel is not None
            started_gated.wait(timeout=1.0)
    finally:
        gate.set()

    assert active_cancel is not None and active_cancel.is_set(), "on_unmount did not cancel active places worker"
    assert app.places_generation > gen_before_unmount, "on_unmount did not bump places_generation"
