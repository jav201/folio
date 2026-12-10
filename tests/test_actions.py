"""Unit tests for folio.actions: Windows-first + Linux clipboard and OS handoff seams."""
from __future__ import annotations

from pathlib import Path

import pytest

from folio.actions import (
    ActionError,
    copy_text_to_clipboard,
    format_paths_for_clipboard,
    open_file_in_os,
    open_terminal_in_folder,
    reveal_in_file_manager,
)


def test_clipboard_dispatches_win32_on_windows_and_wl_copy_on_wayland():
    captured: list[str] = []
    res_win = copy_text_to_clipboard(
        "C:\\Projects\\a.txt",
        platform_name="win32",
        win32_writer=captured.append,
    )
    assert res_win.ok and res_win.backend == "win32"
    assert captured == ["C:\\Projects\\a.txt"]

    calls: list[tuple[list[str], bytes]] = []

    def fake_run(argv, *, input, check, timeout):
        calls.append((argv, input))

    res_lin = copy_text_to_clipboard(
        "/tmp/a.txt",
        platform_name="linux",
        which=lambda name: f"/usr/bin/{name}" if name == "wl-copy" else None,
        run_cmd=fake_run,
        env={"WAYLAND_DISPLAY": "wayland-1"},
    )
    assert res_lin.ok and res_lin.backend == "wl-copy"
    assert calls == [(["wl-copy"], b"/tmp/a.txt")]


def test_clipboard_rejects_nul_bytes_and_missing_linux_helper():
    with pytest.raises(ActionError, match="NUL"):
        copy_text_to_clipboard("bad\x00path", platform_name="win32", win32_writer=lambda _: None)

    with pytest.raises(ActionError, match="No clipboard helper"):
        copy_text_to_clipboard("hello", platform_name="linux", which=lambda _: None, env={})


def test_format_paths_uses_crlf_on_windows_and_lf_on_linux():
    paths = ["/b/file.txt", "/a/file.txt", "/a/file.txt"]
    assert format_paths_for_clipboard(paths, platform_name="win32") == "/a/file.txt\r\n/b/file.txt"
    assert format_paths_for_clipboard(paths, platform_name="linux") == "/a/file.txt\n/b/file.txt"


def test_open_file_in_os_uses_startfile_on_windows_and_argv_list_on_linux(tmp_path: Path):
    sample = tmp_path / "notes.md"
    sample.write_text("hi", encoding="utf-8")

    started: list[str] = []
    res_w = open_file_in_os(sample, platform_name="win32", startfile=started.append)
    assert res_w.backend == "startfile"
    assert started == [str(sample)]

    spawned: list[list[str]] = []
    res_l = open_file_in_os(
        sample,
        platform_name="linux",
        which=lambda n: "/usr/bin/xdg-open" if n == "xdg-open" else None,
        spawn=lambda argv, cwd=None: spawned.append(argv),
    )
    assert res_l.backend == "xdg-open"
    assert spawned == [["xdg-open", str(sample)]]

    with pytest.raises(ActionError, match="does not exist"):
        open_file_in_os(tmp_path / "missing.txt", platform_name="linux")


def test_reveal_in_file_manager_selects_file_on_windows_and_opens_parent_on_linux(tmp_path: Path):
    sample = tmp_path / "report.pdf"
    sample.write_bytes(b"%PDF")

    win_calls: list[list[str]] = []
    res_w = reveal_in_file_manager(sample, platform_name="win32", spawn=lambda argv, cwd=None: win_calls.append(argv))
    assert res_w.backend == "explorer"
    assert win_calls == [["explorer.exe", f"/select,{sample}"]]

    lin_calls: list[list[str]] = []
    res_l = reveal_in_file_manager(
        sample,
        platform_name="linux",
        which=lambda n: "/usr/bin/xdg-open" if n == "xdg-open" else None,
        spawn=lambda argv, cwd=None: lin_calls.append(argv),
    )
    assert res_l.backend == "xdg-open"
    assert lin_calls == [["xdg-open", str(tmp_path)]]


def test_open_terminal_resolves_parent_for_files_and_prefers_wt_on_windows(tmp_path: Path):
    sample = tmp_path / "code.py"
    sample.write_text("x = 1\n", encoding="utf-8")

    win_calls: list[tuple[list[str], str | None]] = []
    res_w = open_terminal_in_folder(
        sample,
        platform_name="win32",
        which=lambda n: "C:\\wt.exe" if n == "wt.exe" else None,
        spawn=lambda argv, cwd=None: win_calls.append((argv, cwd)),
    )
    assert res_w.backend == "wt"
    assert win_calls == [(["C:\\wt.exe", "-d", str(tmp_path)], str(tmp_path))]

    lin_calls: list[tuple[list[str], str | None]] = []
    res_l = open_terminal_in_folder(
        sample,
        platform_name="linux",
        which=lambda n: "/usr/bin/cosmic-term" if n == "cosmic-term" else None,
        spawn=lambda argv, cwd=None: lin_calls.append((argv, cwd)),
        env={},
    )
    assert res_l.backend == "cosmic-term"
    assert lin_calls == [(["cosmic-term"], str(tmp_path))]
