"""Independent Textual Pilot UI tests for folio increment 6 (Built-in Bash Terminal Drawer).

Covers R-BASH-005 (BashDrawer widget composition, header, ANSI sanitization, MRU history),
R-BASH-006 (drawer toggle lifecycle, Cockpit & EventLog tucking, Esc focus restore, KeyLegendBar),
R-BASH-007 (live command submission, streaming, cwd/Explorer sync, stale-generation discard,
Ctrl+C cancellation, Alt+Y clipboard copy, and on_unmount cleanup),
R-BASH-008 (Alt+! fullscreen interactive Bash handoff via app.suspend), and
R-BASH-009 (Alt+B shell preference persistence, Bash-first colon command routing with PowerShell
fallback, and FolioCommands palette registration) against frozen contracts in .dev-flow/inc-6/.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from rich.cells import cell_len
from rich.text import Text
from textual.app import SuspendNotSupported
from textual.screen import ModalScreen
from textual.widgets import Input, RichLog, Static

import folio.app as app_mod
import folio.widgets as widgets_mod
from folio.actions import ActionError, ActionResult
from folio.app import FolioApp, FolioCommands
from folio.op_modals import KEYMAP_SECTIONS, CommandOutputModal, HelpModal, ToolLauncherModal
from folio.widgets import FolioTree, KeyLegendBar, QuickDock, SecondaryFolderPane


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
    layout_mode: str = "auto",
    bookmarks_path: Path | None = None,
    tools_path: Path | None = None,
) -> FolioApp:
    folio_home = tmp_path / "_isolated_folio_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    bm = bookmarks_path or (folio_home / "bookmarks.json")
    tools = tools_path or (folio_home / "tools.json")
    return FolioApp(
        initial_path=initial_path,
        bookmarks_path=bm,
        tools_path=tools,
        explore=explore,
        layout_mode=layout_mode,
    )


def _build_bash_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "bash_ws"
    (ws / "sub").mkdir(parents=True)
    (ws / "other").mkdir(parents=True)
    (ws / "root_note.txt").write_text("root file\n", encoding="utf-8")
    (ws / "sub" / "sub_item.txt").write_text("sub file\n", encoding="utf-8")
    (ws / "other" / "other_item.txt").write_text("other file\n", encoding="utf-8")
    return ws


def _build_flat_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "flat_ws"
    ws.mkdir(parents=True)
    (ws / "alpha.txt").write_text("alpha\n", encoding="utf-8")
    (ws / "beta.txt").write_text("beta\n", encoding="utf-8")
    return ws


async def _wait_for_scan(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not app.scan_running:
            await pilot.pause()
            return
        await asyncio.sleep(0.025)
        await pilot.pause()


async def _wait_for_find(app: FolioApp, pilot: Any, timeout: float = 4.0) -> None:
    await pilot.pause()
    for _ in range(int(timeout * 40)):
        if not app.explorer_find_running:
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


async def _wait_for_file(path: Path, pilot: Any, timeout: float = 3.0) -> bool:
    for _ in range(int(timeout * 40)):
        if path.exists():
            await pilot.pause()
            return True
        await asyncio.sleep(0.025)
        await pilot.pause()
    return False


async def _wait_for_pid_file(pid_file: Path, pilot: Any, timeout: float = 3.0) -> int | None:
    for _ in range(int(timeout * 40)):
        if pid_file.exists():
            raw = pid_file.read_text(encoding="utf-8").strip()
            if raw.isdigit():
                await pilot.pause()
                return int(raw)
        await asyncio.sleep(0.025)
        await pilot.pause()
    return None


def _sleeper_cmd(pid_file: Path, seconds: int = 20) -> str:
    if os.name == "nt":
        py_exe = sys.executable.replace("\\", "/")
        pf = str(pid_file).replace("\\", "/")
        script = f"import os,pathlib,time;pathlib.Path({pf!r}).write_text(str(os.getpid()),encoding='utf-8');time.sleep({seconds})"
        return f"{shlex.quote(py_exe)} -c {shlex.quote(script)}"
    return f"sleep {seconds} & echo $! > {shlex.quote(str(pid_file))}; wait"


def _pid_is_live(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong(0)
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    stat_path = Path(f"/proc/{pid}/stat")
    if stat_path.exists():
        try:
            stat_txt = stat_path.read_text(encoding="utf-8", errors="ignore")
            rparen = stat_txt.rfind(")")
            if rparen != -1:
                state = stat_txt[rparen + 1 :].strip().split()[0]
                if state == "Z":
                    return False
        except OSError:
            return False
    return True


def _wait_for_pid_dead(pid: int, timeout: float = 2.5) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_is_live(pid):
            return True
        time.sleep(0.025)
    return not _pid_is_live(pid)


def _force_kill_pid_if_live(pid: int | None) -> None:
    if pid is None or not _pid_is_live(pid):
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    else:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def _static_plain(widget: Static) -> str:
    rendered = widget.render()
    return rendered.plain if isinstance(rendered, Text) else str(rendered)


def _richlog_plain(log: RichLog) -> str:
    return "\n".join(strip.text for strip in log.lines)


async def _open_dual_split_and_focus_pane_b(app: FolioApp, pilot: Any) -> SecondaryFolderPane:
    if not app.dual_open:
        await pilot.press("S")
        await pilot.pause()
    assert app.dual_open is True
    pane_b = app.query_one("#pane-b", SecondaryFolderPane)
    pane_b.focus()
    await pilot.pause()
    assert app._is_pane_b_active() is True
    return pane_b


# ---------------------------------------------------------------------------
# R-BASH-005 — Option A full-width slide-up BashDrawer widget, header, SGR & MRU history
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bash_drawer_compose_and_live_header_lifecycle(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)
    started_flag = tmp_path / "running_flag.txt"

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)

        assert hasattr(widgets_mod, "BashDrawer"), "BashDrawer class missing from folio.widgets"
        drawer = app.query_one("#bash-drawer")
        assert isinstance(drawer, widgets_mod.BashDrawer)

        hdr = drawer.query_one("#bash-header", Static)
        log = drawer.query_one("#bash-log", RichLog)
        prefix = drawer.query_one("#bash-prompt-prefix", Static)
        inp = drawer.query_one("#bash-input", Input)

        assert getattr(hdr, "_render_markup", True) is False
        assert getattr(prefix, "_render_markup", True) is False
        assert log.markup is False
        assert log.wrap is True
        assert log.min_width == 20
        assert log.auto_scroll is True

        # Open drawer via backtick and inspect initial READY header
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert app.focused is inp

        hdr_plain = _static_plain(hdr)
        assert hdr.size.height == 1
        assert "\n" not in hdr_plain
        assert hdr.styles.text_wrap == "nowrap"
        assert "BASH" in hdr_plain
        assert ":BASH" in hdr_plain
        assert "READY" in hdr_plain
        assert ws.name in hdr_plain

        # Run a live command long enough to observe RUNNING in the header
        inp.value = f"touch {shlex.quote(str(started_flag))} && sleep 0.8"
        await pilot.press("enter")
        assert await _wait_for_file(started_flag, pilot, timeout=3.0)
        assert app.bash_running is True
        running_plain = _static_plain(hdr)
        assert "RUNNING" in running_plain
        assert "BASH" in running_plain
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert app.bash_running is False

        # Run a non-zero exit command and verify EXIT 7 status pill
        inp.value = "exit 7"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert app.bash_last_exit == 7
        exit_plain = _static_plain(hdr)
        assert "EXIT 7" in exit_plain
        assert "RUNNING" not in exit_plain
        assert "\n" not in exit_plain


@pytest.mark.asyncio
async def test_bash_drawer_refresh_header_backends_and_sanitized_cwd(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert hasattr(widgets_mod, "BashDrawer")
        import folio.bash_runner as bash_runner_mod

        BashBackend = bash_runner_mod.BashBackend
        drawer = app.query_one("#bash-drawer")
        hdr = drawer.query_one("#bash-header", Static)

        await pilot.press("grave_accent")
        await pilot.pause()

        # Missing backend -> NO BASH badge + READY + :BASH
        drawer.refresh_header(None, str(ws), running=False, last_exit=None, shell_pref="bash")
        await pilot.pause()
        p_none = _static_plain(hdr)
        assert "NO BASH" in p_none
        assert ":BASH" in p_none
        assert "READY" in p_none

        # Git Bash backend + PowerShell preference chip + RUNNING
        git_backend = BashBackend("git-bash", r"C:\Program Files\Git\bin\bash.exe", "GIT BASH")
        drawer.refresh_header(git_backend, r"C:\work\ecu", running=True, last_exit=None, shell_pref="powershell")
        await pilot.pause()
        p_git = _static_plain(hdr)
        assert "GIT BASH" in p_git
        assert ":PS" in p_git
        assert "RUNNING" in p_git

        # WSL backend + untrusted cwd with OSC 52 + newline + EXIT 2
        wsl_backend = BashBackend("wsl", r"C:\Windows\System32\wsl.exe", "WSL")
        evil_cwd = "/tmp/evil\x1b]52;c;ZGF0YQ==\x07\x9b31m\n_dir"
        drawer.refresh_header(wsl_backend, evil_cwd, running=False, last_exit=2, shell_pref="bash")
        await pilot.pause()
        p_wsl = _static_plain(hdr)
        assert "WSL" in p_wsl
        assert "EXIT 2" in p_wsl
        assert "\x1b" not in p_wsl
        assert "\x07" not in p_wsl
        assert "\x9b" not in p_wsl
        assert "\n" not in p_wsl
        assert "ZGF0YQ==" not in p_wsl


@pytest.mark.asyncio
async def test_bash_drawer_append_output_sanitizes_ansi_preserves_sgr_and_literal_markup(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    emit_script = ws / "emit_ansi.sh"
    emit_script.write_text(
        "#!/usr/bin/env bash\n"
        r"printf '\033]52;c;ZGF0YQ==\007\302\23331mX\033(B\033[32mOK\033[0m\033[2J [bold red]\033[3\n'"
        "\n",
        encoding="utf-8",
    )
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        drawer = app.query_one("#bash-drawer")
        log = drawer.query_one("#bash-log", RichLog)
        inp = drawer.query_one("#bash-input", Input)

        await pilot.press("grave_accent")
        await pilot.pause()

        # Run real script emitting exact T-183/T-193 payload (UTF-8 \302\233 encodes U+009B 8-bit CSI)
        inp.value = f"bash {shlex.quote(str(emit_script))}"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)

        rendered_plain = _richlog_plain(log)
        scrollback_plain = drawer.plain_output_text()

        assert "XOK [bold red]" in rendered_plain
        assert "XOK [bold red]" in scrollback_plain
        for forbidden in ("\x1b", "\x07", "\x9b", "ZGF0YQ==", "52;c;", "31m", "2J"):
            assert forbidden not in rendered_plain
            assert forbidden not in scrollback_plain

        # Verify painted RichLog Strip segments: green SGR preserved on "OK", zero markup evaluation on "[bold red]"
        target_strips = [strip for strip in log.lines if "XOK [bold red]" in strip.text]
        assert len(target_strips) >= 1
        segs = list(target_strips[0])

        ok_segs = [s for s in segs if "OK" in s.text]
        assert ok_segs, f"Expected painted segment containing 'OK', got {segs!r}"
        assert any(
            s.style is not None
            and s.style.color is not None
            and (s.style.color.number == 2 or "green" in str(s.style.color).lower())
            for s in ok_segs
        ), f"Expected green SGR color on 'OK', got {[(s.text, s.style) for s in ok_segs]!r}"

        markup_segs = [s for s in segs if "bold red" in s.text or "[bold" in s.text]
        assert markup_segs, f"Expected literal '[bold red]' segment, got {segs!r}"
        for s in markup_segs:
            assert not (s.style is not None and s.style.bold), f"Rich markup evaluated as bold: {s!r}"
            assert not (
                s.style is not None and s.style.color is not None and s.style.color.number == 1
            ), f"Rich markup evaluated as red: {s!r}"


@pytest.mark.asyncio
async def test_bash_drawer_mru_history_navigation_and_draft_restore(tmp_path: Path) -> None:
    ws = _build_bash_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)
        drawer = app.query_one("#bash-drawer")
        inp = drawer.query_one("#bash-input", Input)

        initial_tree_cursor = tree.cursor

        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.focused is inp

        # Empty history Up/Down is a safe no-op leaving draft intact
        assert list(app.bookmarks.recent_commands) == []
        inp.value = "ec"
        await pilot.pause()
        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "ec"
        await pilot.press("down")
        await pilot.pause()
        assert inp.value == "ec"

        # Seed MRU newest-first history: ["cmd2", "cmd1"]
        app.bookmarks.record_command("cmd1")
        app.bookmarks.record_command("cmd2")
        assert list(app.bookmarks.recent_commands) == ["cmd2", "cmd1"]

        inp.value = "ec"
        await pilot.pause()

        # Up -> "cmd2" -> Up -> "cmd1" -> Up (clamped) -> "cmd1"
        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "cmd2"
        assert inp.cursor_position == len("cmd2")

        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "cmd1"
        assert inp.cursor_position == len("cmd1")

        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "cmd1"

        # Down -> "cmd2" -> Down -> restores draft "ec" -> Down (stays "ec")
        await pilot.press("down")
        await pilot.pause()
        assert inp.value == "cmd2"
        assert inp.cursor_position == len("cmd2")

        await pilot.press("down")
        await pilot.pause()
        assert inp.value == "ec"
        assert inp.cursor_position == len("ec")

        await pilot.press("down")
        await pilot.pause()
        assert inp.value == "ec"

        # Manual edit while browsing resets history nav (next Up starts at newest "cmd2" stashing edited draft)
        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "cmd2"
        await pilot.press("x")
        await pilot.pause()
        assert inp.value == "cmd2x"

        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "cmd2"
        await pilot.press("down")
        await pilot.pause()
        assert inp.value == "cmd2x"

        # Background tree cursor was never moved by BashDrawer Up/Down
        assert tree.cursor == initial_tree_cursor


# ---------------------------------------------------------------------------
# R-BASH-006 — Drawer toggle lifecycle, Cockpit/EventLog tucking, Esc & KeyLegendBar
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bash_drawer_startup_hidden_toggle_keys_and_modal_guard(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        drawer = app.query_one("#bash-drawer")
        bash_inp = drawer.query_one("#bash-input", Input)
        filter_inp = app.query_one("#filter-input", Input)
        tree = app.query_one("#tree", FolioTree)

        # Hidden by default at zero vertical height
        assert app.bash_drawer_open is False
        assert drawer.has_class("hidden")
        assert drawer.size.height == 0
        assert app.focused is tree

        # Backtick from #tree opens drawer (responsive height 11 at h=34) and focuses #bash-input
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert not drawer.has_class("hidden")
        assert drawer.outer_size.height == 11
        assert app.focused is bash_inp
        assert Path(app.bash_cwd).resolve() == ws.resolve()

        # Backtick inside #bash-input stays literal and does NOT close drawer
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert "`" in bash_inp.value

        # Ctrl+T closes drawer even from #bash-input and restores #tree focus
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert drawer.has_class("hidden")
        assert drawer.size.height == 0
        assert app.focused is tree

        # Backtick inside #filter-input stays literal and does NOT open drawer
        await pilot.press("slash")
        await pilot.pause()
        assert app.focused is filter_inp
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert "`" in filter_inp.value

        # Ctrl+T opens drawer even while #filter-input is focused
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert app.focused is bash_inp

        # Close drawer (restoring #filter-input focus), exit filter, open HelpModal -> ModalScreen blocks both backtick and Ctrl+T
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert app.focused is filter_inp
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("question_mark")
        await pilot.pause()
        assert isinstance(app.screen, ModalScreen)
        assert isinstance(app.screen, HelpModal)

        await pilot.press("grave_accent")
        await pilot.pause()
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        assert app.bash_drawer_open is False


@pytest.mark.asyncio
async def test_bash_drawer_big_screen_tucks_cockpit_guards_log_and_restores(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False, layout_mode="big")

    async with app.run_test(size=(150, 44), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        cockpit = app.query_one("#cockpit-console")
        event_log = app.query_one("#event-log")
        drawer = app.query_one("#bash-drawer")

        assert app.is_big_screen is True
        assert app.is_cockpit_open is True
        assert not cockpit.has_class("hidden")
        assert cockpit.size.height > 0
        assert drawer.size.height == 0

        # Open drawer -> Cockpit tucked (is_cockpit_open == False), drawer height 14 at h=44
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert app.is_cockpit_open is False
        assert cockpit.has_class("hidden")
        assert cockpit.size.height == 0
        assert not drawer.has_class("hidden")
        assert drawer.outer_size.height == 14
        assert event_log.size.height == 1

        # Focus #bash-log and press `l` -> action_toggle_log guarded while drawer is open
        drawer.query_one("#bash-log", RichLog).focus()
        await pilot.pause()
        await pilot.press("l")
        await pilot.pause()
        assert app.cockpit_console_open is True
        assert app.log_open is False
        assert app.bash_drawer_open is True
        assert cockpit.size.height == 0
        assert event_log.size.height == 1

        # Esc closes drawer and restores CockpitConsole cleanly
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert drawer.size.height == 0
        assert app.is_cockpit_open is True
        assert not cockpit.has_class("hidden")
        assert cockpit.size.height > 0


@pytest.mark.asyncio
async def test_bash_drawer_narrow_tucks_expanded_event_log_and_restores(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False, layout_mode="compact")

    async with app.run_test(size=(80, 24), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        drawer = app.query_one("#bash-drawer")

        # Expand #event-log via `l`
        await pilot.press("l")
        await pilot.pause()
        assert app.log_open is True
        assert app.event_log.size.height == 7
        assert app.event_log.history.display is True

        # Open drawer via Ctrl+T -> drawer height 8 at h=24, #event-log tucked to height 1
        await pilot.press("ctrl+t")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert drawer.outer_size.height == 8
        assert app.event_log.size.height == 1
        assert app.event_log.history.display is False
        assert app.log_open is True

        # Pressing `l` from #bash-log while open must NOT expand EventLog or mutate log_open
        drawer.query_one("#bash-log", RichLog).focus()
        await pilot.pause()
        await pilot.press("l")
        await pilot.pause()
        assert app.log_open is True
        assert app.event_log.size.height == 1
        assert app.bash_drawer_open is True

        # Esc closes drawer and restores expanded EventLog (height 7)
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert drawer.size.height == 0
        assert app.log_open is True
        assert app.event_log.size.height == 7
        assert app.event_log.history.display is True


@pytest.mark.asyncio
async def test_bash_drawer_escape_priority_and_visible_focus_fallback(tmp_path: Path) -> None:
    ws = _build_bash_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        tree = app.query_one("#tree", FolioTree)

        # 1. Workbench: Esc closes drawer first and restores #tree focus
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert app.focused is tree

        # 2. Hidden previous focus fallback: focus #dock -> open drawer -> hide #dock -> Esc falls back to visible #tree
        dock = app.query_one("#dock", QuickDock)
        assert not dock.has_class("hidden")
        dock.focus()
        await pilot.pause()
        assert app.focused is dock

        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True

        await pilot.resize_terminal(80, 24)
        await pilot.pause()
        assert dock.has_class("hidden")

        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert app.focused is not None
        assert app.focused is not dock
        assert not app.focused.has_class("hidden")
        assert app.focused is tree

        await pilot.resize_terminal(120, 34)
        await pilot.pause()

        # 3. Explorer: seeds bash_cwd from explorer_dir and Esc restores #explorer-center
        await pilot.press("f")
        await pilot.pause()
        assert app.view_mode == "explorer"
        exp_center = app.query_one("#explorer-center")
        exp_center.focus()
        await pilot.pause()
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert Path(app.bash_cwd).resolve() == Path(app.explorer_dir).resolve()
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert app.focused is exp_center

        # 4. Dual Split Pane B: seeds bash_cwd from pane_b_dir and Esc restores #pane-b
        pane_b = await _open_dual_split_and_focus_pane_b(app, pilot)
        app.pane_b_load_dir(str(ws / "sub"))
        await pilot.pause()
        pane_b.focus()
        await pilot.pause()
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.bash_drawer_open is True
        assert Path(app.bash_cwd).resolve() == (ws / "sub").resolve()
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False
        assert app.focused is pane_b


@pytest.mark.asyncio
async def test_key_legend_bar_bash_drawer_precedence_and_width_fit(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)

    for size in ((80, 24), (120, 34)):
        app = _make_app(tmp_path, ws, explore=False, layout_mode="compact")
        async with app.run_test(size=size, notifications=False) as pilot:
            await _wait_for_scan(app, pilot)
            legend_bar = app.query_one("#key-legend", KeyLegendBar)

            # Move onto a markable file row, then activate real visual mode + marked item before opening BashDrawer
            await pilot.press("down")
            await pilot.pause()
            await pilot.press("V")
            await pilot.pause()
            assert app.marked.count >= 1
            pre_plain = legend_bar.render().plain
            assert "VISUAL" in pre_plain

            # Open BashDrawer (focuses #bash-input) -> Bash hints beat VISUAL override
            await pilot.press("ctrl+t")
            await pilot.pause()
            assert app.bash_drawer_open is True
            assert app.focused is app.query_one("#bash-input", Input)

            rendered_vis = legend_bar.render()
            plain_vis = rendered_vis.plain
            assert "\n" not in plain_vis
            assert cell_len(plain_vis) <= legend_bar.content_size.width, (
                f"KeyLegendBar overflow at {size}: {cell_len(plain_vis)} > {legend_bar.content_size.width} ({plain_vis!r})"
            )
            assert "VISUAL" not in plain_vis
            assert "MARKED" not in plain_vis
            assert "Run" in plain_vis
            assert "Close" in plain_vis
            if size[0] >= 120:
                assert "Stop" in plain_vis
                assert "Copy" in plain_vis
                assert "Full" in plain_vis

            # Exit visual mode while keeping marked.count > 0 -> Bash hints still beat MARKED override
            app.query_one("#tree", FolioTree).visual_anchor = None
            app.refresh_key_legend()
            await pilot.pause()
            assert app.marked.count >= 1

            plain_marked = legend_bar.render().plain
            assert "\n" not in plain_marked
            assert cell_len(plain_marked) <= legend_bar.content_size.width
            assert "MARKED" not in plain_marked
            assert "Run" in plain_marked
            assert "Close" in plain_marked

            # Focusing #bash-log while open also renders Bash Drawer hints within width
            app.query_one("#bash-log", RichLog).focus()
            await pilot.pause()
            plain_log = legend_bar.render().plain
            assert "\n" not in plain_log
            assert cell_len(plain_log) <= legend_bar.content_size.width
            assert "MARKED" not in plain_log
            assert "Run" in plain_log
            assert "Close" in plain_log


# ---------------------------------------------------------------------------
# R-BASH-007 — Live submission, streaming, cwd sync, stale discard, Ctrl+C, Alt+Y, unmount
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_bash_drawer_live_submit_stream_cd_sync_and_noop_echo(tmp_path: Path) -> None:
    ws = _build_bash_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        drawer = app.query_one("#bash-drawer")
        log = drawer.query_one("#bash-log", RichLog)
        inp = drawer.query_one("#bash-input", Input)

        # Open drawer in Explorer
        await pilot.press("grave_accent")
        await pilot.pause()
        assert app.focused is inp

        # 1. Submit directly from active history navigation to prove on_input_submitted clears input
        # and resets history navigation (Down must not restore stashed draft)
        app.bookmarks.record_command("echo seed_hist_only")
        inp.value = "stashed_draft_before_submit"
        await pilot.pause()
        await pilot.press("up")
        await pilot.pause()
        assert inp.value == "echo seed_hist_only"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert inp.value == ""
        await pilot.press("down")
        await pilot.pause()
        assert inp.value == ""

        # 2. Submit new command `echo hello && cd sub`: recorded in history, streams stdout, syncs Explorer
        assert "echo hello && cd sub" not in app.bookmarks.recent_commands
        inp.value = "echo hello && cd sub"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)

        assert inp.value == ""
        assert "echo hello && cd sub" in app.bookmarks.recent_commands
        log_lines = [ln.strip() for ln in _richlog_plain(log).splitlines()]
        plain_lines = [ln.strip() for ln in drawer.plain_output_text().splitlines()]
        assert "hello" in log_lines
        assert "hello" in plain_lines
        assert Path(app.bash_cwd).resolve() == (ws / "sub").resolve()
        assert Path(app.explorer_dir).resolve() == (ws / "sub").resolve()
        assert app.focused is inp
        assert app.bash_last_exit == 0

        # Live placeholder expansion ({name}) in Bash drawer
        sel = app.selected_entry()
        expected_name = sel.name if sel is not None else Path(app.explorer_dir).name
        inp.value = "echo SEL_TOKEN_{name}"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert f"SEL_TOKEN_{expected_name}" in [ln.strip() for ln in drawer.plain_output_text().splitlines()]

        # Plain `echo hi` (no cwd change from start_cwd) must NOT pull Explorer away from `other/`
        app._explorer_load_dir(str(ws / "other"))
        await pilot.pause()
        assert Path(app.explorer_dir).resolve() == (ws / "other").resolve()
        inp.focus()
        await pilot.pause()

        inp.value = "echo hi"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)

        assert "hi" in [ln.strip() for ln in drawer.plain_output_text().splitlines()]
        assert Path(app.bash_cwd).resolve() == (ws / "sub").resolve()
        assert Path(app.explorer_dir).resolve() == (ws / "other").resolve()
        assert app.focused is inp

        # Verify #filter-input submission branch in on_input_submitted was preserved
        await pilot.press("escape")
        await pilot.pause()
        await pilot.press("slash")
        await pilot.pause()
        filter_inp = app.query_one("#filter-input", Input)
        filter_inp.value = "other_item"
        await pilot.press("enter")
        await _wait_for_find(app, pilot, timeout=4.0)
        assert app.explorer_finder_active is True
        assert any(h.name == "other_item.txt" for h in app.explorer_find_hits)


@pytest.mark.asyncio
async def test_bash_drawer_stale_generation_messages_discarded(tmp_path: Path) -> None:
    ws = _build_bash_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert hasattr(app_mod, "BashOutputMessage"), "BashOutputMessage missing from folio.app"
        assert hasattr(app_mod, "BashFinishedMessage"), "BashFinishedMessage missing from folio.app"
        assert app_mod.BashOutputMessage.handler_name == "on_bash_output_message"
        assert app_mod.BashFinishedMessage.handler_name == "on_bash_finished_message"

        import folio.bash_runner as bash_runner_mod

        BashRunResult = bash_runner_mod.BashRunResult
        drawer = app.query_one("#bash-drawer")
        log = drawer.query_one("#bash-log", RichLog)
        inp = drawer.query_one("#bash-input", Input)

        await pilot.press("grave_accent")
        await pilot.pause()

        inp.value = "echo current_gen_ok"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)

        cur_gen = app.bash_generation
        cur_cwd = app.bash_cwd
        cur_exp = app.explorer_dir
        cur_exit = app.bash_last_exit
        assert cur_gen >= 1
        assert "current_gen_ok" in drawer.plain_output_text()

        # Post stale-generation output and finished messages
        stale_gen = cur_gen - 1
        app.post_message(app_mod.BashOutputMessage(stale_gen, "STALE_CHUNK_MUST_NOT_APPEAR\n"))
        app.post_message(
            app_mod.BashFinishedMessage(
                BashRunResult(
                    generation=stale_gen,
                    command="cd other && exit 99",
                    returncode=99,
                    cwd=str(ws / "other"),
                    start_cwd=cur_cwd,
                )
            )
        )
        await pilot.pause()
        await pilot.pause()

        assert "STALE_CHUNK_MUST_NOT_APPEAR" not in drawer.plain_output_text()
        assert "STALE_CHUNK_MUST_NOT_APPEAR" not in _richlog_plain(log)
        assert app.bash_last_exit == cur_exit
        assert app.bash_cwd == cur_cwd
        assert app.explorer_dir == cur_exp

        # Submitting with bash_backend=None warns honestly without crashing
        app.bash_backend = None
        prev_events = len(app.event_log.entries)
        inp.value = "echo missing_backend"
        await pilot.press("enter")
        await pilot.pause()
        assert app.is_running is True
        assert app.bash_running is False
        assert len(app.event_log.entries) > prev_events


@pytest.mark.asyncio
async def test_bash_drawer_ctrl_c_cancels_live_sleep_and_clears_idle_input(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)
    pid_file = tmp_path / "ctrl_c_sleep.pid"
    child_pid: int | None = None

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_for_scan(app, pilot)
            drawer = app.query_one("#bash-drawer")
            inp = drawer.query_one("#bash-input", Input)

            await pilot.press("grave_accent")
            await pilot.pause()

            # Launch a real long-running sleep process recording its native OS PID
            inp.value = _sleeper_cmd(pid_file, seconds=20)
            await pilot.press("enter")

            child_pid = await _wait_for_pid_file(pid_file, pilot, timeout=5.0)
            assert child_pid is not None, "Long-running bash child did not start"
            assert app.bash_running is True
            assert _pid_is_live(child_pid) is True

            # Ctrl+C kills child process group without quitting FolioApp
            await pilot.press("ctrl+c")
            await pilot.pause()
            await pilot.pause()

            assert app.is_running is True
            assert app.bash_running is False
            assert _wait_for_pid_dead(child_pid, timeout=2.5) is True
            plain_out = drawer.plain_output_text().lower()
            assert "cancel" in plain_out or "^c" in plain_out

            # Idle Ctrl+C clears #bash-input without quitting FolioApp
            inp.focus()
            inp.value = "unsent_draft_command"
            await pilot.pause()
            await pilot.press("ctrl+c")
            await pilot.pause()
            assert app.is_running is True
            assert inp.value == ""

            # Open ModalScreen guards Ctrl+C so drawer input is not cleared underneath
            inp.value = "keep_while_modal_open"
            app.push_screen(HelpModal())
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            await pilot.press("ctrl+c")
            await pilot.pause()
            assert isinstance(app.screen, HelpModal)
            assert inp.value == "keep_while_modal_open"
    finally:
        _force_kill_pid_if_live(child_pid)


@pytest.mark.asyncio
async def test_bash_drawer_alt_y_copy_output_error_and_modal_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _isolate_operator_state: dict[str, Any],
) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)
    copied: list[str] = _isolate_operator_state["copied"]

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        drawer = app.query_one("#bash-drawer")
        inp = drawer.query_one("#bash-input", Input)

        await pilot.press("grave_accent")
        await pilot.pause()

        inp.value = r"printf '\033[32mCLIPBOARD_%s_%d\033[0m\n' PLAIN 42"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)

        # Alt+Y copies plain ANSI-stripped scrollback text
        copied.clear()
        await pilot.press("alt+y")
        await pilot.pause()
        assert len(copied) == 1
        assert "CLIPBOARD_PLAIN_42" in copied[0]
        assert "\x1b" not in copied[0]

        # ActionError from clipboard backend is handled cleanly without crashing
        def _failing_copy(_text: str, **_kwargs: Any) -> ActionResult:
            raise ActionError("clipboard tool unavailable")

        monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _failing_copy)
        prev_logs = len(app.event_log.entries)
        await pilot.press("alt+y")
        await pilot.pause()
        assert app.is_running is True
        assert len(app.event_log.entries) > prev_logs

        # Guarded on ModalScreen
        recorded_modal: list[str] = []

        def _spy_copy(text: str, **_kwargs: Any) -> ActionResult:
            recorded_modal.append(text)
            return ActionResult(True, "Copied", backend="mock")

        monkeypatch.setattr(app_mod, "copy_text_to_clipboard", _spy_copy)
        app.push_screen(HelpModal())
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        await pilot.press("alt+y")
        await pilot.pause()
        assert recorded_modal == []
        assert isinstance(app.screen, HelpModal)


@pytest.mark.asyncio
async def test_bash_drawer_on_unmount_terminates_active_child_process(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)
    pid_file = tmp_path / "unmount_sleep.pid"
    child_pid: int | None = None
    cancel_calls = 0

    try:
        async with app.run_test(size=(120, 34), notifications=False) as pilot:
            await _wait_for_scan(app, pilot)
            assert hasattr(app, "bash_runner"), "FolioApp.bash_runner missing"
            orig_cancel = app.bash_runner.cancel

            def _wrapped_cancel(*args: Any, **kwargs: Any) -> bool:
                nonlocal cancel_calls
                cancel_calls += 1
                return orig_cancel(*args, **kwargs)

            app.bash_runner.cancel = _wrapped_cancel  # type: ignore[method-assign]

            drawer = app.query_one("#bash-drawer")
            inp = drawer.query_one("#bash-input", Input)
            await pilot.press("grave_accent")
            await pilot.pause()

            inp.value = _sleeper_cmd(pid_file, seconds=25)
            await pilot.press("enter")

            child_pid = await _wait_for_pid_file(pid_file, pilot, timeout=5.0)
            assert child_pid is not None, "Long-running bash child did not start"
            assert app.bash_running is True
            assert _pid_is_live(child_pid) is True

        # Context exit ran Textual on_unmount()
        assert cancel_calls >= 1
        assert _wait_for_pid_dead(child_pid, timeout=2.5) is True
    finally:
        _force_kill_pid_if_live(child_pid)


# ---------------------------------------------------------------------------
# R-BASH-008 — Fullscreen interactive Bash handoff via app.suspend()
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fullscreen_bash_handoff_suspends_runs_and_rescans(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert hasattr(app, "bash_backend") and app.bash_backend is not None
        import folio.bash_runner as bash_runner_mod

        events: list[Any] = []
        suspend_active = {"flag": False}

        @contextlib.contextmanager
        def _fake_suspend() -> Any:
            events.append("suspend_enter")
            suspend_active["flag"] = True
            try:
                yield
            finally:
                suspend_active["flag"] = False
                events.append("suspend_exit")

        def _fake_run(argv: list[str], **kwargs: Any) -> SimpleNamespace:
            assert suspend_active["flag"] is True, "subprocess.run must execute inside app.suspend()"
            events.append(("run", list(argv), kwargs.get("cwd")))
            return SimpleNamespace(returncode=0)

        orig_rescan = app.action_rescan

        def _spy_rescan() -> None:
            events.append("rescan")
            orig_rescan()

        monkeypatch.setattr(app, "suspend", _fake_suspend)
        monkeypatch.setattr(app_mod.subprocess, "run", _fake_run)
        monkeypatch.setattr(app, "action_rescan", _spy_rescan)

        await pilot.press("alt+!")
        await pilot.pause()

        assert len(events) >= 4, f"Expected suspend_enter, run, suspend_exit, rescan; got {events!r}"
        assert events[0] == "suspend_enter"
        assert events[1][0] == "run"
        run_argv, run_cwd = events[1][1], events[1][2]
        assert run_cwd is not None and Path(run_cwd).resolve() == ws.resolve()
        expected_argv = bash_runner_mod.build_interactive_argv(app.bash_backend, run_cwd)
        assert run_argv == expected_argv
        assert events[2] == "suspend_exit"
        assert "rescan" in events[3:]


@pytest.mark.asyncio
async def test_fullscreen_bash_handoff_handles_errors_missing_bash_and_modal_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert hasattr(app, "bash_backend")

        # 1. SuspendNotSupported is caught cleanly and logs a warning without crashing
        def _unsupported_suspend() -> Any:
            raise SuspendNotSupported("headless driver does not support suspend")

        monkeypatch.setattr(app, "suspend", _unsupported_suspend)
        prev_logs = len(app.event_log.entries)
        await pilot.press("alt+!")
        await pilot.pause()
        assert app.is_running is True
        new_entries = app.event_log.entries[prev_logs:]
        assert any(sev in {"warning", "error"} for _, sev, _ in new_entries)

        # 2. Missing bash_backend=None logs an honest warning without calling subprocess.run
        orig_backend = app.bash_backend
        app.bash_backend = None

        def _forbid_run(*_args: Any, **_kwargs: Any) -> Any:
            raise AssertionError("subprocess.run must not be called when bash_backend is None")

        monkeypatch.setattr(app_mod.subprocess, "run", _forbid_run)
        prev_logs = len(app.event_log.entries)
        await pilot.press("alt+!")
        await pilot.pause()
        assert app.is_running is True
        new_entries = app.event_log.entries[prev_logs:]
        assert any(sev in {"warning", "error"} and "bash" in msg.lower() for _, sev, msg in new_entries)

        # 3. ModalScreen blocks Alt+! completely
        app.bash_backend = orig_backend

        def _forbid_suspend() -> Any:
            raise AssertionError("suspend() must not be called while a ModalScreen is open")

        monkeypatch.setattr(app, "suspend", _forbid_suspend)
        app.push_screen(HelpModal())
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)
        await pilot.press("alt+!")
        await pilot.pause()
        assert isinstance(app.screen, HelpModal)


# ---------------------------------------------------------------------------
# R-BASH-009 — Alt+B shell preference persistence, Bash-first colon routing & palette
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_alt_b_toggles_and_persists_command_shell_pref_across_restart(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    bm_file = tmp_path / "shell_pref_bookmarks.json"

    # Session 1: default "bash" -> Alt+B toggles to "powershell" and persists to bookmarks.json
    app1 = _make_app(tmp_path, ws, explore=False, bookmarks_path=bm_file)
    async with app1.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app1, pilot)
        assert app1.command_shell_pref == "bash"

        await pilot.press("grave_accent")
        await pilot.pause()
        hdr = app1.query_one("#bash-header", Static)
        assert ":BASH" in _static_plain(hdr)

        await pilot.press("alt+b")
        await pilot.pause()
        assert app1.command_shell_pref == "powershell"
        assert app1.bookmarks.get_pref("command_shell") == "powershell"
        assert ":PS" in _static_plain(hdr)

        persisted = json.loads(bm_file.read_text(encoding="utf-8"))
        assert persisted["preferences"]["command_shell"] == "powershell"

        # Open ModalScreen blocks Alt+B toggle
        app1.push_screen(HelpModal())
        await pilot.pause()
        assert isinstance(app1.screen, HelpModal)
        await pilot.press("alt+b")
        await pilot.pause()
        assert app1.command_shell_pref == "powershell"
        assert isinstance(app1.screen, HelpModal)
        await pilot.press("escape")
        await pilot.pause()

    # Session 2: fresh FolioApp restores "powershell" on startup, then Alt+B toggles back to "bash"
    app2 = _make_app(tmp_path, ws, explore=False, bookmarks_path=bm_file)
    async with app2.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app2, pilot)
        assert app2.command_shell_pref == "powershell"

        await pilot.press("alt+b")
        await pilot.pause()
        assert app2.command_shell_pref == "bash"
        assert app2.bookmarks.get_pref("command_shell") == "bash"


@pytest.mark.asyncio
async def test_colon_adhoc_command_routes_bash_default_and_records_history(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert app.command_shell_pref == "bash"
        assert app.bash_backend is not None

        sel = app.selected_entry()
        expected_name = sel.name if sel is not None else ws.name

        await pilot.press("colon")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)

        cmd_text = "echo BASH_COLON_ROUTED_{name}"
        app.screen.query_one("#hub-query", Input).value = f"> {cmd_text}"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert isinstance(app.screen, CommandOutputModal)
        assert app.screen.result.returncode == 0
        assert f"BASH_COLON_ROUTED_{expected_name}" in app.screen.result.stdout
        assert app.screen.result.argv[0] == app.bash_backend.executable
        assert cmd_text in app.bookmarks.recent_commands


@pytest.mark.asyncio
async def test_colon_adhoc_command_falls_back_to_powershell_when_selected_or_missing_bash(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)
    captured: list[tuple[Any, Any, dict[str, Any]]] = []

    def _spy_build_tool_argv(spec: Any, target: Any, **kwargs: Any) -> tuple[list[str], str]:
        captured.append((spec, target, dict(kwargs)))
        return ([sys.executable, "-c", "print('PS_FALLBACK_OK')"], str(ws))

    monkeypatch.setattr(app_mod, "build_tool_argv", _spy_build_tool_argv)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        assert app.command_shell_pref == "bash"

        # 1. Switch to PowerShell via Alt+B -> ad-hoc `:` command routes as kind="pwsh_alias"
        await pilot.press("alt+b")
        await pilot.pause()
        assert app.command_shell_pref == "powershell"

        await pilot.press("colon")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        app.screen.query_one("#hub-query", Input).value = "> Get-ChildItem"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert len(captured) == 1
        assert captured[0][0].kind == "pwsh_alias"
        assert "Get-ChildItem" in app.bookmarks.recent_commands

        if isinstance(app.screen, CommandOutputModal):
            await pilot.press("escape")
            await pilot.pause()

        # 2. Switch back to Bash pref, but simulate host with bash_backend=None -> falls back to kind="pwsh_alias"
        await pilot.press("alt+b")
        await pilot.pause()
        assert app.command_shell_pref == "bash"
        app.bash_backend = None

        await pilot.press("colon")
        await pilot.pause()
        assert isinstance(app.screen, ToolLauncherModal)
        app.screen.query_one("#hub-query", Input).value = "> Write-Output fallback"
        await pilot.pause()
        await pilot.press("enter")
        await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.pause()

        assert len(captured) == 2
        assert captured[1][0].kind == "pwsh_alias"
        assert captured[1][2].get("bash_backend") is None
        assert "Write-Output fallback" in app.bookmarks.recent_commands


@pytest.mark.asyncio
async def test_command_palette_registers_bash_actions_and_keeps_adhoc_pwsh(tmp_path: Path) -> None:
    ws = _build_flat_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=False)

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        items = FolioCommands(app.screen)._items()
        entries = [(str(title).lower(), str(help_txt).lower(), cb) for title, help_txt, cb in items]

        def _find_entry(*keywords: str) -> tuple[str, str, Any] | None:
            for title, help_txt, cb in entries:
                blob = f"{title} {help_txt}"
                if all(k in blob for k in keywords):
                    return (title, help_txt, cb)
            return None

        drawer_item = _find_entry("bash", "drawer")
        fullscreen_item = _find_entry("fullscreen", "bash")
        shell_toggle_item = _find_entry("powershell", "alt+b") or _find_entry("shell", "alt+b")
        stop_item = _find_entry("stop", "bash") or _find_entry("cancel", "bash")
        copy_item = _find_entry("copy", "bash")

        assert drawer_item is not None and callable(drawer_item[2]), (
            f"Bash Drawer missing from palette ({len(entries)} items)"
        )
        assert fullscreen_item is not None and callable(fullscreen_item[2]), "Fullscreen Bash missing from palette"
        assert shell_toggle_item is not None and callable(shell_toggle_item[2]), "Toggle Bash/PowerShell missing from palette"
        assert stop_item is not None and callable(stop_item[2]), "Stop Bash Command missing from palette"
        assert copy_item is not None and callable(copy_item[2]), "Copy Bash Output missing from palette"

        # Invoke registered palette callbacks live to prove genuine wiring
        drawer_item[2]()
        await pilot.pause()
        assert app.bash_drawer_open is True
        drawer_item[2]()
        await pilot.pause()
        assert app.bash_drawer_open is False

        prev_pref = app.command_shell_pref
        shell_toggle_item[2]()
        await pilot.pause()
        assert app.command_shell_pref != prev_pref

        # F-11 compatibility: action_adhoc_pwsh and KEYMAP_SECTIONS remain intact
        assert hasattr(FolioApp, "action_adhoc_pwsh") and callable(app.action_adhoc_pwsh)
        owners = (FolioApp, FolioTree, QuickDock)
        for section_title, _role, rows in KEYMAP_SECTIONS:
            for key_lbl, _desc, action_name in rows:
                assert any(hasattr(cls, f"action_{action_name}") for cls in owners), (
                    f"Phantom keymap entry in '{section_title}': {key_lbl!r} -> action_{action_name}"
                )


@pytest.mark.asyncio
async def test_e5_regressions_alt_bang_active_dir_pane_b_cd_sync_and_shrunk_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-15, F-17, F-18: Alt+! uses active dir when drawer closed, Dual Split Pane B cd syncs Pane B not Pane A, and step_history guards shrunk history."""
    ws = _build_bash_workspace(tmp_path)
    app = _make_app(tmp_path, ws, explore=True)
    launched_cwds: list[str] = []

    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await _wait_for_scan(app, pilot)
        drawer = app.query_one("#bash-drawer", widgets_mod.BashDrawer)
        inp = drawer.query_one("#bash-input", Input)

        # F-18: step_history(+1, []) after stepping up must not raise IndexError and must restore draft
        await pilot.press("grave_accent")
        await pilot.pause()
        inp.value = "my_draft"
        await pilot.pause()
        drawer.step_history(-1, ["cmd_new", "cmd_old"])
        assert inp.value == "cmd_new"
        drawer.step_history(-1, ["cmd_new", "cmd_old"])
        assert inp.value == "cmd_old"
        drawer.step_history(+1, [])
        assert inp.value == "my_draft"

        # Run cd sub, close drawer, navigate Explorer to `other`, then verify Alt+! uses `other` (F-15)
        inp.value = "cd sub"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert Path(app.bash_cwd).resolve() == (ws / "sub").resolve()
        await pilot.press("escape")
        await pilot.pause()
        assert app.bash_drawer_open is False

        app._explorer_load_dir(str(ws / "other"), refresh=True)
        await pilot.pause()
        assert Path(app.explorer_dir).resolve() == (ws / "other").resolve()

        from contextlib import contextmanager

        @contextmanager
        def _fake_suspend():
            yield

        def _fake_run(argv, cwd=None, **_kw):
            launched_cwds.append(str(cwd))
            return SimpleNamespace(returncode=0)

        monkeypatch.setattr(app, "suspend", _fake_suspend)
        monkeypatch.setattr(app_mod.subprocess, "run", _fake_run)
        monkeypatch.setattr(app, "action_rescan", lambda: None)

        await pilot.press("alt+!")
        await pilot.pause()
        assert launched_cwds == [str((ws / "other").resolve())]

        # F-17: Dual Split Pane B active in Explorer -> cd sub syncs Pane B without overwriting Pane A (`other`)
        pane_b = await _open_dual_split_and_focus_pane_b(app, pilot)
        app.pane_b_load_dir(str(ws), refresh=True)
        pane_b.focus()
        await pilot.pause()
        assert app._is_pane_b_active() is True
        assert Path(app.explorer_dir).resolve() == (ws / "other").resolve()
        assert Path(app.pane_b_dir).resolve() == ws.resolve()

        await pilot.press("grave_accent")
        await pilot.pause()
        assert Path(app.bash_cwd).resolve() == ws.resolve()
        inp.value = "cd sub"
        await pilot.press("enter")
        await _wait_for_bash(app, pilot, timeout=5.0)
        assert Path(app.pane_b_dir).resolve() == (ws / "sub").resolve()
        assert Path(app.explorer_dir).resolve() == (ws / "other").resolve()
        assert app.focused is inp
