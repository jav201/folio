"""Write Unicode text to the Windows clipboard using only the standard library."""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes


class ClipboardError(RuntimeError):
    pass


def _error(operation: str, code: int) -> ClipboardError:
    detail = ctypes.FormatError(code).strip() if code else "no additional detail"
    return ClipboardError(f"{operation} failed · Win32 error {code}: {detail}")


def set_clipboard_text(text: str) -> None:
    if os.name != "nt":
        raise ClipboardError("Windows clipboard is available only on Windows")
    if "\0" in text:
        raise ClipboardError("Clipboard text cannot contain a NUL character")
    try:
        payload = text.encode("utf-16-le") + b"\0\0"
    except UnicodeEncodeError as error:
        raise ClipboardError(f"Clipboard text cannot be encoded as UTF-16: {error}") from error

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

    memory = kernel32.GlobalAlloc(0x0002, len(payload))
    if not memory:
        raise _error("GlobalAlloc", ctypes.get_last_error())
    opened = False
    try:
        address = kernel32.GlobalLock(memory)
        if not address:
            raise _error("GlobalLock", ctypes.get_last_error())
        try:
            ctypes.memmove(address, payload, len(payload))
        finally:
            ctypes.set_last_error(0)
            if not kernel32.GlobalUnlock(memory):
                code = ctypes.get_last_error()
                if code:
                    raise _error("GlobalUnlock", code)

        for attempt in range(8):
            if user32.OpenClipboard(None):
                opened = True
                break
            code = ctypes.get_last_error()
            if code != 5 or attempt == 7:
                raise _error("OpenClipboard", code)
            time.sleep(0.05)
        if not user32.EmptyClipboard():
            raise _error("EmptyClipboard", ctypes.get_last_error())
        if not user32.SetClipboardData(13, memory):
            raise _error("SetClipboardData(CF_UNICODETEXT)", ctypes.get_last_error())
        memory = None
    finally:
        if memory is not None:
            kernel32.GlobalFree(memory)
        if opened:
            user32.CloseClipboard()
