"""Moving keyboard focus between our pop-up boxes and the window being dictated into."""
from __future__ import annotations

import sys


def _user32():
    import ctypes

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    return user32


def foreground() -> int | None:
    """The window that currently has the keyboard (None off Windows)."""
    if sys.platform != "win32":
        return None
    return _user32().GetForegroundWindow()


def focus(hwnd: int | None) -> None:
    """Give the keyboard to `hwnd`.

    Windows normally stops a background program taking focus, so we briefly join
    the input queue of whichever window has it now.
    """
    if sys.platform != "win32" or not hwnd:
        return
    import ctypes

    user32 = _user32()
    current = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
    me = ctypes.windll.kernel32.GetCurrentThreadId()
    attached = bool(current) and current != me and user32.AttachThreadInput(me, current, True)
    try:
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(me, current, False)
