"""Independent UI & Pilot tests for folio increment 1 (ui file group).

Covers R-NET-009, R-EXP-005, R-EXP-006, R-EXP-007, R-EXP-008, R-EXP-009,
R-EXP-010, and R-EXP-011 against the frozen contracts in interfaces.md.
"""
from __future__ import annotations

import errno
import os
import threading
from pathlib import Path
from typing import Iterable

import pytest
from rich.console import Console
from rich.text import Text
from textual.widgets import Input, Static

import folio.app as app_mod
from folio.app import AddFolderModal, FolioApp
from folio.bookmarks import BookmarkStore
from folio.explorer import AnchorRoot, DirListing, FileItem, FolderItem, list_system_anchors
from folio.explorer_widgets import ExplorerFilesFinderPane, MillerCurrentPane, MillerParentPane
from folio.models import fmt_bytes, fmt_time, norm_key
from folio.themes import PALETTES
from folio.widgets import DossierInspector

_CONSOLE = Console(color_system="truecolor")

_LOCKED_GRAY_BY_PALETTE: dict[str, str] = {
    "corgi": "#6E6E6E",
    "darkside": "#6E6E6E",
    "ledger": "#756F63",
}


@pytest.fixture(autouse=True)
def _isolate_folio_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep every test isolated from the operator's real FOLIO_HOME and bookmarks."""
    home_dir = tmp_path / "_isolated_folio_home"
    home_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("FOLIO_HOME", str(home_dir))
    return home_dir


def _make_app(
    tmp_path: Path,
    initial_path: str | Path | None = None,
    *,
    explore: bool = False,
    palette_name: str = "corgi",
    layout_mode: str = "auto",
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
    """Drain Textual workers and queued messages (including chained probe -> right sync)."""
    for _ in range(3):
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()


def _fg_hex(rendered: Text, needle: str, start: int = 0) -> str | None:
    pos = rendered.plain.index(needle, start)
    style = rendered.get_style_at_offset(_CONSOLE, pos)
    if style.color is None:
        return None
    return style.color.get_truecolor().hex.upper()


def _bg_hex(rendered: Text, offset: int) -> str | None:
    style = rendered.get_style_at_offset(_CONSOLE, offset)
    if style.bgcolor is None:
        return None
    return style.bgcolor.get_truecolor().hex.upper()


def _widget_bg_hex(widget) -> str:
    bgcolor = widget.rich_style.bgcolor
    assert bgcolor is not None, f"Widget {widget!r} has no computed bgcolor"
    return bgcolor.get_truecolor().hex.upper()


def _line_offset(plain: str, target_line_idx: int) -> tuple[int, int]:
    """Return (start_offset, end_offset) of line `target_line_idx` in `plain`."""
    lines = plain.splitlines(keepends=True)
    offset = sum(len(ln) for ln in lines[:target_line_idx])
    body = lines[target_line_idx].rstrip("\r\n")
    return offset, offset + len(body)


def _setup_denied_dir(
    path: Path,
    monkeypatch: pytest.MonkeyPatch,
    cleanup_paths: list[Path],
) -> None:
    """Make `path` truly unreadable via chmod 0o000; fall back to os.scandir fault if running as root."""
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o000)
    cleanup_paths.append(path)
    try:
        with os.scandir(path):
            pass
    except PermissionError:
        return
    # Running with elevated privileges (e.g., root in CI): simulate OS EACCES on scandir.
    _patch_scandir_faults(monkeypatch, denied_paths=(path,))


def _restore_modes(paths: Iterable[Path]) -> None:
    for p in paths:
        if p.exists():
            try:
                os.chmod(p, 0o700)
            except OSError:
                pass


def _strip_win_prefix(path: str) -> str:
    if path.startswith("\\\\?\\UNC\\"):
        return "\\\\" + path[8:]
    if path.startswith("\\\\?\\"):
        return path[4:]
    return path


def _patch_scandir_faults(
    monkeypatch: pytest.MonkeyPatch,
    *,
    denied_paths: Iterable[str | Path] = (),
    offline_paths: Iterable[str | Path] = (),
) -> None:
    denied_keys = {norm_key(_strip_win_prefix(str(p))) for p in denied_paths}
    offline_keys = {norm_key(_strip_win_prefix(str(p))) for p in offline_paths}
    orig_scandir = os.scandir

    def _wrapped_scandir(path="."):
        raw = os.fspath(path)
        key = norm_key(_strip_win_prefix(str(raw)))
        if key in denied_keys:
            raise PermissionError(errno.EACCES, "Permission denied", raw)
        if key in offline_keys:
            raise OSError(errno.EIO, "Network path unreachable", raw)
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", _wrapped_scandir)


def _patch_stat_and_isdir_fault(
    monkeypatch: pytest.MonkeyPatch,
    sentinel: str,
    exc: BaseException,
    *,
    also_resolve: bool = False,
) -> None:
    orig_stat = os.stat
    orig_isdir = os.path.isdir
    orig_resolve = Path.resolve

    def _wrapped_stat(path, *args, **kwargs):
        if sentinel in str(path):
            raise exc
        return orig_stat(path, *args, **kwargs)

    def _wrapped_isdir(path):
        if sentinel in str(path):
            raise exc
        return orig_isdir(path)

    monkeypatch.setattr(os, "stat", _wrapped_stat)
    monkeypatch.setattr(os.path, "isdir", _wrapped_isdir)
    if also_resolve:
        def _wrapped_resolve(self, *args, **kwargs):
            if sentinel in str(self):
                raise exc
            return orig_resolve(self, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", _wrapped_resolve)


# ---------------------------------------------------------------------------
# R-NET-009: Non-crashing folder open and startup guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_net_009_add_folder_modal_permission_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    valid_dir = tmp_path / "valid_root"
    valid_dir.mkdir()
    hostile = tmp_path / "denied_modal_share"

    app = _make_app(tmp_path, initial_path=valid_dir)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.push_screen(AddFolderModal())
        await pilot.pause()
        assert isinstance(app.screen, AddFolderModal)

        _patch_stat_and_isdir_fault(
            monkeypatch,
            "denied_modal_share",
            PermissionError(errno.EACCES, "Access denied"),
        )
        inp = app.screen.query_one("#folder-path", Input)
        inp.value = str(hostile)
        await pilot.press("enter")
        await pilot.pause()

        assert isinstance(app.screen, AddFolderModal)
        err_text = str(app.screen.query_one("#modal-error", Static).render()).strip()
        assert err_text != ""


@pytest.mark.asyncio
async def test_r_net_009_resolve_startup_folder_offline_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    safe_cwd = tmp_path / "safe_cwd"
    safe_cwd.mkdir()
    monkeypatch.chdir(safe_cwd)

    offline_last = tmp_path / "offline_last_root"
    offline_last.mkdir()
    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.record_recent(str(offline_last))

    _patch_stat_and_isdir_fault(
        monkeypatch,
        "offline_last_root",
        OSError(errno.EIO, "Network path not found"),
    )

    app = _make_app(tmp_path, initial_path=None, bookmarks_path=bm_file)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.root is not None
        assert norm_key(app.root.path) == norm_key(str(safe_cwd))
        assert any(sev == "error" for _, sev, _ in app.event_log.entries)

        # Also verify explicit hostile initial_path falls back to cwd and logs error
        before = len(app.event_log.entries)
        _patch_stat_and_isdir_fault(
            monkeypatch,
            "hostile_init_share",
            PermissionError(errno.EACCES, "Access denied"),
        )
        app._initial_path = str(tmp_path / "hostile_init_share")
        resolved = app._resolve_startup_folder()
        assert resolved is not None and norm_key(resolved) == norm_key(str(safe_cwd))
        assert any(sev == "error" for _, sev, _ in app.event_log.entries[before:])


@pytest.mark.asyncio
async def test_r_net_009_load_folder_oserror_and_resolve_runtime_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    valid_dir = tmp_path / "valid_root"
    valid_dir.mkdir()
    loop_dir = tmp_path / "loop_resolve_dir"
    loop_dir.mkdir()

    app = _make_app(tmp_path, initial_path=valid_dir)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.root is not None
        orig_root_key = norm_key(app.root.path)

        # Case 1 (T-35): OSError on inaccessible/offline target keeps root unchanged and logs error
        _patch_stat_and_isdir_fault(
            monkeypatch,
            "offline_load_share",
            OSError(errno.EIO, "Network share disconnected"),
        )
        before = len(app.event_log.entries)
        app.load_folder(str(tmp_path / "offline_load_share"))
        await pilot.pause()
        assert app.root is not None
        assert norm_key(app.root.path) == orig_root_key
        assert any(sev == "error" for _, sev, _ in app.event_log.entries[before:])

        # Case 2 (Negative control): raw Path.resolve() raising RuntimeError must not crash load_folder
        orig_resolve = Path.resolve

        def _failing_resolve(self, *args, **kwargs):
            if "loop_resolve_dir" in str(self):
                raise RuntimeError("Symlink loop detected")
            return orig_resolve(self, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", _failing_resolve)
        app.load_folder(str(loop_dir))
        await _wait_workers(app, pilot)
        assert app.root is not None
        assert norm_key(app.root.path) == norm_key(str(loop_dir))


@pytest.mark.asyncio
async def test_r_net_009_seed_pane_b_skips_permission_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    valid_dir = tmp_path / "valid_pane_a"
    valid_dir.mkdir()
    bad_saved = tmp_path / "hostile_pane_b_saved"
    bad_saved.mkdir()

    app = _make_app(tmp_path, initial_path=valid_dir)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.bookmarks.set_pref("dual_pane_b_path", str(bad_saved))
        _patch_stat_and_isdir_fault(
            monkeypatch,
            "hostile_pane_b_saved",
            PermissionError(errno.EACCES, "Access denied"),
            also_resolve=True,
        )
        picked = app._seed_pane_b_path()
        assert picked
        assert norm_key(picked) != norm_key(str(bad_saved))


@pytest.mark.asyncio
async def test_r_net_009_pane_b_load_dir_permission_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    valid_a = tmp_path / "pane_a"
    valid_b = tmp_path / "pane_b_ok"
    valid_a.mkdir()
    valid_b.mkdir()

    app = _make_app(tmp_path, initial_path=valid_a)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.pane_b_load_dir(str(valid_b))
        assert norm_key(app.pane_b_dir) == norm_key(str(valid_b))

        _patch_stat_and_isdir_fault(
            monkeypatch,
            "denied_pane_b_target",
            PermissionError(errno.EACCES, "Access denied"),
            also_resolve=True,
        )
        before = len(app.event_log.entries)
        app.pane_b_load_dir(str(tmp_path / "denied_pane_b_target"))
        await pilot.pause()

        assert norm_key(app.pane_b_dir) == norm_key(str(valid_b))
        assert any(sev == "error" for _, sev, _ in app.event_log.entries[before:])


@pytest.mark.asyncio
async def test_r_net_009_explorer_seed_and_load_dir_hostile_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    safe_cwd = tmp_path / "safe_cwd"
    safe_cwd.mkdir()
    monkeypatch.chdir(safe_cwd)
    valid_dir = tmp_path / "explorer_valid"
    (valid_dir / "child_ok").mkdir(parents=True)

    app = _make_app(tmp_path, initial_path=valid_dir, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        _patch_stat_and_isdir_fault(
            monkeypatch,
            "hostile_seed_share",
            PermissionError(errno.EACCES, "Access denied"),
            also_resolve=True,
        )
        app._seed_explorer_from_path(str(tmp_path / "hostile_seed_share"), prefer_parent=False)
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) != norm_key(str(tmp_path / "hostile_seed_share"))

        # Restore valid dir and feed embedded NUL path to _explorer_load_dir (ValueError on raw scandir)
        app._explorer_load_dir(str(valid_dir))
        await _wait_workers(app, pilot)
        before = len(app.event_log.entries)
        app._explorer_load_dir("bad\x00path")
        await pilot.pause()
        assert (
            norm_key(app.explorer_dir) == norm_key(str(valid_dir))
            or bool(app.explorer_center_listing.error)
        )
        assert (
            any(sev in {"error", "warning"} for _, sev, _ in app.event_log.entries[before:])
            or bool(app.explorer_center_listing.error)
        )


# ---------------------------------------------------------------------------
# R-EXP-005: Grayed-out restricted folder and remote chip rendering
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_exp_005_denied_folder_renders_locked_and_palette_gray(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    palette_name: str,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    (root / "alpha_ok").mkdir(parents=True)
    denied = root / "beta_denied"
    _setup_denied_dir(denied, monkeypatch, cleanup)

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True, palette_name=palette_name)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            center = app.query_one("#explorer-center", MillerCurrentPane)
            rendered = center.render()
            row_line = next(ln for ln in rendered.plain.splitlines() if "beta_denied" in ln)
            assert "LOCKED" in row_line
            assert _fg_hex(rendered, "beta_denied") == _LOCKED_GRAY_BY_PALETTE[palette_name]
            assert _fg_hex(rendered, "alpha_ok") != _LOCKED_GRAY_BY_PALETTE[palette_name]
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_exp_005_offline_folder_renders_offline_and_palette_gray(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    palette_name: str,
):
    root = tmp_path / "exp_root"
    (root / "alpha_ok").mkdir(parents=True)
    offline = root / "gamma_offline"
    offline.mkdir(parents=True)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    app = _make_app(tmp_path, initial_path=root, explore=True, palette_name=palette_name)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        center = app.query_one("#explorer-center", MillerCurrentPane)
        rendered = center.render()
        row_line = next(ln for ln in rendered.plain.splitlines() if "gamma_offline" in ln)
        assert "OFFLINE" in row_line
        assert _fg_hex(rendered, "gamma_offline") == _LOCKED_GRAY_BY_PALETTE[palette_name]
        assert _fg_hex(rendered, "alpha_ok") != _LOCKED_GRAY_BY_PALETTE[palette_name]


@pytest.mark.asyncio
async def test_r_exp_005_remote_anchor_chip_renders_net_badge(tmp_path: Path):
    root = tmp_path / "exp_root"
    (root / "sub").mkdir(parents=True)
    drive_mask = (1 << 2) | (1 << 25)  # C: and Z:

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.explorer_anchors = list_system_anchors(
            platform_name="nt",
            home=tmp_path,
            drive_mask=drive_mask,
            drive_type_fn=lambda d: 4 if d.upper().startswith("Z:") else 3,
        )
        center = app.query_one("#explorer-center", MillerCurrentPane)
        line0 = center.render().plain.splitlines()[0]
        assert "Z:" in line0
        assert "NET" in line0

        # Contrast check: local-only anchors omit NET
        app.explorer_anchors = list_system_anchors(
            platform_name="nt",
            home=tmp_path,
            drive_mask=drive_mask,
            drive_type_fn=lambda _d: 3,
        )
        local_line0 = center.render().plain.splitlines()[0]
        assert "C:" in local_line0
        assert "NET" not in local_line0


@pytest.mark.asyncio
async def test_r_exp_005_newline_in_folder_name_sanitized_single_line(tmp_path: Path):
    root = tmp_path / "exp_root"
    ok_a = root / "ok_a"
    ok_b = root / "ok_b"
    ok_a.mkdir(parents=True)
    ok_b.mkdir(parents=True)

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.explorer_center_listing = DirListing(
            path=str(root),
            folders=(
                FolderItem(name="evil\ninjected\rname", path=str(ok_a)),
                FolderItem(name="ok_b", path=str(ok_b)),
            ),
            files=(),
        )
        app.explorer_folder_cursor = 0
        center = app.query_one("#explorer-center", MillerCurrentPane)
        rendered = center.render()
        lines = rendered.plain.splitlines()

        evil_y = next(i for i, ln in enumerate(lines) if "evil" in ln)
        ok_b_y = next(i for i, ln in enumerate(lines) if "ok_b" in ln)
        assert "injected" in lines[evil_y]
        assert "name" in lines[evil_y]
        assert ok_b_y == evil_y + 1
        row_map = dict(center._row_indices)
        assert row_map.get(ok_b_y) == 1

        # F-10: ANSI/CSI/OSC 52 terminal escape sequences and C0/C1 controls must be stripped
        app.explorer_center_listing = DirListing(
            path=str(root),
            folders=(
                FolderItem(name="a\x1b]52;c;dGVzdA==\x1b\\b", path=str(ok_a)),
                FolderItem(name="c\x1b[31mRED\x1b[0md\x9b2J", path=str(ok_b), access="denied"),
            ),
            files=(),
        )
        rendered_esc = center.render().plain
        assert "\x1b" not in rendered_esc
        assert "\x9b" not in rendered_esc
        assert "]52;" not in rendered_esc
        assert "[31m" not in rendered_esc
        assert "ab" in rendered_esc or "a b" in rendered_esc


@pytest.mark.asyncio
async def test_r_net_009_deleted_cwd_explorer_startup_and_select_parent_no_crash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    missing_start = tmp_path / "offline_start"

    def _dead_cwd() -> str:
        raise FileNotFoundError(errno.ENOENT, "cwd deleted")

    monkeypatch.setattr(os, "getcwd", _dead_cwd)
    app = _make_app(tmp_path, initial_path=missing_start, explore=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.explorer_dir == ""
        assert any(sev == "error" for _, sev, _ in app.event_log.entries)
        parent_out = app.query_one("#explorer-parent", MillerParentPane).render()
        center_out = app.query_one("#explorer-center", MillerCurrentPane).render()
        right_out = app.query_one("#explorer-right", ExplorerFilesFinderPane).render()
        assert parent_out.plain
        assert center_out.plain
        assert right_out.plain
        app.explorer_select_parent_path("   ")
        app.explorer_select_parent_path("bad\x00path")


# ---------------------------------------------------------------------------
# R-EXP-006: Inaccessible sibling folder rendering and navigation rejection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_exp_006_parent_pane_renders_locked_dimmed_sanitized_and_net(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    palette_name: str,
):
    cleanup: list[Path] = []
    parent = tmp_path / "workspace_parent"
    ok_a = parent / "a_ok"
    denied_b = parent / "b_denied"
    offline_c = parent / "c_offline"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    try:
        app = _make_app(tmp_path, initial_path=ok_a, explore=True, palette_name=palette_name)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert [f.name for f in app.explorer_parent_folders] == ["a_ok", "b_denied", "c_offline"]
            parent_pane = app.query_one("#explorer-parent", MillerParentPane)
            rendered = parent_pane.render()
            expected_gray = _LOCKED_GRAY_BY_PALETTE[palette_name]

            assert _fg_hex(rendered, "b_denied") == expected_gray
            assert _fg_hex(rendered, "c_offline") == expected_gray
            assert _fg_hex(rendered, "a_ok") != expected_gray

            # Sanitize embedded newlines in sibling names
            app.explorer_parent_folders = (
                FolderItem(name="a_ok", path=str(ok_a)),
                FolderItem(name="bad\nsib\rrow", path=str(denied_b)),
            )
            sanitized = parent_pane.render().plain.splitlines()
            bad_y = next(i for i, ln in enumerate(sanitized) if "bad" in ln)
            assert "sib" in sanitized[bad_y] and "row" in sanitized[bad_y]

            # Remote anchors at filesystem root render NET indicator in MillerParentPane
            app.explorer_parent_dir = None
            app.explorer_anchors = list_system_anchors(
                platform_name="nt",
                home=tmp_path,
                drive_mask=(1 << 2) | (1 << 25),
                drive_type_fn=lambda d: 4 if d.upper().startswith("Z:") else 3,
            )
            root_lines = parent_pane.render().plain.splitlines()
            z_line = next(ln for ln in root_lines if "Z:" in ln)
            c_line = next(ln for ln in root_lines if "C:" in ln)
            assert "NET" in z_line
            assert "NET" not in c_line
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_006_parent_pane_click_ignores_inaccessible_sibling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    parent = tmp_path / "workspace_parent"
    ok_a = parent / "a_ok"
    denied_b = parent / "b_denied"
    offline_c = parent / "c_offline"
    ok_d = parent / "d_ok"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    try:
        app = _make_app(tmp_path, initial_path=ok_a, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert [f.name for f in app.explorer_parent_folders] == ["a_ok", "b_denied", "c_offline", "d_ok"]
            parent_pane = app.query_one("#explorer-parent", MillerParentPane)
            lines = parent_pane.render().plain.splitlines()
            denied_y = next(i for i, ln in enumerate(lines) if "b_denied" in ln)
            offline_y = next(i for i, ln in enumerate(lines) if "c_offline" in ln)
            ok_d_y = next(i for i, ln in enumerate(lines) if "d_ok" in ln)

            ev_before = app.event_log.total_events
            await pilot.click("#explorer-parent", offset=(3, denied_y))
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_a))
            assert app.event_log.total_events == ev_before

            await pilot.click("#explorer-parent", offset=(3, offline_y))
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_a))
            assert app.event_log.total_events == ev_before

            # Positive control: clicking accessible sibling DOES navigate
            await pilot.click("#explorer-parent", offset=(3, ok_d_y))
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_d))
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_006_move_parent_skips_inaccessible_siblings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    parent = tmp_path / "workspace_parent"
    ok_a = parent / "a_ok"
    denied_b = parent / "b_denied"
    offline_c = parent / "c_offline"
    ok_d = parent / "d_ok"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    try:
        app = _make_app(tmp_path, initial_path=ok_a, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert [f.name for f in app.explorer_parent_folders] == ["a_ok", "b_denied", "c_offline", "d_ok"]
            app.query_one("#explorer-parent", MillerParentPane).focus()
            await pilot.pause()

            # Forward move skips b_denied (1) and c_offline (2) -> lands on d_ok (3) (T-42)
            await pilot.press("down")
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_d))

            # Backward move skips c_offline (2) and b_denied (1) -> lands on a_ok (0)
            await pilot.press("up")
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_a))
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_006_select_parent_path_blocks_inaccessible_and_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    parent = tmp_path / "workspace_parent"
    ok_a = parent / "a_ok"
    denied_b = parent / "b_denied"
    offline_c = parent / "c_offline"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    try:
        app = _make_app(tmp_path, initial_path=ok_a, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert [f.name for f in app.explorer_parent_folders] == ["a_ok", "b_denied", "c_offline"]

            before_denied = len(app.event_log.entries)
            app.explorer_select_parent_path(str(denied_b))
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_a))
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_denied:])

            before_offline = len(app.event_log.entries)
            app.explorer_select_parent_path(str(offline_c))
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(ok_a))
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_offline:])
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-EXP-007: Inaccessible center folder click rejection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_exp_007_center_click_ignores_denied_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    (root / "alpha_ok").mkdir(parents=True)
    denied = root / "beta_denied"
    (root / "gamma_ok").mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 0

            center = app.query_one("#explorer-center", MillerCurrentPane)
            lines = center.render().plain.splitlines()
            denied_y = next(i for i, ln in enumerate(lines) if "beta_denied" in ln)
            gamma_y = next(i for i, ln in enumerate(lines) if "gamma_ok" in ln)

            # Plain click, Ctrl+click, Shift+click on denied row must all be ignored at the widget
            click_calls: list[tuple[str, int]] = []
            orig_click_select = app.explorer_click_select

            def _spy_click_select(pane: str, idx: int, *, ctrl: bool = False, shift: bool = False) -> None:
                click_calls.append((pane, idx))
                orig_click_select(pane, idx, ctrl=ctrl, shift=shift)

            monkeypatch.setattr(app, "explorer_click_select", _spy_click_select)

            await pilot.click("#explorer-center", offset=(4, denied_y))
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 0
            assert norm_key(app.explorer_dir) == norm_key(str(root))
            assert app.marked.count == 0
            assert click_calls == []

            await pilot.click("#explorer-center", offset=(4, denied_y), control=True)
            await pilot.pause()
            assert app.explorer_folder_cursor == 0
            assert app.marked.count == 0
            assert click_calls == []

            await pilot.click("#explorer-center", offset=(4, denied_y), shift=True)
            await pilot.pause()
            assert app.explorer_folder_cursor == 0
            assert app.marked.count == 0
            assert click_calls == []

            # Positive control: clicking accessible gamma_ok selects index 2
            await pilot.click("#explorer-center", offset=(4, gamma_y))
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 2
            assert click_calls == [("center", 2)]
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_007_center_click_ignores_offline_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "exp_root"
    (root / "alpha_ok").mkdir(parents=True)
    offline = root / "beta_offline"
    offline.mkdir(parents=True)
    (root / "gamma_ok").mkdir(parents=True)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.explorer_folder_cursor == 0

        center = app.query_one("#explorer-center", MillerCurrentPane)
        lines = center.render().plain.splitlines()
        offline_y = next(i for i, ln in enumerate(lines) if "beta_offline" in ln)

        await pilot.click("#explorer-center", offset=(4, offline_y))
        await _wait_workers(app, pilot)
        assert app.explorer_folder_cursor == 0
        assert norm_key(app.explorer_dir) == norm_key(str(root))


# ---------------------------------------------------------------------------
# R-EXP-008: Shaded column-space delimitation in Explorer
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_exp_008_file_table_painted_header_and_metadata_shading(
    tmp_path: Path,
    palette_name: str,
):
    root = tmp_path / "exp_root"
    sub = root / "calibration"
    sub.mkdir(parents=True)
    (sub / "alpha.a2l").write_bytes(b"A" * 512)
    (sub / "zeta.s19").write_bytes(b"Z" * 4096)

    pal = PALETTES[palette_name].tokens
    app = _make_app(
        tmp_path,
        initial_path=root,
        explore=True,
        palette_name=palette_name,
        layout_mode="compact",
    )
    async with app.run_test(size=(150, 38), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # Keep center focused so right-pane rows paint their normal unselected column shading
        app.query_one("#explorer-center", MillerCurrentPane).focus()
        await pilot.pause()

        right_pane = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        rendered = right_pane.render()
        plain = rendered.plain
        lines = plain.splitlines()

        # 1. Full-width column header band painted on pal["elevated"]
        hdr_idx = next(
            i for i, ln in enumerate(lines)
            if "NAME" in ln and "TYPE" in ln and "SIZE" in ln and "MODIFIED" in ln
        )
        hdr_start, hdr_end = _line_offset(plain, hdr_idx)
        assert (hdr_end - hdr_start) >= right_pane.content_size.width
        for pos in range(hdr_start, hdr_end):
            assert _bg_hex(rendered, pos) == pal["elevated"].upper(), (
                f"Header offset {pos - hdr_start} in {palette_name} expected {pal['elevated']} got {_bg_hex(rendered, pos)}"
            )

        # 2. Metadata columns (TYPE, SIZE, MODIFIED) on unselected file row painted on pal["panel"]
        zeta_item = next(f for f in app.explorer_right_listing.files if f.name == "zeta.s19")
        expected_type = zeta_item.ext
        expected_size = fmt_bytes(zeta_item.size)
        expected_mtime = fmt_time(zeta_item.modified)

        row_idx = next(i for i, ln in enumerate(lines) if "zeta.s19" in ln)
        row_start, _row_end = _line_offset(plain, row_idx)

        name_pos = plain.index("zeta.s19", row_start)
        type_pos = plain.index(expected_type, name_pos + len("zeta.s19"))
        size_pos = plain.index(expected_size, type_pos + len(expected_type))
        mtime_pos = plain.index(expected_mtime, size_pos + len(expected_size))

        pane_bg = _widget_bg_hex(right_pane)
        name_bg = _bg_hex(rendered, name_pos) or pane_bg
        assert name_bg == pal["ground"].upper()
        assert name_bg != pal["panel"].upper()

        assert _bg_hex(rendered, type_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, size_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, mtime_pos) == pal["panel"].upper()


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_exp_008_four_explorer_panes_alternating_backgrounds(
    tmp_path: Path,
    palette_name: str,
):
    root = tmp_path / "exp_root"
    (root / "sub").mkdir(parents=True)
    (root / "sub" / "readme.txt").write_text("hello", encoding="utf-8")

    pal = PALETTES[palette_name].tokens
    app = _make_app(
        tmp_path,
        initial_path=root,
        explore=True,
        palette_name=palette_name,
        layout_mode="big",
    )
    async with app.run_test(size=(150, 38), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        parent = app.query_one("#explorer-parent", MillerParentPane)
        center = app.query_one("#explorer-center", MillerCurrentPane)
        right = app.query_one("#explorer-right", ExplorerFilesFinderPane)
        insp = app.query_one("#inspector", DossierInspector)

        for widget in (parent, center, right, insp):
            assert not widget.has_class("hidden")
        assert insp.has_class("explorer-dossier")

        parent_bg = _widget_bg_hex(parent)
        center_bg = _widget_bg_hex(center)
        right_bg = _widget_bg_hex(right)
        insp_bg = _widget_bg_hex(insp)

        assert parent_bg == pal["ground"].upper()
        assert center_bg == pal["panel"].upper()
        assert right_bg == pal["ground"].upper()
        assert insp_bg == pal["panel"].upper()

        assert parent_bg != center_bg
        assert center_bg != right_bg
        assert right_bg != insp_bg


# ---------------------------------------------------------------------------
# R-EXP-009: Auto-skip inaccessible folders on Explorer navigation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_exp_009_load_dir_skips_leading_locked_folder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    first_denied = root / "a_denied"
    second_ok = root / "b_ok"
    second_ok.mkdir(parents=True)
    (second_ok / "ok_file.txt").write_text("ok", encoding="utf-8")
    _setup_denied_dir(first_denied, monkeypatch, cleanup)

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 1
            highlighted = app._explorer_highlighted_folder()
            assert highlighted is not None and highlighted.name == "b_ok"

            # Reloading the same directory with warm health cache selects index 1 immediately (T-39)
            app._explorer_load_dir(str(root))
            assert app.explorer_folder_cursor == 1
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 1
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_009_move_center_skips_denied_and_offline_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    (root / "a_denied_lead").mkdir(parents=True)
    (root / "b_ok").mkdir(parents=True)
    denied_mid = root / "c_denied_mid"
    offline_mid = root / "d_offline_mid"
    (root / "e_ok").mkdir(parents=True)
    denied_tail = root / "f_denied_tail"
    offline_mid.mkdir(parents=True)
    _setup_denied_dir(root / "a_denied_lead", monkeypatch, cleanup)
    _setup_denied_dir(denied_mid, monkeypatch, cleanup)
    _setup_denied_dir(denied_tail, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_mid,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            # Leading denied skipped -> cursor lands on index 1 (b_ok)
            assert app.explorer_folder_cursor == 1

            # Down skips c_denied_mid (2) and d_offline_mid (3) -> lands on index 4 (e_ok) (T-40)
            await pilot.press("down")
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 4

            # End skips trailing f_denied_tail (5) -> stays on last accessible index 4 (e_ok)
            await pilot.press("end")
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 4

            # Up skips d_offline_mid (3) and c_denied_mid (2) -> lands on index 1 (b_ok)
            await pilot.press("up")
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 1

            # Home skips leading a_denied_lead (0) -> stays on first accessible index 1 (b_ok)
            await pilot.press("home")
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 1
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_009_all_locked_cursor_negative_one_no_clamp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "all_locked_root"
    d1 = root / "a_denied"
    d2 = root / "b_offline"
    d2.mkdir(parents=True)
    _setup_denied_dir(d1, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(d2,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert len(app.explorer_center_listing.folders) == 2
            assert app.explorer_folder_cursor == -1
            # Negative control: _explorer_highlighted_folder MUST return None, never clamp -1 to 0 (T-38)
            assert app._explorer_highlighted_folder() is None

            # Navigation keys in all-locked directory remain safe at -1 (T-41)
            for key in ("down", "up", "end", "home"):
                await pilot.press(key)
                await pilot.pause()
                assert app.explorer_folder_cursor == -1
                assert app._explorer_highlighted_folder() is None
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_009_all_locked_renders_zero_selection_notice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "all_locked_root"
    d1 = root / "a_denied"
    d2 = root / "b_offline"
    d2.mkdir(parents=True)
    _setup_denied_dir(d1, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(d2,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True, palette_name="corgi")
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == -1
            center = app.query_one("#explorer-center", MillerCurrentPane)
            rendered = center.render()
            plain = rendered.plain
            lines = plain.splitlines()
            sel_bg = PALETTES["corgi"].tokens["selected"].upper()

            # Zero folder rows highlighted (no selection arrow and no selected background) (T-28)
            for name in ("a_denied", "b_offline"):
                row_idx = next(i for i, ln in enumerate(lines) if name in ln)
                assert not lines[row_idx].lstrip().startswith("▸")
                pos = plain.index(name)
                assert _bg_hex(rendered, pos) != sel_bg

            # Explicit zero-selection / all-locked notice line rendered
            rule_idx = next(i for i, ln in enumerate(lines) if "─" * 5 in ln)
            non_folder_lines = [
                ln.strip().lower()
                for ln in lines[rule_idx + 1 :]
                if ln.strip() and "a_denied" not in ln and "b_offline" not in ln
            ]
            notice_keywords = ("locked", "inaccessible", "accessible", "restricted", "selectable", "unavailable")
            assert any(any(kw in ln for kw in notice_keywords) for ln in non_folder_lines), (
                f"Expected zero-selection notice in MillerCurrentPane, got lines: {non_folder_lines}"
            )
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-EXP-010: Block drill, open, and mark on inaccessible folders
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_exp_010_drill_in_blocks_inaccessible_and_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    (root / "a_ok").mkdir(parents=True)
    denied = root / "b_denied"
    offline = root / "c_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            root_key = norm_key(str(root))

            # Direct drill-in targeting denied folder (index 1) -> blocked + notice logged (T-44)
            app.explorer_folder_cursor = 1
            before_denied = len(app.event_log.entries)
            await pilot.press("right")
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == root_key
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_denied:])

            # Direct drill-in targeting offline folder (index 2) -> blocked + notice logged
            app.explorer_folder_cursor = 2
            before_offline = len(app.event_log.entries)
            app.explorer_drill_in()
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == root_key
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_offline:])
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_010_open_in_workbench_blocks_inaccessible_and_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    (root / "a_ok").mkdir(parents=True)
    denied = root / "b_denied"
    offline = root / "c_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.query_one("#explorer-center", MillerCurrentPane).focus()
            await pilot.pause()

            # Direct open in Workbench on denied folder -> stays in explorer + logs notice (T-45)
            app.explorer_folder_cursor = 1
            before_denied = len(app.event_log.entries)
            await pilot.press("enter")
            await _wait_workers(app, pilot)
            assert app.view_mode == "explorer"
            assert app.root is None
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_denied:])

            # Direct open in Workbench on offline folder -> stays in explorer + logs notice
            app.explorer_folder_cursor = 2
            before_offline = len(app.event_log.entries)
            app.explorer_open_in_workbench()
            await _wait_workers(app, pilot)
            assert app.view_mode == "explorer"
            assert app.root is None
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_offline:])
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_010_toggle_mark_blocks_inaccessible_and_skips_on_advance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    ok_a = root / "a_ok"
    denied = root / "b_denied"
    offline = root / "c_offline"
    ok_d = root / "d_ok"
    ok_a.mkdir(parents=True)
    offline.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)

            # Direct mark on denied folder -> blocked + access notice logged (T-46)
            app.explorer_folder_cursor = 1
            before_denied = len(app.event_log.entries)
            app.explorer_toggle_mark(pane="center", advance=True)
            await pilot.pause()
            assert app.marked.count == 0
            assert not app.marked.contains(str(denied))
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_denied:])

            # Direct mark on offline folder -> blocked + access notice logged
            app.explorer_folder_cursor = 2
            before_offline = len(app.event_log.entries)
            app.explorer_toggle_mark(pane="center", advance=True)
            await pilot.pause()
            assert app.marked.count == 0
            assert not app.marked.contains(str(offline))
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_offline:])

            # Mark on ok_a (index 0) with advance=True -> marks ok_a and skips denied/offline to index 3 (ok_d)
            app.explorer_folder_cursor = 0
            await pilot.press("space")
            await _wait_workers(app, pilot)
            assert app.marked.count == 1
            assert app.marked.contains(str(ok_a))
            assert app.explorer_folder_cursor == 3
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_010_range_step_and_visual_span_exclude_inaccessible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    ok_a = root / "a_ok"
    denied = root / "b_denied"
    offline = root / "c_offline"
    ok_d = root / "d_ok"
    ok_a.mkdir(parents=True)
    offline.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            assert app.explorer_folder_cursor == 0

            # Range step across [ok_a, b_denied, c_offline, ok_d] excludes denied/offline
            await pilot.press("shift+down")
            await _wait_workers(app, pilot)
            marked_keys = {norm_key(it.path) for it in app.marked.items()}
            assert marked_keys == {norm_key(str(ok_a)), norm_key(str(ok_d))}
            assert app.explorer_folder_cursor == 3

            # Visual span from ok_a to ok_d also excludes denied and offline
            app.marked.clear()
            app.explorer_folder_cursor = 0
            await pilot.press("v")
            await pilot.pause()
            await pilot.press("down")
            await _wait_workers(app, pilot)
            vis_keys = {norm_key(it.path) for it in app.marked.items()}
            assert vis_keys == {norm_key(str(ok_a)), norm_key(str(ok_d))}
            assert norm_key(str(denied)) not in vis_keys
            assert norm_key(str(offline)) not in vis_keys

            # Shift+click range across [a_ok, b_denied, c_offline, d_ok] excludes inaccessible rows
            app._explorer_clear_visual()
            app.marked.clear()
            app.explorer_folder_cursor = 0
            app.explorer_mark_anchor_center = 0
            app.explorer_click_select("center", 3, shift=True)
            click_keys = {norm_key(it.path) for it in app.marked.items()}
            assert click_keys == {norm_key(str(ok_a)), norm_key(str(ok_d))}

            # Negative cursor (-1) guard for range, visual, and shift-click actions
            app._explorer_clear_visual()
            app.marked.clear()
            app.explorer_folder_cursor = -1
            app.explorer_mark_anchor_center = None
            app.explorer_range_step("center", 1)
            app.explorer_toggle_visual("center")
            assert app.marked.count == 0
            assert app.explorer_visual_anchor is None
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_exp_010_select_all_excludes_inaccessible_folders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "exp_root"
    ok_a = root / "a_ok"
    denied_b = root / "b_denied"
    offline_c = root / "c_offline"
    ok_d = root / "d_ok"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    all_locked = tmp_path / "all_locked"
    ld1 = all_locked / "x_denied"
    ld2 = all_locked / "y_denied"
    _setup_denied_dir(ld1, monkeypatch, cleanup)
    _setup_denied_dir(ld2, monkeypatch, cleanup)

    try:
        app = _make_app(tmp_path, initial_path=root, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            # T-47: 2 ok + 2 inaccessible -> select_all marks ONLY the 2 accessible folders
            await pilot.press("ctrl+a")
            await pilot.pause()
            marked_keys = {norm_key(it.path) for it in app.marked.items()}
            assert marked_keys == {norm_key(str(ok_a)), norm_key(str(ok_d))}

            # Second Ctrl+A clears those 2 accessible folders cleanly
            await pilot.press("ctrl+a")
            await pilot.pause()
            assert app.marked.count == 0

            # All-locked directory: Ctrl+A marks zero items without crashing
            app._explorer_load_dir(str(all_locked))
            await _wait_workers(app, pilot)
            app.explorer_select_all("center")
            await pilot.pause()
            assert app.marked.count == 0
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-EXP-011: Non-blocking generation-guarded Explorer background loading
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_exp_011_separate_right_and_probe_generations(tmp_path: Path):
    root = tmp_path / "exp_root"
    dir_a = root / "dir_a"
    dir_b = root / "dir_b"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "a.txt").write_text("a", encoding="utf-8")
    (dir_b / "b.txt").write_text("b", encoding="utf-8")

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "explorer_right_generation")
        assert hasattr(app, "explorer_probe_generation")

        r0 = app.explorer_right_generation
        p0 = app.explorer_probe_generation

        # T-48: right-pane dispatch increments explorer_right_generation without changing probe generation
        sentinel_probe_cancel = threading.Event()
        app._explorer_probe_cancel = sentinel_probe_cancel
        g1 = app._explorer_dispatch_right_listing(str(dir_b))
        first_right_cancel = app._explorer_right_cancel
        assert g1 == r0 + 1
        assert app.explorer_right_generation == r0 + 1
        assert app.explorer_probe_generation == p0
        assert not sentinel_probe_cancel.is_set()

        g2 = app._explorer_dispatch_right_listing(str(dir_a))
        assert g2 == g1 + 1
        assert app.explorer_probe_generation == p0
        assert first_right_cancel is not None and first_right_cancel.is_set()
        assert not sentinel_probe_cancel.is_set()

        # T-49: probe dispatch increments explorer_probe_generation and cancels prior probe without touching right gen
        p1 = app._explorer_dispatch_access_probe(str(root), app.explorer_parent_dir, [str(dir_a), str(dir_b)])
        first_probe_cancel = app._explorer_probe_cancel
        assert p1 == p0 + 1
        assert app.explorer_probe_generation == p0 + 1
        assert app.explorer_right_generation == g2
        assert sentinel_probe_cancel.is_set()

        p2 = app._explorer_dispatch_access_probe(str(root), app.explorer_parent_dir, [str(dir_a), str(dir_b)])
        assert p2 == p1 + 1
        assert first_probe_cancel is not None and first_probe_cancel.is_set()
        assert app.explorer_right_generation == g2
        await _wait_workers(app, pilot)


@pytest.mark.asyncio
async def test_r_exp_011_stale_and_mismatched_messages_discarded(tmp_path: Path):
    root = tmp_path / "exp_root"
    dir_a = root / "dir_a"
    dir_b = root / "dir_b"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "real_a.txt").write_text("a", encoding="utf-8")

    # Reach new message classes inside test body so collection never fails on base
    RightMsg = getattr(app_mod, "ExplorerRightListingMessage")
    ProbeMsg = getattr(app_mod, "ExplorerAccessProbeMessage")

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        cur_right = app.explorer_right_listing
        cur_r_gen = app.explorer_right_generation
        cur_p_gen = app.explorer_probe_generation

        bogus_listing = DirListing(
            path=str(dir_a),
            folders=(),
            files=(FileItem(name="STALE_GHOST.txt", path=str(dir_a / "STALE_GHOST.txt"), size=1, modified=None, ext="TXT"),),
        )
        # T-50: stale right-listing generation discarded
        app.post_message(RightMsg(generation=cur_r_gen - 1, target_path=str(dir_a), listing=bogus_listing))
        await pilot.pause()
        assert [f.name for f in app.explorer_right_listing.files] == [f.name for f in cur_right.files]
        assert "STALE_GHOST.txt" not in [f.name for f in app.explorer_right_listing.files]

        # Matching generation but wrong target_path discarded
        wrong_target_listing = DirListing(
            path=str(dir_b),
            folders=(),
            files=(FileItem(name="WRONG_TARGET.txt", path=str(dir_b / "WRONG_TARGET.txt"), size=1, modified=None, ext="TXT"),),
        )
        app.post_message(RightMsg(generation=cur_r_gen, target_path=str(dir_b), listing=wrong_target_listing))
        await pilot.pause()
        assert "WRONG_TARGET.txt" not in [f.name for f in app.explorer_right_listing.files]

        # T-51: stale access-probe generation discarded
        app.post_message(
            ProbeMsg(
                generation=cur_p_gen - 1,
                dir_path=app.explorer_dir,
                parent_dir=app.explorer_parent_dir,
                access_map={norm_key(str(dir_a)): "denied"},
            )
        )
        await pilot.pause()
        assert app.explorer_center_listing.folders[0].access == "ok"

        # Matching probe generation but wrong dir_path discarded
        app.post_message(
            ProbeMsg(
                generation=cur_p_gen,
                dir_path=str(tmp_path / "some_other_dir"),
                parent_dir=None,
                access_map={norm_key(str(dir_a)): "denied"},
            )
        )
        await pilot.pause()
        assert app.explorer_center_listing.folders[0].access == "ok"


@pytest.mark.asyncio
async def test_r_exp_011_wrong_mode_messages_discarded(tmp_path: Path):
    root = tmp_path / "exp_root"
    dir_a = root / "dir_a"
    dir_a.mkdir(parents=True)
    (dir_a / "real_a.txt").write_text("a", encoding="utf-8")

    RightMsg = getattr(app_mod, "ExplorerRightListingMessage")
    ProbeMsg = getattr(app_mod, "ExplorerAccessProbeMessage")

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # Switch to workbench mode while keeping current generation counters intact
        app.view_mode = "workbench"
        cur_r_gen = app.explorer_right_generation
        cur_p_gen = app.explorer_probe_generation

        bogus_listing = DirListing(
            path=str(dir_a),
            folders=(),
            files=(FileItem(name="WRONG_MODE.txt", path=str(dir_a / "WRONG_MODE.txt"), size=1, modified=None, ext="TXT"),),
        )
        app.post_message(RightMsg(generation=cur_r_gen, target_path=str(dir_a), listing=bogus_listing))
        app.post_message(
            ProbeMsg(
                generation=cur_p_gen,
                dir_path=app.explorer_dir,
                parent_dir=app.explorer_parent_dir,
                access_map={norm_key(str(dir_a)): "denied"},
            )
        )
        await pilot.pause()

        assert "WRONG_MODE.txt" not in [f.name for f in app.explorer_right_listing.files]
        assert app.explorer_center_listing.folders[0].access == "ok"


@pytest.mark.asyncio
async def test_r_exp_011_probe_marks_highlighted_denied_shifts_and_resyncs(tmp_path: Path):
    root = tmp_path / "exp_root"
    dir_a = root / "dir_a"
    dir_b = root / "dir_b"
    dir_a.mkdir(parents=True)
    dir_b.mkdir(parents=True)
    (dir_a / "only_in_a.txt").write_text("a", encoding="utf-8")
    (dir_b / "only_in_b.txt").write_text("b", encoding="utf-8")

    ProbeMsg = getattr(app_mod, "ExplorerAccessProbeMessage")

    app = _make_app(tmp_path, initial_path=root, explore=True)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.explorer_folder_cursor == 0
        assert "only_in_a.txt" in [f.name for f in app.explorer_right_listing.files]

        r_gen_before = app.explorer_right_generation
        p_gen = app.explorer_probe_generation

        # T-52: matching probe marks folder 0 denied -> shifts cursor to folder 1 and re-dispatches right listing
        app.post_message(
            ProbeMsg(
                generation=p_gen,
                dir_path=app.explorer_dir,
                parent_dir=app.explorer_parent_dir,
                access_map={
                    norm_key(str(dir_a)): "denied",
                    norm_key(str(dir_b)): "ok",
                },
            )
        )
        await _wait_workers(app, pilot)

        assert app.explorer_center_listing.folders[0].access == "denied"
        assert app.explorer_folder_cursor == 1
        assert app.explorer_right_generation > r_gen_before
        assert norm_key(app.explorer_right_listing.path) == norm_key(str(dir_b))
        assert "only_in_b.txt" in [f.name for f in app.explorer_right_listing.files]


@pytest.mark.asyncio
async def test_r_exp_011_workers_cancelled_on_exit_and_drill_guards_stale_right(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    # Separate unprobed roots guarantee cache misses so each cancellation check exercises live workers
    root_1 = tmp_path / "root_1"
    r1_a = root_1 / "dir_a"
    r1_a.mkdir(parents=True)

    root_2 = tmp_path / "root_2"
    r2_c = root_2 / "dir_c"
    r2_c.mkdir(parents=True)

    root_3 = tmp_path / "root_3"
    r3_a = root_3 / "dir_e"
    r3_b = root_3 / "dir_f"
    r3_a.mkdir(parents=True)
    (r3_a / "leaf_only.txt").write_text("leaf", encoding="utf-8")
    (r3_b / "nested_sub").mkdir(parents=True)

    root_4 = tmp_path / "root_4"
    r4_g = root_4 / "dir_g"
    r4_g.mkdir(parents=True)

    gate = threading.Event()
    orig_scandir = os.scandir
    gated_keys = {norm_key(str(r1_a)), norm_key(str(r2_c)), norm_key(str(r4_g))}

    def _gated_scandir(path="."):
        if norm_key(str(os.fspath(path))) in gated_keys:
            gate.wait(timeout=2.0)
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", _gated_scandir)
    unmount_right_ev: threading.Event | None = None
    unmount_probe_ev: threading.Event | None = None

    try:
        app = _make_app(tmp_path, initial_path=root_1, explore=True)
        async with app.run_test(size=(140, 36), notifications=False) as pilot:
            await pilot.pause()
            # 1. action_toggle_explorer cancels active right-listing and probe workers
            r_ev_1 = app._explorer_right_cancel
            p_ev_1 = app._explorer_probe_cancel
            assert r_ev_1 is not None and not r_ev_1.is_set()
            assert p_ev_1 is not None and not p_ev_1.is_set()
            await pilot.press("f")
            await pilot.pause()
            assert r_ev_1.is_set()
            assert p_ev_1.is_set()
            gate.set()
            await _wait_workers(app, pilot)

            # 2. load_folder cancels active Explorer workers
            await pilot.press("f")
            await pilot.pause()
            gate.clear()
            app._explorer_load_dir(str(root_2))
            await pilot.pause()
            r_ev_2 = app._explorer_right_cancel
            p_ev_2 = app._explorer_probe_cancel
            assert r_ev_2 is not None and not r_ev_2.is_set()
            assert p_ev_2 is not None and not p_ev_2.is_set()
            app.load_folder(str(root_3))
            await pilot.pause()
            assert r_ev_2.is_set()
            assert p_ev_2.is_set()
            gate.set()
            await _wait_workers(app, pilot)

            # 3. Stale right-listing guard in explorer_drill_in (interfaces.md)
            await pilot.press("f")
            await _wait_workers(app, pilot)
            app._explorer_load_dir(str(root_3))
            await _wait_workers(app, pilot)
            # Highlight dir_f (index 1, has nested_sub) while right_listing still holds dir_e's leaf listing
            app.explorer_folder_cursor = 1
            app.explorer_right_listing = DirListing(
                path=str(r3_a),
                folders=(),
                files=(FileItem(name="leaf_only.txt", path=str(r3_a / "leaf_only.txt"), size=4, modified=None, ext="TXT"),),
            )
            app.explorer_drill_in()
            await _wait_workers(app, pilot)
            assert norm_key(app.explorer_dir) == norm_key(str(r3_b))

            # 4. Capture fresh active cancel events right before exiting run_test (on_unmount)
            gate.clear()
            app._explorer_load_dir(str(root_4))
            await pilot.pause()
            unmount_right_ev = app._explorer_right_cancel
            unmount_probe_ev = app._explorer_probe_cancel
            assert unmount_right_ev is not None and not unmount_right_ev.is_set()
            assert unmount_probe_ev is not None and not unmount_probe_ev.is_set()
    finally:
        gate.set()

    assert unmount_right_ev is not None and unmount_right_ev.is_set()
    assert unmount_probe_ev is not None and unmount_probe_ev.is_set()
