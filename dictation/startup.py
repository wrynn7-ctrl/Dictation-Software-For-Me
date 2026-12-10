"""'Start with Windows' via the current user's Run registry key (no admin needed)."""
from __future__ import annotations

import sys
from pathlib import Path

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "Dictation"
LAUNCHER = Path(__file__).resolve().parent.parent / "Dictation.pyw"


def command(executable: str = sys.executable, launcher: Path = LAUNCHER) -> str:
    """The command Windows runs at sign-in: the installed program, or (when run
    from source) windowless Python plus the launcher."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(executable)
    windowless = exe.with_name("pythonw.exe")
    if exe.name.lower() == "python.exe" and windowless.exists():
        exe = windowless
    return f'"{exe}" "{launcher}"'


def is_enabled() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, NAME)
        return True
    except FileNotFoundError:
        return False


def set_enabled(enabled: bool) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
