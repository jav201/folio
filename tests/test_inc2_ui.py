"""Independent UI & Pilot tests for folio increment 2 (ui file group).

Covers R-QD-001, R-QD-002, R-QD-003, R-WB-001, R-WB-002, R-PB-001, R-PB-002,
and R-PB-003 against the frozen contracts in .dev-flow/inc-2/interfaces.md.
"""
from __future__ import annotations

import errno
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterable

import pytest
from rich.console import Console
from rich.text import Text
from textual.widgets import Input

import folio
import folio.app as app_mod
from folio.app import FolioApp
from folio.bookmarks import BookmarkStore
from folio.explorer import AnchorRoot, DirListing, FileItem, FolderItem
from folio.models import Entry, fmt_bytes, fmt_count, fmt_time, norm_key
from folio.themes import PALETTES
from folio.widgets import DossierInspector, FolioTree, QuickDock, SecondaryFolderPane

_CONSOLE = Console(color_system="truecolor")

_LOCKED_GRAY_BY_PALETTE: dict[str, str] = {
    "corgi": "#6E6E6E",
    "darkside": "#6E6E6E",
    "ledger": "#756F63",
}

_BAR_GLYPHS = frozenset("█▏▎▍▌▋▊▉░⣿⡇━─")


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


def _patch_isdir_permission_error(
    monkeypatch: pytest.MonkeyPatch,
    sentinel: str,
) -> None:
    orig_isdir = os.path.isdir
    orig_path_is_dir = Path.is_dir
    orig_stat = os.stat

    def _wrapped_isdir(path):
        if sentinel in str(path):
            raise PermissionError(errno.EACCES, "Access denied", str(path))
        return orig_isdir(path)

    def _wrapped_path_is_dir(self):
        if sentinel in str(self):
            raise PermissionError(errno.EACCES, "Access denied", str(self))
        return orig_path_is_dir(self)

    def _wrapped_stat(path, *args, **kwargs):
        if sentinel in str(path):
            raise PermissionError(errno.EACCES, "Access denied", str(path))
        return orig_stat(path, *args, **kwargs)

    monkeypatch.setattr(os.path, "isdir", _wrapped_isdir)
    monkeypatch.setattr(Path, "is_dir", _wrapped_path_is_dir)
    monkeypatch.setattr(os, "stat", _wrapped_stat)


# ---------------------------------------------------------------------------
# R-QD-001: Non-blocking QuickDock pin availability rendering
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_qd_001_render_uses_health_cache_zero_sync_isdir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    ok_pin = tmp_path / "pin_ok"
    denied_pin = tmp_path / "pin_denied"
    offline_pin = tmp_path / "pin_offline"
    root.mkdir()
    ok_pin.mkdir()
    offline_pin.mkdir()
    _setup_denied_dir(denied_pin, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_pin,))

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(ok_pin), label="PinOK")
    store.pin(str(denied_pin), label="PinDeny")
    store.pin(str(offline_pin), label="PinOff")

    try:
        app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
        async with app.run_test(size=(130, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)

            # Negative control (T-65): QuickDock.render MUST NOT call os.path.isdir or Path.is_dir
            def _forbid_os_isdir(path):
                raise AssertionError(f"Synchronous os.path.isdir called during QuickDock.render: {path}")

            def _forbid_path_is_dir(self):
                raise AssertionError(f"Synchronous Path.is_dir called during QuickDock.render: {self}")

            monkeypatch.setattr(os.path, "isdir", _forbid_os_isdir)
            monkeypatch.setattr(Path, "is_dir", _forbid_path_is_dir)

            dock = app.query_one("#dock", QuickDock)
            rendered = dock.render()
            lines = rendered.plain.splitlines()

            assert app.health_cache.get(str(ok_pin)) == "ok"
            assert app.health_cache.get(str(denied_pin)) == "denied"
            assert app.health_cache.get(str(offline_pin)) == "offline"

            ok_line = next(ln for ln in lines if "PinOK" in ln)
            denied_line = next(ln for ln in lines if "PinDeny" in ln)
            offline_line = next(ln for ln in lines if "PinOff" in ln)

            assert "!" not in ok_line
            assert "!" in denied_line
            assert "!" in offline_line
            assert _fg_hex(rendered, "PinOff") != _fg_hex(rendered, "PinOK")

            # Live cache lookup check: marking PinOK offline in health_cache shows '!' with zero isdir I/O
            app.health_cache.set(str(ok_pin), "offline")
            rendered_2 = dock.render()
            ok_line_2 = next(ln for ln in rendered_2.plain.splitlines() if "PinOK" in ln)
            assert "!" in ok_line_2
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_qd_001_activate_item_permission_error_no_crash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    hostile_pin = tmp_path / "perm_denied_pin"
    root.mkdir()
    hostile_pin.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(hostile_pin), label="HostilePin")

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert app.root is not None
        orig_root_key = norm_key(app.root.path)

        # T-81: PermissionError during QuickDock.action_activate_item handled via safe_is_dir without crashing
        dock = app.query_one("#dock", QuickDock)
        dock.focus()
        dock.cursor = 0
        await pilot.pause()

        _patch_isdir_permission_error(monkeypatch, "perm_denied_pin")
        before = len(app.event_log.entries)
        dock.action_activate_item()
        await pilot.pause()

        assert app.root is not None
        assert norm_key(app.root.path) == orig_root_key
        assert any(sev in {"error", "warning"} for _, sev, _ in app.event_log.entries[before:])


@pytest.mark.asyncio
async def test_r_qd_001_bookmark_label_sanitized_in_render(tmp_path: Path):
    root = tmp_path / "wb_root"
    pin_esc = tmp_path / "pin_esc"
    pin_nl = tmp_path / "pin_nl"
    pin_ok = tmp_path / "pin_ok"
    for p in (root, pin_esc, pin_nl, pin_ok):
        p.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(pin_esc), label="a\x1b]52;c;dGVzdA==\x1b\\\x1b[31mR\x1b[0mb\x9b2J")
    store.pin(str(pin_nl), label="ev\ninj\rrow")
    store.pin(str(pin_ok), label="CleanPin")

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        dock = app.query_one("#dock", QuickDock)
        rendered = dock.render()
        plain = rendered.plain
        lines = plain.splitlines()

        assert "\x1b" not in plain
        assert "\x9b" not in plain
        assert "]52;" not in plain
        assert "[31m" not in plain

        nl_y = next(i for i, ln in enumerate(lines) if "ev" in ln)
        ok_y = next(i for i, ln in enumerate(lines) if "CleanPin" in ln)
        assert "inj" in lines[nl_y]
        assert ok_y == nl_y + 1
        row_by_path = {val: y for kind, val, y in dock._row_items if kind == "pin"}
        assert row_by_path.get(str(pin_ok.resolve())) == ok_y or row_by_path.get(str(pin_ok)) == ok_y


def test_r_qd_001_widgets_fresh_import_no_circular_dependency():
    src_root = str(Path(folio.__file__).resolve().parent.parent)
    env = dict(os.environ)
    env["PYTHONPATH"] = src_root
    code = (
        "import sys; "
        "import folio.widgets as w; "
        "assert 'folio.explorer_widgets' not in sys.modules, "
        "'folio.widgets must not import folio.explorer_widgets at top level'; "
        "assert callable(getattr(w, '_single_line', None)), 'missing local _single_line'; "
        "assert callable(getattr(w, '_locked_ink', None)), 'missing local _locked_ink'; "
        "assert callable(getattr(w, '_safe_norm_key', None)), 'missing local _safe_norm_key'; "
        "import folio.explorer_widgets as ew; "
        "assert ew is not None"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Fresh import failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"


# ---------------------------------------------------------------------------
# R-QD-002: Compact QuickDock Drives strip
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("term_size", ((110, 24), (120, 34)))
async def test_r_qd_002_drives_strip_visible_at_compact_and_standard_heights(
    tmp_path: Path,
    term_size: tuple[int, int],
):
    root = tmp_path / "wb_root"
    root.mkdir()
    for i in range(6):
        (root / f"marked_{i}.txt").write_text(f"payload {i}", encoding="utf-8")

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    active_pins: list[Path] = []
    for i in range(5):
        p = tmp_path / f"active_pin_{i}"
        p.mkdir()
        store.pin(str(p), label=f"ActPin{i}", group="Work")
        active_pins.append(p)
    for g_idx in range(4):
        gp = tmp_path / f"other_grp_{g_idx}"
        gp.mkdir()
        store.pin(str(gp), label=f"GrpPin{g_idx}", group=f"Group{g_idx}")
    recent_dirs: list[Path] = []
    for r_idx in range(3):
        rp = tmp_path / f"recent_{r_idx}"
        rp.mkdir()
        store.record_recent(str(rp))
        recent_dirs.append(rp)
    store.set_pref("active_group", "Work")

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=term_size, notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # Populate marked queue with 5 files so all optional QuickDock sections compete for height
        marked_entries = [
            Entry(
                uid=norm_key(str(root / f"marked_{i}.txt")),
                name=f"marked_{i}.txt",
                kind="file",
                path=str(root / f"marked_{i}.txt"),
                size=16,
                filetype="TXT",
            )
            for i in range(5)
        ]
        app.marked.mark_many(marked_entries, str(root))
        app.active_group = "Work"
        dock = app.query_one("#dock", QuickDock)
        dock.refresh()
        await pilot.pause()

        assert not dock.has_class("hidden")
        rendered = dock.render()
        lines = rendered.plain.splitlines()
        viewport_h = dock.content_size.height

        drives_y = next((i for i, ln in enumerate(lines) if "DRIVES" in ln), None)
        assert drives_y is not None, f"DRIVES strip missing at {term_size}:\n{rendered.plain}"
        assert drives_y < viewport_h, (
            f"DRIVES heading at line {drives_y} is clipped outside viewport height {viewport_h} at {term_size}"
        )

        # At least one system anchor label is rendered visibly beneath DRIVES inside the viewport
        first_anchor_lbl = app.explorer_anchors[0].label
        chip_y = next(
            (i for i in range(drives_y + 1, len(lines)) if first_anchor_lbl in lines[i]),
            None,
        )
        assert chip_y is not None, f"Expected anchor {first_anchor_lbl!r} under DRIVES:\n{rendered.plain}"
        assert chip_y < viewport_h, (
            f"DRIVES chip line {chip_y} clipped outside viewport height {viewport_h} at {term_size}"
        )

        # _collect_items() ordering preserved for keyboard navigation (pins -> other groups -> recents)
        collected = dock._collect_items()
        kinds = [k for k, _ in collected]
        pin_positions = [i for i, k in enumerate(kinds) if k == "pin"]
        grp_positions = [i for i, k in enumerate(kinds) if k == "group"]
        rec_positions = [i for i, k in enumerate(kinds) if k == "recent"]
        assert len(pin_positions) == len(active_pins)
        assert grp_positions and max(pin_positions) < min(grp_positions)
        if rec_positions:
            assert max(grp_positions) < min(rec_positions)


@pytest.mark.asyncio
async def test_r_qd_002_drive_badges_and_two_row_wrapping(tmp_path: Path):
    root = tmp_path / "wb_root"
    root.mkdir()
    dirs = {name: (tmp_path / f"drv_{name}") for name in ("home", "c", "d", "n", "r", "z", "e", "f", "g", "h")}
    for d in dirs.values():
        d.mkdir()

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # T-66: local ok, remote ok (R:NET), local offline (N:!), remote + offline (Z:NET!)
        app.explorer_anchors = (
            AnchorRoot("~", str(dirs["home"]), "home", is_remote=False),
            AnchorRoot("C:", str(dirs["c"]), "drive", is_remote=False),
            AnchorRoot("D:", str(dirs["d"]), "drive", is_remote=False),
            AnchorRoot("N:", str(dirs["n"]), "drive", is_remote=False),
            AnchorRoot("R:", str(dirs["r"]), "drive", is_remote=True),
            AnchorRoot("Z:", str(dirs["z"]), "drive", is_remote=True),
        )
        app.health_cache.set(str(dirs["home"]), "ok")
        app.health_cache.set(str(dirs["c"]), "ok")
        app.health_cache.set(str(dirs["d"]), "ok")
        app.health_cache.set(str(dirs["n"]), "offline")
        app.health_cache.set(str(dirs["r"]), "ok")
        app.health_cache.set(str(dirs["z"]), "offline")

        dock = app.query_one("#dock", QuickDock)
        rendered = dock.render()
        lines = rendered.plain.splitlines()
        drives_y = next((i for i, ln in enumerate(lines) if "DRIVES" in ln), None)
        assert drives_y is not None, f"DRIVES strip missing:\n{rendered.plain}"

        chip_lines = [ln for ln in lines[drives_y + 1 :] if ln.strip()]
        assert len(chip_lines) == 2, f"Expected 6 anchors to wrap onto 2 rows, got {chip_lines!r}"
        assert all(len(ln) <= dock.content_size.width for ln in chip_lines)
        drives_block = "\n".join(chip_lines)

        assert "C:" in drives_block and "C:NET" not in drives_block and "C:!" not in drives_block
        assert "N:!" in drives_block and "N:NET" not in drives_block
        assert "R:NET" in drives_block and "R:NET!" not in drives_block
        assert "Z:NET!" in drives_block

        # Overflow cap: 10 anchors still cap at most 2 chip rows
        app.explorer_anchors = app.explorer_anchors + (
            AnchorRoot("E:", str(dirs["e"]), "drive", is_remote=False),
            AnchorRoot("F:", str(dirs["f"]), "drive", is_remote=False),
            AnchorRoot("G:", str(dirs["g"]), "drive", is_remote=False),
            AnchorRoot("H:", str(dirs["h"]), "drive", is_remote=False),
        )
        lines_many = dock.render().plain.splitlines()
        drives_y_many = next(i for i, ln in enumerate(lines_many) if "DRIVES" in ln)
        chip_lines_many = [ln for ln in lines_many[drives_y_many + 1 :] if ln.strip()]
        assert 1 <= len(chip_lines_many) <= 2


@pytest.mark.asyncio
async def test_r_qd_002_drive_chip_click_unfocused_focused_and_offline_block(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    home_dir = tmp_path / "home_anchor"
    drv_a = tmp_path / "drive_a"
    drv_b = tmp_path / "drive_b"
    drv_off = tmp_path / "drive_off"
    for p in (root, home_dir, drv_a, drv_b, drv_off):
        p.mkdir()

    app = _make_app(tmp_path, initial_path=root)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.explorer_anchors = (
            AnchorRoot("~", str(home_dir), "home", is_remote=False),
            AnchorRoot("D1:", str(drv_a), "drive", is_remote=False),
            AnchorRoot("D2", str(drv_b), "drive", is_remote=False),
            AnchorRoot("N1:", str(drv_off), "drive", is_remote=False),
        )
        app.health_cache.set(str(home_dir), "ok")
        app.health_cache.set(str(drv_a), "ok")
        app.health_cache.set(str(drv_b), "ok")
        app.health_cache.set(str(drv_off), "offline")

        dock = app.query_one("#dock", QuickDock)
        dock.refresh()
        await pilot.pause()

        open_calls: list[str] = []
        orig_open_drive = getattr(app, "open_drive_anchor")

        def _spy_open_drive(path: str) -> None:
            open_calls.append(path)
            orig_open_drive(path)

        monkeypatch.setattr(app, "open_drive_anchor", _spy_open_drive)

        def _chip_coords(label: str, *, char_offset: int = 0) -> tuple[int, int]:
            lines = dock.render().plain.splitlines()
            drives_y = next(i for i, ln in enumerate(lines) if "DRIVES" in ln)
            chip_y = next(i for i in range(drives_y + 1, len(lines)) if label in lines[i])
            col = lines[chip_y].index(label) + char_offset
            ox = (dock.content_region.x - dock.region.x) + col
            oy = (dock.content_region.y - dock.region.y) + chip_y
            return ox, oy

        # 1. T-67 unfocused #dock: clicking D1: navigates to drv_a
        app.query_one("#tree", FolioTree).focus()
        await pilot.pause()
        assert not dock.has_focus
        ox_a, oy_a = _chip_coords("D1:", char_offset=1)
        await pilot.click("#dock", offset=(ox_a, oy_a))
        await _wait_workers(app, pilot)
        assert open_calls and norm_key(open_calls[-1]) == norm_key(str(drv_a))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(drv_a))

        # 2. T-67 focused #dock (:focus adds border-left): clicking exact left edge of 2-char D2 navigates to drv_b
        dock.focus()
        await pilot.pause()
        assert dock.has_focus
        ox_b, oy_b = _chip_coords("D2", char_offset=0)
        await pilot.click("#dock", offset=(ox_b, oy_b))
        await _wait_workers(app, pilot)
        assert norm_key(open_calls[-1]) == norm_key(str(drv_b))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(drv_b))

        # 3. Cached offline drive chip N1: blocks navigation with a warning notice
        dock.focus()
        await pilot.pause()
        before_ev = len(app.event_log.entries)
        ox_off, oy_off = _chip_coords("N1:", char_offset=1)
        await pilot.click("#dock", offset=(ox_off, oy_off))
        await _wait_workers(app, pilot)
        assert norm_key(open_calls[-1]) == norm_key(str(drv_off))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(drv_b))
        assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before_ev:])


@pytest.mark.asyncio
async def test_r_qd_002_open_drive_anchor_mode_routing_and_guards(tmp_path: Path):
    wb_root = tmp_path / "wb_root"
    drv_wb = tmp_path / "drv_wb"
    drv_pb = tmp_path / "drv_pb"
    drv_exp = tmp_path / "drv_exp"
    drv_off = tmp_path / "drv_off"
    for p in (wb_root, drv_wb, drv_pb, drv_exp, drv_off):
        p.mkdir()

    app = _make_app(tmp_path, initial_path=wb_root)
    async with app.run_test(size=(140, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        # 1. Workbench routing (T-77)
        app.open_drive_anchor(str(drv_wb))
        await _wait_workers(app, pilot)
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(drv_wb))

        # 2. Dual-split Pane B routing when Pane B is active
        app.action_toggle_dual_split()
        app.action_focus_pane_b()
        await _wait_workers(app, pilot)
        assert app.dual_open and app.dual_active_pane == "B"
        app.open_drive_anchor(str(drv_pb))
        await _wait_workers(app, pilot)
        assert norm_key(app.pane_b_dir) == norm_key(str(drv_pb))
        assert app.root is not None and norm_key(app.root.path) == norm_key(str(drv_wb))

        # 3. Explorer routing when in Explorer mode (and Pane B not active)
        app.action_toggle_dual_split()
        app.action_toggle_explorer()
        await _wait_workers(app, pilot)
        assert app.view_mode == "explorer"
        app.open_drive_anchor(str(drv_exp))
        await _wait_workers(app, pilot)
        assert norm_key(app.explorer_dir) == norm_key(str(drv_exp))

        # 4. Invalid paths and cached offline/denied paths blocked without crashing
        app.health_cache.set(str(drv_off), "offline")
        before = len(app.event_log.entries)
        app.open_drive_anchor("")
        app.open_drive_anchor("bad\x00drive")
        app.open_drive_anchor(str(drv_off))
        await pilot.pause()
        assert norm_key(app.explorer_dir) == norm_key(str(drv_exp))
        assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])


# ---------------------------------------------------------------------------
# R-QD-003: Background pin and anchor health refresh
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_qd_003_dispatch_increments_cancels_and_never_mutates_cache_off_thread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    root = tmp_path / "wb_root"
    pin_a = tmp_path / "pin_a"
    pin_b = tmp_path / "pin_b"
    for p in (root, pin_a, pin_b):
        p.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(pin_a), label="PinA")
    store.pin(str(pin_b), label="PinB")

    main_tid = threading.get_ident()
    off_thread_mutations: list[tuple[str, int]] = []
    probe_cache_args: list[object] = []

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "pin_health_generation")
        assert hasattr(app, "_dispatch_pin_health_refresh")

        orig_set = app.health_cache.set
        orig_get_or_probe = app.health_cache.get_or_probe
        orig_probe_map = app_mod.probe_folder_access_map

        def _spy_set(path, state):
            if threading.get_ident() != main_tid:
                off_thread_mutations.append(("set", threading.get_ident()))
            return orig_set(path, state)

        def _spy_get_or_probe(path, probe_fn=None):
            if threading.get_ident() != main_tid:
                off_thread_mutations.append(("get_or_probe", threading.get_ident()))
            return orig_get_or_probe(path, probe_fn=probe_fn)

        def _spy_probe_map(paths, *, health_cache=None, cancel_event=None, probe_fn=None):
            probe_cache_args.append(health_cache)
            return orig_probe_map(
                paths,
                health_cache=health_cache,
                cancel_event=cancel_event,
                probe_fn=probe_fn,
            )

        monkeypatch.setattr(app.health_cache, "set", _spy_set)
        monkeypatch.setattr(app.health_cache, "get_or_probe", _spy_get_or_probe)
        monkeypatch.setattr(app_mod, "probe_folder_access_map", _spy_probe_map)

        # T-75: consecutive dispatches increment generation and cancel the previous worker
        g0 = app.pin_health_generation
        g1 = app._dispatch_pin_health_refresh()
        cancel_1 = app._pin_health_cancel
        assert g1 == g0 + 1
        assert app.pin_health_generation == g1
        assert cancel_1 is not None

        g2 = app._dispatch_pin_health_refresh()
        assert g2 == g1 + 1
        assert app.pin_health_generation == g2
        assert cancel_1.is_set()

        await _wait_workers(app, pilot)
        # F-4: worker must NEVER mutate app.health_cache directly off-thread
        assert off_thread_mutations == [], f"Worker mutated health_cache off-thread: {off_thread_mutations}"
        assert all(hc is None for hc in probe_cache_args), f"Expected health_cache=None in worker: {probe_cache_args}"


@pytest.mark.asyncio
async def test_r_qd_003_message_discards_stale_and_applies_matching_generation(tmp_path: Path):
    root = tmp_path / "wb_root"
    pin_a = tmp_path / "pin_a"
    root.mkdir()
    pin_a.mkdir()

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(pin_a), label="PinAlpha")

    PinHealthMsg = getattr(app_mod, "PinHealthMessage")

    app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
    async with app.run_test(size=(130, 34), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.health_cache.set(str(pin_a), "ok")
        app.pin_health_generation = 2

        # T-76 negative control: stale generation 1 carrying "offline" MUST be discarded leaving health_cache unchanged
        app.post_message(PinHealthMsg(generation=1, access_map={norm_key(str(pin_a)): "offline"}))
        await pilot.pause()
        assert app.health_cache.get(str(pin_a)) == "ok"
        dock = app.query_one("#dock", QuickDock)
        alpha_line_before = next(ln for ln in dock.render().plain.splitlines() if "PinAlpha" in ln)
        assert "!" not in alpha_line_before

        # Matching generation 2 writes into health_cache and refreshes QuickDock
        app.post_message(PinHealthMsg(generation=2, access_map={norm_key(str(pin_a)): "offline"}))
        await pilot.pause()
        assert app.health_cache.get(str(pin_a)) == "offline"
        alpha_line_after = next(ln for ln in dock.render().plain.splitlines() if "PinAlpha" in ln)
        assert "!" in alpha_line_after


@pytest.mark.asyncio
async def test_r_qd_003_lifecycle_rescan_invalidation_and_unmount_cancel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    ok_pin = tmp_path / "pin_ok"
    denied_pin = tmp_path / "pin_denied"
    gated_pin = tmp_path / "pin_gated"
    extra_pin = tmp_path / "pin_extra"
    for p in (root, ok_pin, gated_pin, extra_pin):
        p.mkdir()
    _setup_denied_dir(denied_pin, monkeypatch, cleanup)

    bm_file = tmp_path / "_isolated_folio_home" / "bookmarks.json"
    store = BookmarkStore(storage_path=bm_file)
    store.pin(str(ok_pin), label="PinOK")
    store.pin(str(denied_pin), label="PinDeny")

    gate = threading.Event()
    gate.set()  # open during initial mount & rescan checks
    orig_scandir = os.scandir
    gated_key = norm_key(str(gated_pin))

    def _gated_scandir(path="."):
        if norm_key(str(os.fspath(path))) == gated_key:
            gate.wait(timeout=2.0)
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", _gated_scandir)
    unmount_cancel_ev: threading.Event | None = None
    unmount_gen_before = 0

    try:
        app = _make_app(tmp_path, initial_path=root, bookmarks_path=bm_file)
        async with app.run_test(size=(130, 34), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            # 1. on_mount dispatched pin health refresh and cached denied pin
            assert app.pin_health_generation >= 1
            assert app.health_cache.get(str(denied_pin)) == "denied"
            assert app.health_cache.get(str(ok_pin)) == "ok"

            # 2. action_rescan in Workbench mode invalidates health_cache and re-dispatches
            app.health_cache.set(str(ok_pin), "offline")
            gen_wb = app.pin_health_generation
            app.action_rescan()
            await _wait_workers(app, pilot)
            assert app.pin_health_generation > gen_wb
            assert app.health_cache.get(str(ok_pin)) == "ok"

            # 3. action_rescan in Explorer mode also invalidates health_cache and re-dispatches
            app.action_toggle_explorer()
            await _wait_workers(app, pilot)
            assert app.view_mode == "explorer"
            app.health_cache.set(str(ok_pin), "offline")
            gen_exp = app.pin_health_generation
            app.action_rescan()
            await _wait_workers(app, pilot)
            assert app.pin_health_generation > gen_exp
            assert app.health_cache.get(str(ok_pin)) == "ok"

            # 4. Returning from Explorer to Workbench dispatches pin health refresh
            gen_ret = app.pin_health_generation
            app.action_toggle_explorer()
            await _wait_workers(app, pilot)
            assert app.view_mode == "workbench"
            assert app.pin_health_generation > gen_ret

            # 5. Pin toggle dispatches pin health refresh
            gen_pin = app.pin_health_generation
            app.action_pin_toggle()
            await _wait_workers(app, pilot)
            assert app.pin_health_generation > gen_pin

            # 6. on_unmount cancels active pin-health worker and bumps generation
            app.bookmarks.pin(str(gated_pin), label="GatedPin")
            gate.clear()
            unmount_gen_before = app._dispatch_pin_health_refresh()
            unmount_cancel_ev = app._pin_health_cancel
            assert unmount_cancel_ev is not None and not unmount_cancel_ev.is_set()

        # Exited run_test -> on_unmount must have cancelled worker and incremented generation
        assert unmount_cancel_ev is not None and unmount_cancel_ev.is_set()
        assert app.pin_health_generation > unmount_gen_before
    finally:
        gate.set()
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-WB-001: Shaded column-space delimitation in Workbench tree
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_wb_001_painted_header_and_metadata_shading_all_palettes(
    tmp_path: Path,
    palette_name: str,
):
    root = tmp_path / "wb_root"
    sub = root / "alpha_dir"
    sub.mkdir(parents=True)
    (sub / "inside.txt").write_bytes(b"X" * 128)
    (root / "zeta.s19").write_bytes(b"Z" * 4096)

    pal = PALETTES[palette_name].tokens
    app = _make_app(tmp_path, initial_path=root, palette_name=palette_name, layout_mode="compact")
    async with app.run_test(size=(185, 38), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        tree.cursor = 0  # keep root selected so zeta.s19 and alpha_dir are non-selected
        tree.refresh()
        await pilot.pause()

        rendered = tree.render()
        plain = rendered.plain
        lines = plain.splitlines()

        # 1. Full-width column header band painted on pal["elevated"] (T-68)
        hdr_idx = next(
            i for i, ln in enumerate(lines)
            if "NAME" in ln and "SCALE" in ln and "TYPE" in ln and "SIZE" in ln and "MODIFIED" in ln
        )
        hdr_start, hdr_end = _line_offset(plain, hdr_idx)
        assert (hdr_end - hdr_start) >= tree.content_size.width
        for pos in range(hdr_start, hdr_end):
            assert _bg_hex(rendered, pos) == pal["elevated"].upper(), (
                f"Workbench header offset {pos - hdr_start} in {palette_name} expected {pal['elevated']} got {_bg_hex(rendered, pos)}"
            )

        # 2. Metadata columns on non-selected file row painted on pal["panel"] (contrasting with ground)
        zeta_entry = next(e for e, _, _ in tree.rows if e.name == "zeta.s19")
        expected_type = zeta_entry.filetype.split(" ")[0]
        expected_size = fmt_bytes(zeta_entry.size, zeta_entry.state)
        expected_mtime = fmt_time(zeta_entry.modified)

        row_idx = next(i for i, ln in enumerate(lines) if "zeta.s19" in ln)
        row_start, row_end = _line_offset(plain, row_idx)
        row_text = plain[row_start:row_end]

        name_pos = plain.index("zeta.s19", row_start)
        bar_rel = next(i for i, ch in enumerate(row_text[name_pos - row_start + len("zeta.s19") :]) if ch in _BAR_GLYPHS)
        bar_pos = name_pos + len("zeta.s19") + bar_rel
        type_pos = plain.index(expected_type, bar_pos)
        size_pos = plain.index(expected_size, type_pos + len(expected_type))
        mtime_pos = plain.index(expected_mtime, size_pos + len(expected_size))

        tree_bg = _widget_bg_hex(tree)
        assert tree_bg == pal["ground"].upper()
        name_bg = _bg_hex(rendered, name_pos) or tree_bg
        assert name_bg == pal["ground"].upper()
        assert name_bg != pal["panel"].upper()

        assert _bg_hex(rendered, bar_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, type_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, size_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, mtime_pos) == pal["panel"].upper()

        # Also check FILES column on non-selected folder row
        dir_entry = next(e for e, _, _ in tree.rows if e.name == "alpha_dir")
        expected_files = fmt_count(dir_entry.files, dir_entry.state)
        dir_row_idx = next(i for i, ln in enumerate(lines) if "alpha_dir" in ln)
        dir_start, dir_end = _line_offset(plain, dir_row_idx)
        dir_text = plain[dir_start:dir_end]
        dir_name_pos = plain.index("alpha_dir", dir_start)
        dir_bar_rel = next(i for i, ch in enumerate(dir_text[dir_name_pos - dir_start + len("alpha_dir") :]) if ch in _BAR_GLYPHS)
        dir_bar_pos = dir_name_pos + len("alpha_dir") + dir_bar_rel
        files_pos = plain.index(expected_files, dir_bar_pos)
        assert _bg_hex(rendered, files_pos) == pal["panel"].upper()


@pytest.mark.asyncio
async def test_r_wb_001_hits_mode_metadata_shading_and_selected_row(tmp_path: Path):
    root = tmp_path / "wb_hits"
    root.mkdir()
    (root / "alpha.txt").write_text("NEEDLE_TOKEN appears once\n", encoding="utf-8")
    (root / "beta.txt").write_text("NEEDLE_TOKEN\nNEEDLE_TOKEN\n", encoding="utf-8")

    pal = PALETTES["corgi"].tokens
    app = _make_app(tmp_path, initial_path=root, palette_name="corgi", layout_mode="compact")
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        await pilot.press("ctrl+f")
        await pilot.pause()
        inp = app.query_one("#filter-input", Input)
        inp.value = "NEEDLE_TOKEN"
        await pilot.press("enter")
        await _wait_workers(app, pilot)

        tree = app.query_one("#tree", FolioTree)
        tree.focus()
        tree.cursor = 0  # root selected
        await pilot.pause()

        rendered = tree.render()
        plain = rendered.plain
        lines = plain.splitlines()

        hdr_idx = next(i for i, ln in enumerate(lines) if "NAME" in ln and "HITS" in ln)
        hdr_start, hdr_end = _line_offset(plain, hdr_idx)
        for pos in range(hdr_start, hdr_end):
            assert _bg_hex(rendered, pos) == pal["elevated"].upper()

        # Selected root row retains pal["selected"] background
        sel_idx = next(i for i, ln in enumerate(lines) if "wb_hits" in ln)
        sel_pos = plain.index("wb_hits", _line_offset(plain, sel_idx)[0])
        assert _bg_hex(rendered, sel_pos) == pal["selected"].upper()

        # Non-selected hit row shades SIZE and HITS columns on pal["panel"]
        beta_entry = next(e for e, _, _ in tree.rows if e.name == "beta.txt")
        assert beta_entry.matches >= 2
        row_idx = next(i for i, ln in enumerate(lines) if "beta.txt" in ln)
        row_start, _ = _line_offset(plain, row_idx)
        name_pos = plain.index("beta.txt", row_start)
        size_str = fmt_bytes(beta_entry.size, beta_entry.state)
        size_pos = plain.index(size_str, name_pos + len("beta.txt"))
        hits_pos = plain.index(str(beta_entry.matches), size_pos + len(size_str))
        assert _bg_hex(rendered, size_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, hits_pos) == pal["panel"].upper()


# ---------------------------------------------------------------------------
# R-WB-002: Grayed-out restricted folders and guards in Workbench tree
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_wb_002_denied_and_offline_folders_dimmed_gray_and_tags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    palette_name: str,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    (root / "alpha_ok").mkdir(parents=True)
    denied = root / "beta_denied"
    offline = root / "gamma_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, palette_name=palette_name, layout_mode="compact")
        async with app.run_test(size=(160, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            tree = app.query_one("#tree", FolioTree)
            tree.cursor = 0  # keep root selected so child folders paint normal state
            await pilot.pause()

            rendered = tree.render()
            lines = rendered.plain.splitlines()
            expected_gray = _LOCKED_GRAY_BY_PALETTE[palette_name]

            # T-69: denied -> LOCKED in dimmed gray; offline -> OFFLINE in dimmed gray
            denied_line = next(ln for ln in lines if "beta_denied" in ln)
            offline_line = next(ln for ln in lines if "gamma_offline" in ln)
            ok_line = next(ln for ln in lines if "alpha_ok" in ln)

            assert "LOCKED" in denied_line
            assert "OFFLINE" in offline_line
            assert "LOCKED" not in ok_line and "OFFLINE" not in ok_line

            assert _fg_hex(rendered, "beta_denied") == expected_gray
            assert _fg_hex(rendered, "gamma_offline") == expected_gray
            assert _fg_hex(rendered, "alpha_ok") != expected_gray
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_wb_002_render_sanitizes_escapes_and_newlines(tmp_path: Path):
    root = tmp_path / "wb_root"
    (root / "ok_a").mkdir(parents=True)
    (root / "ok_b").mkdir(parents=True)

    app = _make_app(tmp_path, initial_path=root, layout_mode="compact")
    async with app.run_test(size=(160, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.action_toggle_dual_split()
        await _wait_workers(app, pilot)

        assert app.root is not None
        app.root.path = f"{root}\x1b]52;c;dGVzdA==\x1b\\\nBAD_BANNER"
        tree = app.query_one("#tree", FolioTree)
        evil_entry = Entry(
            uid="evil_uid",
            name="evil\x1b]52;c;dGVzdA==\x1b\\\x1b[31mRED\x1b[0m\ninj\rrow",
            kind="folder",
            path=str(root / "ok_a"),
            filetype="DIR\x1b[32m\nbadft",
            state="denied",
        )
        clean_entry = Entry(
            uid="clean_uid",
            name="clean_after",
            kind="folder",
            path=str(root / "ok_b"),
            filetype="Folder",
            state="fresh",
        )
        tree.rows = [(app.root, 0, 100), (evil_entry, 1, 100), (clean_entry, 1, 100)]
        tree.cursor = 0

        rendered = tree.render()
        plain = rendered.plain
        lines = plain.splitlines()

        assert "\x1b" not in plain
        assert "\x9b" not in plain
        assert "]52;" not in plain
        assert "[31m" not in plain
        assert "[32m" not in plain

        evil_y = next(i for i, ln in enumerate(lines) if "evil" in ln)
        clean_y = next(i for i, ln in enumerate(lines) if "clean_after" in ln)
        assert "LOCKED" in lines[evil_y]
        assert clean_y == evil_y + 1


@pytest.mark.asyncio
async def test_r_wb_002_block_direct_mark_expand_and_ctrl_click(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    ok_a = root / "alpha_ok"
    (ok_a / "nested.txt").parent.mkdir(parents=True)
    (ok_a / "nested.txt").write_text("hi", encoding="utf-8")
    denied = root / "beta_denied"
    offline = root / "gamma_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=root, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            tree = app.query_one("#tree", FolioTree)
            tree.focus()
            await pilot.pause()

            idx_ok = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "alpha_ok")
            idx_denied = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "beta_denied")
            idx_offline = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "gamma_offline")
            denied_uid = tree.rows[idx_denied][0].uid
            offline_uid = tree.rows[idx_offline][0].uid
            ok_uid = tree.rows[idx_ok][0].uid

            # T-70: action_toggle_mark blocks denied and offline folders with warning
            tree.cursor = idx_denied
            before = len(app.event_log.entries)
            await pilot.press("space")
            await pilot.pause()
            assert app.marked.count == 0
            assert not app.marked.contains(str(denied))
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # T-71: action_expand_node blocks denied folder with warning
            tree.cursor = idx_denied
            before = len(app.event_log.entries)
            await pilot.press("right")
            await pilot.pause()
            assert denied_uid not in app.expanded
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # Offline folder also blocked for mark and expand
            tree.cursor = idx_offline
            before = len(app.event_log.entries)
            await pilot.press("space")
            await pilot.pause()
            assert app.marked.count == 0
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            tree.cursor = idx_offline
            before = len(app.event_log.entries)
            await pilot.press("right")
            await pilot.pause()
            assert offline_uid not in app.expanded
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # Ctrl+Click on denied row refuses to mark and logs warning
            lines = tree.render().plain.splitlines()
            denied_y = next(i for i, ln in enumerate(lines) if "beta_denied" in ln)
            before = len(app.event_log.entries)
            await pilot.click("#tree", offset=(6, denied_y), control=True)
            await pilot.pause()
            assert app.marked.count == 0
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # Positive control: accessible folder marks and expands normally
            tree.cursor = idx_ok
            await pilot.press("space")
            await pilot.pause()
            assert app.marked.contains(str(ok_a))
            tree.cursor = idx_ok
            await pilot.press("right")
            await pilot.pause()
            assert ok_uid in app.expanded
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_wb_002_bulk_selection_paths_exclude_inaccessible_folders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    root = tmp_path / "wb_root"
    ok_a = root / "a_ok"
    denied_b = root / "b_denied"
    offline_c = root / "c_offline"
    ok_d = root / "d_ok"
    ok_a.mkdir(parents=True)
    offline_c.mkdir(parents=True)
    ok_d.mkdir(parents=True)
    _setup_denied_dir(denied_b, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline_c,))

    expected_ok_keys = {norm_key(str(ok_a)), norm_key(str(ok_d))}

    try:
        app = _make_app(tmp_path, initial_path=root, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            tree = app.query_one("#tree", FolioTree)
            tree.focus()
            await pilot.pause()

            idx_a = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "a_ok")
            idx_d = next(i for i, (e, _, _) in enumerate(tree.rows) if e.name == "d_ok")

            # 1. action_select_all_visible (Ctrl+A) excludes denied and offline
            await pilot.press("ctrl+a")
            await pilot.pause()
            assert {norm_key(it.path) for it in app.marked.items()} == expected_ok_keys

            # 2. _range_step (Shift+Down across a_ok -> b_denied -> c_offline -> d_ok)
            app.marked.clear()
            tree.cursor = idx_a
            tree.mark_anchor = idx_a
            for _ in range(idx_d - idx_a):
                await pilot.press("shift+down")
                await pilot.pause()
            assert {norm_key(it.path) for it in app.marked.items()} == expected_ok_keys

            # 3. _apply_visual_span (v on a_ok then down across b_denied, c_offline, d_ok)
            tree.clear_visual_mode()
            app.marked.clear()
            tree.cursor = idx_a
            await pilot.press("V")
            await pilot.pause()
            for _ in range(idx_d - idx_a):
                await pilot.press("down")
                await pilot.pause()
            assert {norm_key(it.path) for it in app.marked.items()} == expected_ok_keys

            # 4. Shift+Click from a_ok to d_ok excludes denied and offline
            tree.clear_visual_mode()
            app.marked.clear()
            tree.cursor = idx_a
            tree.mark_anchor = idx_a
            lines = tree.render().plain.splitlines()
            d_y = next(i for i, ln in enumerate(lines) if "d_ok" in ln)
            await pilot.click("#tree", offset=(6, d_y), shift=True)
            await pilot.pause()
            assert {norm_key(it.path) for it in app.marked.items()} == expected_ok_keys
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-PB-001: Shaded column-space delimitation in Dual Pane B
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_pb_001_ground_bg_and_painted_header_metadata_shading_all_palettes(
    tmp_path: Path,
    palette_name: str,
):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "alpha_sub").mkdir(parents=True)
    (pane_b_dir / "zeta.s19").write_bytes(b"Z" * 4096)

    pal = PALETTES[palette_name].tokens
    app = _make_app(tmp_path, initial_path=pane_a_dir, palette_name=palette_name, layout_mode="compact")
    async with app.run_test(size=(165, 38), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.action_toggle_dual_split()
        app.pane_b_load_dir(str(pane_b_dir))
        await _wait_workers(app, pilot)

        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        assert not pane_b.has_class("hidden")

        # F-3: #pane-b CSS background is $ground, contrasting against pal["panel"] across all 3 palettes
        pane_bg = _widget_bg_hex(pane_b)
        assert pane_bg == pal["ground"].upper(), (
            f"#pane-b computed bg in {palette_name} expected {pal['ground']} got {pane_bg}"
        )
        assert pane_bg != pal["panel"].upper()

        # Keep row 0 (alpha_sub) selected so zeta.s19 renders as a non-selected row
        app.pane_b_cursor = 0
        pane_b.refresh()
        await pilot.pause()

        rendered = pane_b.render()
        plain = rendered.plain
        lines = plain.splitlines()

        # 1. Full-width column header band painted on pal["elevated"] (T-72)
        hdr_idx = next(
            i for i, ln in enumerate(lines)
            if "NAME" in ln and "TYPE" in ln and "SIZE" in ln and "MODIFIED" in ln
        )
        hdr_start, hdr_end = _line_offset(plain, hdr_idx)
        assert (hdr_end - hdr_start) >= pane_b.content_size.width
        for pos in range(hdr_start, hdr_end):
            assert _bg_hex(rendered, pos) == pal["elevated"].upper(), (
                f"Pane B header offset {pos - hdr_start} in {palette_name} expected {pal['elevated']} got {_bg_hex(rendered, pos)}"
            )

        # 2. Metadata columns TYPE, SIZE, MODIFIED on non-selected row painted on pal["panel"]
        zeta_item = next(f for f in app.pane_b_listing.files if f.name == "zeta.s19")
        expected_type = zeta_item.ext
        expected_size = fmt_bytes(zeta_item.size)
        expected_mtime = fmt_time(zeta_item.modified)

        row_idx = next(i for i, ln in enumerate(lines) if "zeta.s19" in ln)
        row_start, _ = _line_offset(plain, row_idx)

        name_pos = plain.index("zeta.s19", row_start)
        type_pos = plain.index(expected_type, name_pos + len("zeta.s19"))
        size_pos = plain.index(expected_size, type_pos + len(expected_type))
        mtime_pos = plain.index(expected_mtime, size_pos + len(expected_size))

        name_bg = _bg_hex(rendered, name_pos) or pane_bg
        assert name_bg == pal["ground"].upper()
        assert name_bg != pal["panel"].upper()

        assert _bg_hex(rendered, type_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, size_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, mtime_pos) == pal["panel"].upper()


@pytest.mark.asyncio
async def test_r_pb_001_selected_row_and_medium_width_metadata_shading(tmp_path: Path):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "alpha_sub").mkdir(parents=True)
    (pane_b_dir / "beta_sub").mkdir(parents=True)
    (pane_b_dir / "report.py").write_bytes(b"P" * 1024)

    pal = PALETTES["corgi"].tokens
    app = _make_app(tmp_path, initial_path=pane_a_dir, palette_name="corgi", layout_mode="compact")
    # size=(120, 30): dock=25, insp=45 -> pane_b width ~50 (medium: TYPE + SIZE, no MODIFIED)
    async with app.run_test(size=(120, 30), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.action_toggle_dual_split()
        app.pane_b_load_dir(str(pane_b_dir))
        await _wait_workers(app, pilot)

        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        app.pane_b_cursor = 0
        await pilot.pause()

        rendered = pane_b.render()
        plain = rendered.plain
        lines = plain.splitlines()

        # Selected row 0 uses pal["selected"]
        sel_idx = next(i for i, ln in enumerate(lines) if "alpha_sub" in ln)
        sel_pos = plain.index("alpha_sub", _line_offset(plain, sel_idx)[0])
        assert _bg_hex(rendered, sel_pos) == pal["selected"].upper()

        # Non-selected folder row shades Folder + size dash on pal["panel"]
        beta_idx = next(i for i, ln in enumerate(lines) if "beta_sub" in ln)
        beta_start, _ = _line_offset(plain, beta_idx)
        beta_type_pos = plain.index("Folder", plain.index("beta_sub", beta_start))
        assert _bg_hex(rendered, beta_type_pos) == pal["panel"].upper()

        # Non-selected file row shades TYPE + SIZE on pal["panel"]
        rep_item = next(f for f in app.pane_b_listing.files if f.name == "report.py")
        rep_idx = next(i for i, ln in enumerate(lines) if "report.py" in ln)
        rep_start, _ = _line_offset(plain, rep_idx)
        rep_type_pos = plain.index(rep_item.ext, plain.index("report.py", rep_start))
        rep_size_pos = plain.index(fmt_bytes(rep_item.size), rep_type_pos + len(rep_item.ext))
        assert _bg_hex(rendered, rep_type_pos) == pal["panel"].upper()
        assert _bg_hex(rendered, rep_size_pos) == pal["panel"].upper()


# ---------------------------------------------------------------------------
# R-PB-002: Grayed-out restricted folders and click rejection in Dual Pane B
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("palette_name", ("corgi", "darkside", "ledger"))
async def test_r_pb_002_denied_and_offline_folders_dimmed_gray_and_tags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    palette_name: str,
):
    cleanup: list[Path] = []
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "alpha_ok").mkdir(parents=True)
    denied = pane_b_dir / "beta_denied"
    offline = pane_b_dir / "gamma_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, palette_name=palette_name, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.pane_b_load_dir(str(pane_b_dir))
            await _wait_workers(app, pilot)

            pane_b = app.query_one("#pane-b", SecondaryFolderPane)
            app.pane_b_cursor = 0  # alpha_ok selected
            await pilot.pause()

            rendered = pane_b.render()
            lines = rendered.plain.splitlines()
            expected_gray = _LOCKED_GRAY_BY_PALETTE[palette_name]

            denied_line = next(ln for ln in lines if "beta_denied" in ln)
            offline_line = next(ln for ln in lines if "gamma_offline" in ln)
            ok_line = next(ln for ln in lines if "alpha_ok" in ln)

            assert "LOCKED" in denied_line
            assert "OFFLINE" in offline_line
            assert "LOCKED" not in ok_line and "OFFLINE" not in ok_line

            assert _fg_hex(rendered, "beta_denied") == expected_gray
            assert _fg_hex(rendered, "gamma_offline") == expected_gray
            assert _fg_hex(rendered, "alpha_ok") != expected_gray
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_pb_002_narrow_width_shows_locked_and_offline_tags(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "a_ok").mkdir(parents=True)
    denied = pane_b_dir / "b_deny"
    offline = pane_b_dir / "c_off"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, palette_name="corgi", layout_mode="compact")
        # T-73: narrow width w=34 (< 42, where TYPE column is hidden) MUST still show LOCKED/OFFLINE
        async with app.run_test(size=(36, 24), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.pane_b_load_dir(str(pane_b_dir))
            await _wait_workers(app, pilot)

            pane_b = app.query_one("#pane-b", SecondaryFolderPane)
            assert 30 <= pane_b.size.width < 42 and pane_b.content_size.width < 42
            app.pane_b_cursor = 0  # a_ok selected so b_deny and c_off render unselected
            await pilot.pause()

            rendered = pane_b.render()
            lines = rendered.plain.splitlines()
            expected_gray = _LOCKED_GRAY_BY_PALETTE["corgi"]

            deny_line = next(ln for ln in lines if "b_deny" in ln)
            off_line = next(ln for ln in lines if "c_off" in ln)
            assert "LOCKED" in deny_line
            assert "OFFLINE" in off_line
            assert _fg_hex(rendered, "b_deny") == expected_gray
            assert _fg_hex(rendered, "c_off") == expected_gray
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_pb_002_render_sanitizes_names_dir_path_and_error(tmp_path: Path):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    pane_b_dir.mkdir()

    app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.action_toggle_dual_split()
        await _wait_workers(app, pilot)

        pane_b = app.query_one("#pane-b", SecondaryFolderPane)
        app.pane_b_dir = f"{pane_b_dir}\x1b]52;c;dGVzdA==\x1b\\\nBANNER_INJ"
        app.pane_b_listing = DirListing(
            path=str(pane_b_dir),
            folders=(
                FolderItem(
                    name="evil\x1b]52;c;dGVzdA==\x1b\\\x1b[31mRED\x1b[0m\ninj\rdir",
                    path=str(pane_b_dir / "a"),
                    access="denied",
                ),
                FolderItem(name="clean_folder", path=str(pane_b_dir / "b"), access="ok"),
            ),
            files=(
                FileItem(
                    name="bad\x1b[33m\nfile.txt",
                    path=str(pane_b_dir / "f.txt"),
                    size=12,
                    modified=None,
                    ext="TX\x1b[31m\nT",
                ),
            ),
        )
        app.pane_b_cursor = 1
        rendered = pane_b.render()
        plain = rendered.plain
        lines = plain.splitlines()

        assert "\x1b" not in plain
        assert "\x9b" not in plain
        assert "]52;" not in plain
        assert "[31m" not in plain
        assert "[33m" not in plain

        evil_y = next(i for i, ln in enumerate(lines) if "evil" in ln)
        clean_y = next(i for i, ln in enumerate(lines) if "clean_folder" in ln)
        assert clean_y == evil_y + 1

        # listing.error must also be sanitized
        app.pane_b_listing = DirListing(
            path=str(pane_b_dir),
            folders=(),
            files=(),
            error="Err\x1b]52;c;dGVzdA==\x1b\\\x1b[31mFAIL\x1b[0m\nline2",
        )
        err_plain = pane_b.render().plain
        assert "\x1b" not in err_plain
        assert "]52;" not in err_plain
        assert "[31m" not in err_plain

        # F-10 regression: EventLog.record and DossierInspector must also strip ANSI/OSC 52/newlines
        app.log_event("Access denied: bad\x1b]52;c;dGVzdA==\x1b\\\x1b[31mRED\x1b[0m\ninj", severity="warning")
        latest_txt = str(app.event_log.entries[-1][2])
        assert "\x1b" not in latest_txt
        assert "\n" not in latest_txt
        assert "]52;" not in latest_txt
        insp = app.query_one("#inspector", DossierInspector)
        insp.update_explorer_view(
            name="bad\x1b]52;c;dGVzdA==\x1b\\\nfolder",
            path=str(pane_b_dir) + "\x1b[31mX",
            is_dir=True,
            size=None,
            modified=None,
            filetype="Folder\x1b[33mY",
            listing=app.pane_b_listing,
            pane_badge="PANE B DOSSIER",
        )
        insp_plain = insp._build_explorer_text(
            name="bad\x1b]52;c;dGVzdA==\x1b\\\nfolder",
            path=str(pane_b_dir) + "\x1b[31mX",
            is_dir=True,
            size=None,
            modified=None,
            filetype="Folder\x1b[33mY",
            pinned_group="",
            listing=app.pane_b_listing,
            preview=None,
            pending=False,
            is_finder=False,
            pane_badge="PANE B DOSSIER",
        ).plain
        assert "\x1b" not in insp_plain
        assert "]52;" not in insp_plain


@pytest.mark.asyncio
async def test_r_pb_002_click_ignores_denied_and_offline_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "alpha_ok").mkdir(parents=True)
    denied = pane_b_dir / "beta_denied"
    offline = pane_b_dir / "gamma_offline"
    (pane_b_dir / "delta_ok").mkdir(parents=True)
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.pane_b_load_dir(str(pane_b_dir))
            await _wait_workers(app, pilot)

            pane_b = app.query_one("#pane-b", SecondaryFolderPane)
            app.pane_b_cursor = 0
            await pilot.pause()

            lines = pane_b.render().plain.splitlines()
            denied_y = next(i for i, ln in enumerate(lines) if "beta_denied" in ln)
            offline_y = next(i for i, ln in enumerate(lines) if "gamma_offline" in ln)
            delta_y = next(i for i, ln in enumerate(lines) if "delta_ok" in ln)
            orig_dir_key = norm_key(app.pane_b_dir)

            # Spy on app.pane_b_click_select (forwarding to real handler) so widget-level
            # click rejection in SecondaryFolderPane.on_click is verified directly.
            click_select_calls: list[int] = []
            orig_click_select = app.pane_b_click_select

            def _spy_click_select(idx: int, *args, **kwargs):
                click_select_calls.append(idx)
                return orig_click_select(idx, *args, **kwargs)

            monkeypatch.setattr(app, "pane_b_click_select", _spy_click_select)
            ev_before = len(app.event_log.entries)

            # T-74: plain, Ctrl, Shift, and double clicks on denied & offline rows ignored
            for row_y in (denied_y, offline_y):
                await pilot.click("#pane-b", offset=(5, row_y))
                await pilot.pause()
                assert app.pane_b_cursor == 0
                assert norm_key(app.pane_b_dir) == orig_dir_key
                assert app.marked.count == 0
                assert click_select_calls == []
                assert len(app.event_log.entries) == ev_before

                await pilot.click("#pane-b", offset=(5, row_y), control=True)
                await pilot.pause()
                assert app.pane_b_cursor == 0
                assert app.marked.count == 0
                assert click_select_calls == []

                await pilot.click("#pane-b", offset=(5, row_y), shift=True)
                await pilot.pause()
                assert app.pane_b_cursor == 0
                assert app.marked.count == 0
                assert click_select_calls == []

                await pilot.click("#pane-b", offset=(5, row_y), times=2)
                await pilot.pause()
                assert app.pane_b_cursor == 0
                assert norm_key(app.pane_b_dir) == orig_dir_key
                assert click_select_calls == []

            # Positive control: clicking accessible delta_ok selects its row index
            expected_delta_idx = next(i for i, e in enumerate(app._pane_b_entries()) if e.name == "delta_ok")
            await pilot.click("#pane-b", offset=(5, delta_y))
            await pilot.pause()
            assert click_select_calls == [expected_delta_idx]
            assert app.pane_b_cursor == expected_delta_idx
    finally:
        _restore_modes(cleanup)


# ---------------------------------------------------------------------------
# R-PB-003: Dual Pane B background access probing and action blocking
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_r_pb_003_dispatch_increments_cancels_and_never_mutates_cache_off_thread(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "sub_a").mkdir(parents=True)
    (pane_b_dir / "sub_b").mkdir(parents=True)

    main_tid = threading.get_ident()
    off_thread_mutations: list[tuple[str, int]] = []
    probe_cache_args: list[object] = []

    app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        assert hasattr(app, "pane_b_probe_generation")
        assert hasattr(app, "_dispatch_pane_b_access_probe")

        app.action_toggle_dual_split()
        await _wait_workers(app, pilot)

        orig_set = app.health_cache.set
        orig_get_or_probe = app.health_cache.get_or_probe
        orig_probe_map = app_mod.probe_folder_access_map

        def _spy_set(path, state):
            if threading.get_ident() != main_tid:
                off_thread_mutations.append(("set", threading.get_ident()))
            return orig_set(path, state)

        def _spy_get_or_probe(path, probe_fn=None):
            if threading.get_ident() != main_tid:
                off_thread_mutations.append(("get_or_probe", threading.get_ident()))
            return orig_get_or_probe(path, probe_fn=probe_fn)

        def _spy_probe_map(paths, *, health_cache=None, cancel_event=None, probe_fn=None):
            probe_cache_args.append(health_cache)
            return orig_probe_map(
                paths,
                health_cache=health_cache,
                cancel_event=cancel_event,
                probe_fn=probe_fn,
            )

        monkeypatch.setattr(app.health_cache, "set", _spy_set)
        monkeypatch.setattr(app.health_cache, "get_or_probe", _spy_get_or_probe)
        monkeypatch.setattr(app_mod, "probe_folder_access_map", _spy_probe_map)

        # pane_b_load_dir dispatches access probe
        g_before_load = app.pane_b_probe_generation
        app.pane_b_load_dir(str(pane_b_dir))
        assert app.pane_b_probe_generation > g_before_load
        await _wait_workers(app, pilot)

        # pane_b_refresh also dispatches access probe
        g_before_ref = app.pane_b_probe_generation
        app.pane_b_refresh()
        assert app.pane_b_probe_generation > g_before_ref
        await _wait_workers(app, pilot)

        # T-82: consecutive _dispatch_pane_b_access_probe calls increment generation and cancel prior worker
        g0 = app.pane_b_probe_generation
        g1 = app._dispatch_pane_b_access_probe(str(pane_b_dir))
        cancel_1 = app._pane_b_probe_cancel
        assert g1 == g0 + 1
        assert app.pane_b_probe_generation == g1
        assert cancel_1 is not None

        g2 = app._dispatch_pane_b_access_probe(str(pane_b_dir))
        assert g2 == g1 + 1
        assert app.pane_b_probe_generation == g2
        assert cancel_1.is_set()

        await _wait_workers(app, pilot)
        assert off_thread_mutations == [], f"Worker mutated health_cache off-thread: {off_thread_mutations}"
        assert all(hc is None for hc in probe_cache_args), f"Expected health_cache=None in worker: {probe_cache_args}"


@pytest.mark.asyncio
async def test_r_pb_003_message_discards_stale_or_mismatched_and_applies_matching(tmp_path: Path):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    other_dir = tmp_path / "other_dir"
    sub_a = pane_b_dir / "sub_a"
    sub_b = pane_b_dir / "sub_b"
    for p in (pane_a_dir, sub_a, sub_b, other_dir):
        p.mkdir(parents=True)

    ProbeMsg = getattr(app_mod, "PaneBAccessProbeMessage")

    app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
    async with app.run_test(size=(150, 36), notifications=False) as pilot:
        await _wait_workers(app, pilot)
        app.action_toggle_dual_split()
        app.pane_b_load_dir(str(pane_b_dir))
        await _wait_workers(app, pilot)

        app.health_cache.set(str(sub_a), "ok")
        app.pane_b_probe_generation = 2
        assert app.pane_b_listing.folders[0].access == "ok"

        # T-78: stale generation 1 discarded leaving pane_b_listing and health_cache unchanged
        app.post_message(
            ProbeMsg(
                generation=1,
                dir_path=app.pane_b_dir,
                access_map={norm_key(str(sub_a)): "denied"},
            )
        )
        await pilot.pause()
        assert app.pane_b_listing.folders[0].access == "ok"
        assert app.health_cache.get(str(sub_a)) == "ok"

        # Matching generation with mismatched dir_path also discarded
        app.post_message(
            ProbeMsg(
                generation=2,
                dir_path=str(other_dir),
                access_map={norm_key(str(sub_a)): "denied"},
            )
        )
        await pilot.pause()
        assert app.pane_b_listing.folders[0].access == "ok"
        assert app.health_cache.get(str(sub_a)) == "ok"

        # Matching generation + matching dir_path updates health_cache, pane_b_listing, and _pane_b_entries
        app.post_message(
            ProbeMsg(
                generation=2,
                dir_path=app.pane_b_dir,
                access_map={
                    norm_key(str(sub_a)): "denied",
                    norm_key(str(sub_b)): "offline",
                },
            )
        )
        await pilot.pause()
        assert app.health_cache.get(str(sub_a)) == "denied"
        assert app.health_cache.get(str(sub_b)) == "offline"
        assert app.pane_b_listing.folders[0].access == "denied"
        assert app.pane_b_listing.folders[1].access == "offline"
        pb_entries = app._pane_b_entries()
        assert pb_entries[0].state == "denied"
        assert pb_entries[1].state == "offline"


@pytest.mark.asyncio
async def test_r_pb_003_selection_and_mark_actions_exclude_inaccessible_folders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    pane_a_dir = tmp_path / "pane_a"
    pane_a_dir.mkdir()

    # Exact T-79 fixture: 1 ok folder + 1 denied folder + 1 file
    t79_dir = tmp_path / "t79_dir"
    t79_ok = t79_dir / "a_ok"
    t79_denied = t79_dir / "b_denied"
    t79_ok.mkdir(parents=True)
    _setup_denied_dir(t79_denied, monkeypatch, cleanup)
    t79_file = t79_dir / "note.txt"
    t79_file.write_text("hello", encoding="utf-8")

    # Mixed fixture: [a_ok, b_denied, c_offline, d_ok, e_file.txt]
    mix_dir = tmp_path / "mix_dir"
    mix_a = mix_dir / "a_ok"
    mix_denied = mix_dir / "b_denied"
    mix_offline = mix_dir / "c_offline"
    mix_d = mix_dir / "d_ok"
    mix_a.mkdir(parents=True)
    mix_offline.mkdir(parents=True)
    mix_d.mkdir(parents=True)
    _setup_denied_dir(mix_denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(mix_offline,))
    mix_file = mix_dir / "e_file.txt"
    mix_file.write_text("data", encoding="utf-8")

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.action_focus_pane_b()

            # 1. T-79: pane_b_select_all selects exactly the 2 accessible items
            app.pane_b_load_dir(str(t79_dir))
            await _wait_workers(app, pilot)
            await pilot.press("ctrl+a")
            await pilot.pause()
            assert app.marked.count == 2
            assert {norm_key(it.path) for it in app.marked.items()} == {
                norm_key(str(t79_ok)),
                norm_key(str(t79_file)),
            }

            # 2. Mixed directory guards across all selection and mark paths
            app.marked.clear()
            app.pane_b_load_dir(str(mix_dir))
            await _wait_workers(app, pilot)
            entries = app._pane_b_entries()
            idx_a = next(i for i, e in enumerate(entries) if e.name == "a_ok")
            idx_denied = next(i for i, e in enumerate(entries) if e.name == "b_denied")
            idx_offline = next(i for i, e in enumerate(entries) if e.name == "c_offline")
            idx_d = next(i for i, e in enumerate(entries) if e.name == "d_ok")
            orig_dir_key = norm_key(app.pane_b_dir)

            # pane_b_select_all excludes both denied and offline
            app.pane_b_select_all()
            assert {norm_key(it.path) for it in app.marked.items()} == {
                norm_key(str(mix_a)),
                norm_key(str(mix_d)),
                norm_key(str(mix_file)),
            }

            # pane_b_toggle_mark refuses denied and offline with warning
            app.marked.clear()
            for blocked_idx in (idx_denied, idx_offline):
                app.pane_b_cursor = blocked_idx
                before = len(app.event_log.entries)
                app.pane_b_toggle_mark(advance=True)
                assert app.marked.count == 0
                assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # pane_b_click_select direct / ctrl / double ignores denied and offline
            app.pane_b_cursor = idx_a
            app.pane_b_mark_anchor = idx_a
            for blocked_idx in (idx_denied, idx_offline):
                app.pane_b_click_select(blocked_idx)
                assert app.pane_b_cursor == idx_a
                app.pane_b_click_select(blocked_idx, ctrl=True)
                assert app.marked.count == 0
                app.pane_b_click_select(blocked_idx, double=True)
                assert norm_key(app.pane_b_dir) == orig_dir_key

            # pane_b_click_select Shift-range across [a_ok, b_denied, c_offline, d_ok] excludes inaccessible
            app.pane_b_cursor = idx_a
            app.pane_b_mark_anchor = idx_a
            app.pane_b_click_select(idx_d, shift=True)
            assert {norm_key(it.path) for it in app.marked.items()} == {
                norm_key(str(mix_a)),
                norm_key(str(mix_d)),
            }

            # pane_b_range_step excludes denied and offline
            app.marked.clear()
            app.pane_b_cursor = idx_a
            app.pane_b_mark_anchor = idx_a
            for _ in range(idx_d - idx_a):
                app.pane_b_range_step(1)
            assert {norm_key(it.path) for it in app.marked.items()} == {
                norm_key(str(mix_a)),
                norm_key(str(mix_d)),
            }

            # pane_b_toggle_visual / _pane_b_apply_visual_span excludes denied and offline
            app._pane_b_clear_visual()
            app.marked.clear()
            app.pane_b_cursor = idx_a
            app.pane_b_toggle_visual()
            app.pane_b_set_cursor(idx_d)
            assert {norm_key(it.path) for it in app.marked.items()} == {
                norm_key(str(mix_a)),
                norm_key(str(mix_d)),
            }
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_pb_003_drill_load_dir_and_dossier_guards(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    cleanup: list[Path] = []
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    pane_a_dir.mkdir()
    (pane_b_dir / "a_ok").mkdir(parents=True)
    denied = pane_b_dir / "b_denied"
    offline = pane_b_dir / "c_offline"
    offline.mkdir(parents=True)
    _setup_denied_dir(denied, monkeypatch, cleanup)
    _patch_scandir_faults(monkeypatch, offline_paths=(offline,))

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.action_focus_pane_b()
            app.pane_b_load_dir(str(pane_b_dir))
            await _wait_workers(app, pilot)

            orig_dir_key = norm_key(str(pane_b_dir))
            entries = app._pane_b_entries()
            idx_denied = next(i for i, e in enumerate(entries) if e.name == "b_denied")
            idx_offline = next(i for i, e in enumerate(entries) if e.name == "c_offline")

            # 1. T-80: pane_b_drill_in refuses denied and offline folders with a warning
            for blocked_idx in (idx_denied, idx_offline):
                app.pane_b_cursor = blocked_idx
                before = len(app.event_log.entries)
                app.pane_b_drill_in()
                await pilot.pause()
                assert norm_key(app.pane_b_dir) == orig_dir_key
                assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # 2. pane_b_load_dir refuses unreadable chmod 000 dir without stranding pane_b_dir or pref
            app.health_cache.invalidate(str(denied))
            before = len(app.event_log.entries)
            app.pane_b_load_dir(str(denied))
            await pilot.pause()
            assert norm_key(app.pane_b_dir) == orig_dir_key
            assert norm_key(app.bookmarks.get_pref("dual_pane_b_path", "")) == orig_dir_key
            assert app.health_cache.get(str(denied)) == "denied"
            assert any(sev in {"warning", "error"} for _, sev, _ in app.event_log.entries[before:])

            # 3. _refresh_pane_b_dossier short-circuits on denied/offline without calling list_directory_split
            app._pane_b_folder_cache.clear()
            split_calls: list[str] = []
            orig_split = app_mod.list_directory_split

            def _spy_split(path, *args, **kwargs):
                split_calls.append(str(path))
                return orig_split(path, *args, **kwargs)

            monkeypatch.setattr(app_mod, "list_directory_split", _spy_split)
            insp = app.query_one("#inspector", DossierInspector)

            app.pane_b_cursor = idx_denied
            app._refresh_pane_b_dossier(insp)
            app.pane_b_cursor = idx_offline
            app._refresh_pane_b_dossier(insp)
            assert split_calls == [], f"_refresh_pane_b_dossier called list_directory_split on locked folder: {split_calls}"

            # F-13 regression: open_folder_in_active_pane on a denied folder while Pane B is active
            # must NOT emit a contradictory INFO "Pane B: ..." event after the access-denied warning.
            ev_before_open = len(app.event_log.entries)
            app.open_folder_in_active_pane(str(denied))
            new_evs = app.event_log.entries[ev_before_open:]
            assert any(sev == "warning" for _, sev, _ in new_evs)
            assert not any(sev == "information" and "Pane B:" in msg for _, sev, msg in new_evs)
    finally:
        _restore_modes(cleanup)


@pytest.mark.asyncio
async def test_r_pb_003_rescan_invalidation_order_and_worker_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    pane_a_dir = tmp_path / "pane_a"
    pane_b_dir = tmp_path / "pane_b"
    sub_ok = pane_b_dir / "sub_ok"
    gated_dir = tmp_path / "pane_b_gated"
    gated_child = gated_dir / "gated_child"
    for p in (pane_a_dir, sub_ok, gated_child):
        p.mkdir(parents=True)

    gate = threading.Event()
    gate.set()
    orig_scandir = os.scandir
    gated_key = norm_key(str(gated_child))

    def _gated_scandir(path="."):
        if norm_key(str(os.fspath(path))) == gated_key:
            gate.wait(timeout=2.0)
        return orig_scandir(path)

    monkeypatch.setattr(os, "scandir", _gated_scandir)
    unmount_cancel_ev: threading.Event | None = None
    unmount_gen_before = 0

    try:
        app = _make_app(tmp_path, initial_path=pane_a_dir, layout_mode="compact")
        async with app.run_test(size=(150, 36), notifications=False) as pilot:
            await _wait_workers(app, pilot)
            app.action_toggle_dual_split()
            app.pane_b_load_dir(str(pane_b_dir))
            await _wait_workers(app, pilot)

            call_order: list[str] = []
            orig_invalidate = app.health_cache.invalidate
            orig_pane_b_refresh = app.pane_b_refresh

            def _spy_invalidate(path=None):
                call_order.append("invalidate")
                return orig_invalidate(path)

            def _spy_pane_b_refresh(*args, **kwargs):
                call_order.append("pane_b_refresh")
                return orig_pane_b_refresh(*args, **kwargs)

            monkeypatch.setattr(app.health_cache, "invalidate", _spy_invalidate)
            monkeypatch.setattr(app, "pane_b_refresh", _spy_pane_b_refresh)

            # 1. Workbench action_rescan invalidates health_cache BEFORE pane_b_refresh
            app.health_cache.set(str(sub_ok), "denied")
            call_order.clear()
            app.action_rescan()
            await _wait_workers(app, pilot)
            assert "invalidate" in call_order and "pane_b_refresh" in call_order
            assert call_order.index("invalidate") < call_order.index("pane_b_refresh"), (
                f"Expected health_cache.invalidate before pane_b_refresh in Workbench, got {call_order}"
            )
            assert app.pane_b_listing.folders[0].access == "ok"

            # 2. Explorer action_rescan also invalidates health_cache BEFORE pane_b_refresh
            app.action_toggle_explorer()
            await _wait_workers(app, pilot)
            assert app.view_mode == "explorer" and app.dual_open
            app.health_cache.set(str(sub_ok), "denied")
            call_order.clear()
            app.action_rescan()
            await _wait_workers(app, pilot)
            assert "invalidate" in call_order and "pane_b_refresh" in call_order
            assert call_order.index("invalidate") < call_order.index("pane_b_refresh"), (
                f"Expected health_cache.invalidate before pane_b_refresh in Explorer, got {call_order}"
            )
            assert app.pane_b_listing.folders[0].access == "ok"

            # 3. Closing dual-split cancels active Pane B probe worker and increments generation
            gate.clear()
            app.pane_b_load_dir(str(gated_dir))
            cancel_close = app._pane_b_probe_cancel
            gen_close = app.pane_b_probe_generation
            assert cancel_close is not None and not cancel_close.is_set()
            app.action_toggle_dual_split()
            assert not app.dual_open
            assert cancel_close.is_set()
            assert app.pane_b_probe_generation > gen_close

            # 4. on_unmount cancels active Pane B probe worker and increments generation
            app.action_toggle_dual_split()
            app.pane_b_load_dir(str(gated_dir))
            unmount_cancel_ev = app._pane_b_probe_cancel
            unmount_gen_before = app.pane_b_probe_generation
            assert unmount_cancel_ev is not None and not unmount_cancel_ev.is_set()

        assert unmount_cancel_ev is not None and unmount_cancel_ev.is_set()
        assert app.pane_b_probe_generation > unmount_gen_before
    finally:
        gate.set()
