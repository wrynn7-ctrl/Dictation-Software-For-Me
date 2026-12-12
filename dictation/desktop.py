"""Small things that differ between Windows and Linux desktops."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def open_path(path: Path | str) -> None:
    """Open a file with whatever the desktop uses for it."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    else:
        subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_lock = None  # kept for the life of the process


def already_running(folder: Path) -> bool:
    """Two copies would both react to the hotkey and type everything twice."""
    global _lock
    if sys.platform == "win32":
        import ctypes

        _lock = ctypes.windll.kernel32.CreateMutexW(None, False, "DictationSoftwareSingleInstance")
        return ctypes.windll.kernel32.GetLastError() == 183  # ERROR_ALREADY_EXISTS
    import fcntl

    folder.mkdir(parents=True, exist_ok=True)
    _lock = open(folder / "running.lock", "w")
    try:
        fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    return False


def beep(freq: int) -> None:
    if sys.platform == "win32":
        import winsound

        winsound.Beep(freq, 60)
        return
    import numpy as np
    import sounddevice as sd

    rate = 44_100
    t = np.arange(int(rate * 0.06)) / rate
    fade = np.minimum(1, np.minimum(t, t[-1] - t) / 0.005)  # avoids a click at each end
    sd.play((0.2 * np.sin(2 * np.pi * freq * t) * fade).astype(np.float32), rate)


def qt_platform(cfg, env=None, platform: str = sys.platform) -> str | None:
    """What QT_QPA_PLATFORM should be set to before the app's windows are created, or None to leave it.

    On a Wayland desktop an app may not place its windows or keep one on top, so the
    status window cannot work. Windows shown through X11 compatibility (XWayland) can.
    """
    env = os.environ if env is None else env
    if platform != "linux" or env.get("QT_QPA_PLATFORM"):  # not Linux, or the user chose already
        return None
    wayland = env.get("XDG_SESSION_TYPE") == "wayland" or bool(env.get("WAYLAND_DISPLAY"))
    if not wayland or not env.get("DISPLAY"):  # nothing to work around, or no X11 compatibility here
        return None
    if cfg.linux_windows == "x11" or (cfg.linux_windows == "auto" and cfg.status_window):
        return "xcb;wayland"  # falls back to Wayland if the X11 plugin cannot load
    return None


def use_qt_platform(cfg) -> None:
    choice = qt_platform(cfg)
    if choice:
        os.environ["QT_QPA_PLATFORM"] = choice
