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


def on_other_drive(path: str, system_drive: str | None = None) -> bool:
    """True when a Windows path is on a different drive from Windows itself. Such a drive may
    still be locked (BitLocker) at sign-in, so the program on it cannot be started straight away."""
    import os
    from pathlib import PureWindowsPath

    system_drive = system_drive or os.environ.get("SystemDrive", "C:")
    drive = PureWindowsPath(path).drive
    return bool(drive) and drive.lower() != system_drive.lower()


WAIT_HOURS = 12


def wait_script(exe: str, launcher: str, folder: str) -> str:
    """A PowerShell script that waits until the program's drive is unlocked, then starts it."""
    def quoted(text: str) -> str:
        return "'" + str(text).replace("'", "''") + "'"

    return (
        "# Written by Dictation. Starts the app once its drive is unlocked.\n"
        f"$exe = {quoted(exe)}\n$script = {quoted(launcher)}\n$folder = {quoted(folder)}\n"
        f"$giveUp = (Get-Date).AddHours({WAIT_HOURS})\n"
        "while (-not ((Test-Path -LiteralPath $exe) -and (Test-Path -LiteralPath $script))) {\n"
        "    if ((Get-Date) -gt $giveUp) { exit }\n"
        "    Start-Sleep -Seconds 5\n"
        "}\n"
        "Start-Process -FilePath $exe -ArgumentList ('\"' + $script + '\"') -WorkingDirectory $folder\n"
    )


def wait_script_path() -> Path:
    import os

    return Path(os.environ.get("APPDATA") or Path.home()) / "Dictation" / "start-when-unlocked.ps1"


def waiting_command(script: Path) -> str:
    return f'powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "{script}"'


def windows_command() -> str:
    """What goes in the Run key. A copy run from a drive other than the Windows one gets a small
    waiting script on the Windows drive, so it still starts when that drive is unlocked later."""
    if getattr(sys, "frozen", False):
        exe, launcher = sys.executable, None
    else:
        exe, launcher = command().strip('"').split('" "')
    if launcher is None or not on_other_drive(exe):
        return command()
    path = wait_script_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(wait_script(exe, launcher, str(Path(launcher).parent)), encoding="utf-8-sig")
    return waiting_command(path)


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
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, windows_command())
        else:
            try:
                winreg.DeleteValue(key, NAME)
            except FileNotFoundError:
                pass
            wait_script_path().unlink(missing_ok=True)
