"""Windows-first + Linux cross-platform clipboard and OS quick-open seams (argv-list only)."""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence


class ActionError(RuntimeError):
    """Raised when a clipboard or OS launch action cannot be completed safely."""


@dataclass(frozen=True, slots=True)
class ActionResult:
    ok: bool
    message: str
    backend: str = ""
    argv: tuple[str, ...] = ()


def _validate_text(text: str) -> None:
    if "\0" in text:
        raise ActionError("Text cannot contain a NUL character")


def _validate_path(path: str | Path) -> Path:
    raw = str(path)
    if not raw or "\0" in raw:
        raise ActionError("Path is empty or contains an invalid NUL character")
    target = Path(raw)
    if not target.exists():
        raise ActionError(f"Path does not exist: {raw}")
    return target


def _write_win32_clipboard(text: str) -> None:
    from ctypes import wintypes

    try:
        payload = text.encode("utf-16-le") + b"\0\0"
    except UnicodeEncodeError as exc:
        raise ActionError(f"Clipboard text cannot be encoded as UTF-16: {exc}") from exc

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalFree.restype = wintypes.HGLOBAL

    def _win_err(op: str, code: int) -> ActionError:
        detail = ctypes.FormatError(code).strip() if code else "no detail"
        return ActionError(f"{op} failed (Win32 error {code}: {detail})")

    memory = kernel32.GlobalAlloc(0x0002, len(payload))
    if not memory:
        raise _win_err("GlobalAlloc", ctypes.get_last_error())
    opened = False
    try:
        address = kernel32.GlobalLock(memory)
        if not address:
            raise _win_err("GlobalLock", ctypes.get_last_error())
        try:
            ctypes.memmove(address, payload, len(payload))
        finally:
            ctypes.set_last_error(0)
            if not kernel32.GlobalUnlock(memory):
                code = ctypes.get_last_error()
                if code:
                    raise _win_err("GlobalUnlock", code)

        for attempt in range(8):
            if user32.OpenClipboard(None):
                opened = True
                break
            code = ctypes.get_last_error()
            if code != 5 or attempt == 7:
                raise _win_err("OpenClipboard", code)
            time.sleep(0.05)
        if not user32.EmptyClipboard():
            raise _win_err("EmptyClipboard", ctypes.get_last_error())
        if not user32.SetClipboardData(13, memory):
            raise _win_err("SetClipboardData", ctypes.get_last_error())
        memory = None
    finally:
        if memory is not None:
            kernel32.GlobalFree(memory)
        if opened:
            user32.CloseClipboard()


def _detect_posix_clipboard_argv(
    platform_name: str,
    which: Callable[[str], str | None],
    env: dict[str, str],
) -> tuple[str, list[str]]:
    if platform_name == "darwin":
        if which("pbcopy"):
            return ("pbcopy", ["pbcopy"])
        raise ActionError("macOS pbcopy not found on PATH")
    candidates: list[tuple[str, list[str]]] = []
    if env.get("WAYLAND_DISPLAY"):
        candidates.append(("wl-copy", ["wl-copy"]))
    candidates.extend([
        ("xclip", ["xclip", "-selection", "clipboard"]),
        ("xsel", ["xsel", "--clipboard", "--input"]),
        ("wl-copy", ["wl-copy"]),
    ])
    for name, argv in candidates:
        if which(argv[0]):
            return (name, argv)
    raise ActionError("No clipboard helper found (install wl-copy, xclip, or xsel)")


def copy_text_to_clipboard(
    text: str,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    run_cmd: Callable[..., object] = subprocess.run,
    win32_writer: Callable[[str], None] = _write_win32_clipboard,
    env: dict[str, str] | None = None,
) -> ActionResult:
    """Write Unicode text to the OS clipboard (Win32 primary, Wayland/X11/macOS secondary)."""
    _validate_text(text)
    plat = sys.platform if platform_name is None else platform_name
    if plat == "win32":
        win32_writer(text)
        return ActionResult(True, f"Copied {len(text):,} chars to Windows clipboard", backend="win32")

    backend, argv = _detect_posix_clipboard_argv(plat, which, os.environ if env is None else env)
    try:
        run_cmd(argv, input=text.encode("utf-8"), check=True, timeout=5)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ActionError(f"Clipboard write via {backend} failed: {exc}") from exc
    return ActionResult(True, f"Copied {len(text):,} chars via {backend}", backend=backend, argv=tuple(argv))


def format_paths_for_clipboard(paths: Sequence[str], *, platform_name: str | None = None) -> str:
    """Join paths deterministically with CRLF on Windows and LF on POSIX."""
    plat = sys.platform if platform_name is None else platform_name
    sep = "\r\n" if plat == "win32" else "\n"
    ordered = sorted({p for p in paths if p}, key=lambda p: (p.casefold(), p))
    return sep.join(ordered)


def _default_spawn(argv: list[str], cwd: str | None = None) -> None:
    subprocess.Popen(
        argv,
        cwd=cwd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=(os.name != "nt"),
    )


def open_file_in_os(
    path: str | Path,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    spawn: Callable[..., object] = _default_spawn,
    startfile: Callable[[str], None] | None = None,
) -> ActionResult:
    """Open an existing file or folder with the OS default handler (never uses a shell)."""
    target = _validate_path(path)
    plat = sys.platform if platform_name is None else platform_name
    if plat == "win32":
        launcher = startfile if startfile is not None else getattr(os, "startfile", None)
        if launcher is None:
            raise ActionError("os.startfile is unavailable on this runtime")
        try:
            launcher(str(target))
        except OSError as exc:
            raise ActionError(f"Could not open {target.name}: {exc}") from exc
        return ActionResult(True, f"Opened {target.name}", backend="startfile")

    opener = "open" if plat == "darwin" else "xdg-open"
    if not which(opener):
        raise ActionError(f"OS opener '{opener}' not found on PATH")
    argv = [opener, str(target)]
    try:
        spawn(argv)
    except OSError as exc:
        raise ActionError(f"Could not launch {opener}: {exc}") from exc
    return ActionResult(True, f"Opened {target.name} via {opener}", backend=opener, argv=tuple(argv))


def reveal_in_file_manager(
    path: str | Path,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    spawn: Callable[..., object] = _default_spawn,
) -> ActionResult:
    """Open the folder in Explorer / Finder / Linux file manager (selecting file on Win/macOS)."""
    target = _validate_path(path)
    plat = sys.platform if platform_name is None else platform_name

    if plat == "win32":
        argv = ["explorer.exe", f"/select,{target}"] if target.is_file() else ["explorer.exe", str(target)]
        backend = "explorer"
    elif plat == "darwin":
        if not which("open"):
            raise ActionError("macOS 'open' command not found")
        argv = ["open", "-R", str(target)] if target.is_file() else ["open", str(target)]
        backend = "open"
    else:
        if not which("xdg-open"):
            raise ActionError("Linux 'xdg-open' command not found on PATH")
        folder = target.parent if target.is_file() else target
        argv = ["xdg-open", str(folder)]
        backend = "xdg-open"

    try:
        spawn(argv)
    except OSError as exc:
        raise ActionError(f"Could not open file manager ({backend}): {exc}") from exc
    return ActionResult(True, f"Revealed {target.name} in {backend}", backend=backend, argv=tuple(argv))


def open_terminal_in_folder(
    path: str | Path,
    *,
    platform_name: str | None = None,
    which: Callable[[str], str | None] = shutil.which,
    spawn: Callable[..., object] = _default_spawn,
    env: dict[str, str] | None = None,
) -> ActionResult:
    """Spawn a standalone terminal window rooted at `path` (or its parent if `path` is a file)."""
    target = _validate_path(path)
    folder = target.parent if target.is_file() else target
    if not folder.is_dir():
        raise ActionError(f"Not a directory: {folder}")

    plat = sys.platform if platform_name is None else platform_name
    environ = os.environ if env is None else env

    if plat == "win32":
        if which("wt.exe") or which("wt"):
            exe = which("wt.exe") or which("wt") or "wt.exe"
            argv = [exe, "-d", str(folder)]
            backend = "wt"
        elif which("powershell.exe"):
            argv = ["powershell.exe", "-NoExit"]
            backend = "powershell"
        else:
            argv = ["cmd.exe"]
            backend = "cmd"
    elif plat == "darwin":
        argv = ["open", "-a", "Terminal", str(folder)]
        backend = "Terminal"
    else:
        argv = []
        backend = ""
        env_term = environ.get("TERMINAL", "").strip()
        if env_term and which(env_term):
            argv = [env_term]
            backend = env_term
        else:
            linux_terms = [
                ("cosmic-term", ["cosmic-term"]),
                ("gnome-terminal", ["gnome-terminal", f"--working-directory={folder}"]),
                ("kitty", ["kitty", "--directory", str(folder)]),
                ("alacritty", ["alacritty", "--working-directory", str(folder)]),
                ("wezterm", ["wezterm", "start", "--cwd", str(folder)]),
                ("x-terminal-emulator", ["x-terminal-emulator"]),
            ]
            for name, cmd in linux_terms:
                if which(name):
                    argv = cmd
                    backend = name
                    break
        if not argv:
            raise ActionError("No terminal emulator found (set $TERMINAL or install cosmic-term/gnome-terminal/kitty)")

    try:
        spawn(argv, cwd=str(folder))
    except OSError as exc:
        raise ActionError(f"Could not launch terminal ({backend}): {exc}") from exc
    return ActionResult(True, f"Opened {backend} in {folder.name or folder}", backend=backend, argv=tuple(argv))
