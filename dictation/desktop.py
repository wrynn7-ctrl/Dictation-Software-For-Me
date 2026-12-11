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
