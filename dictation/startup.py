"""Starting at sign-in: the current user's Run registry key on Windows, an
autostart entry on Linux. Neither needs administrator rights."""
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


def _desktop_file() -> Path:
    import os

    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "autostart" / "dictation.desktop"


def linux_command(executable: str = sys.executable) -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    return f'"{executable}" -m dictation'


def is_enabled() -> bool:
    if sys.platform != "win32":
        return _desktop_file().exists()
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, NAME)
        return True
    except FileNotFoundError:
        return False


def set_enabled(enabled: bool) -> None:
    if sys.platform != "win32":
        path = _desktop_file()
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                "[Desktop Entry]\nType=Application\nName=Dictation\n"
                f"Exec={linux_command()}\nPath={LAUNCHER.parent}\nX-GNOME-Autostart-enabled=true\n",
                encoding="utf-8")
        else:
            path.unlink(missing_ok=True)
        return
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
