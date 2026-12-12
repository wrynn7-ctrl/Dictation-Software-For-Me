"""Checks for the Troubleshooting tab: what works on this computer and what to do about what does not."""
from __future__ import annotations

import os
import shutil
import sys

OK, WARN, FAIL, INFO = "ok", "warn", "fail", "info"
Result = tuple[str, str, str]  # (status, what was checked, finding or advice)


def _microphone() -> Result:
    try:
        from .audio import list_microphones

        names = list_microphones()
    except Exception as exc:
        return FAIL, "Microphone", f"The sound system could not be read: {exc}"
    if not names:
        return FAIL, "Microphone", "No microphone was found. Plug one in or check the system's sound settings."
    return OK, "Microphone", f"{len(names)} found"


def _speech(cfg) -> Result:
    from . import edition

    if cfg.server_enabled and edition.NETWORKED:
        from . import remote

        try:
            client = remote.Client.from_config(cfg, timeout=8)
            try:
                info = client.ping()
            finally:
                client.close()
        except remote.ServerError as exc:
            return FAIL, "Dictation server", str(exc)
        slow = " (on its CPU, which is slow)" if info.get("runs_on") == "cpu" else ""
        return OK, "Dictation server", f"Reached {cfg.server_url} as {info.get('user')}{slow}"
    name = cfg.model if cfg.engine == "whisper" else cfg.engine
    return INFO, "Speech model", f"{name} on this computer ({'NVIDIA GPU' if cfg.device == 'cuda' else 'CPU'})"


def _hardware(cfg, detect=None) -> Result:
    from . import edition, hardware

    if cfg.server_enabled and edition.NETWORKED and not cfg.server_fallback:
        return INFO, "Hardware", "Not checked: speech goes to the dictation server."
    try:
        found = (detect or hardware.detect)()
    except Exception as exc:
        return WARN, "Hardware", f"Could not be read: {exc}"
    advice = hardware.recommend(found, cfg.language)
    card = found.nvidia[0][0] if found.nvidia else "no NVIDIA card"
    summary = f"{card}, {found.cores} processor cores"
    if hardware.suits(cfg, advice):
        return OK, "Hardware", f"{summary}. The speech settings suit it."
    where = "the NVIDIA card" if advice.device == "cuda" else "the processor"
    return WARN, "Hardware", (f"{summary}. {hardware.ENGINE_NAMES[advice.engine]} on {where} would suit it better: "
                              "see \"Detect this computer's hardware\" on the Advanced tab.")


def _status_window(cfg, platform_name: str | None = None) -> Result:
    if platform_name is None:
        try:
            from PySide6.QtGui import QGuiApplication

            platform_name = QGuiApplication.platformName()
        except Exception:
            platform_name = ""
    if not platform_name.startswith("wayland"):
        return OK, "Status window", "Can stay on top and where you put it"
    if cfg.linux_windows == "wayland":
        return WARN, "Status window", ("Cannot stay on top or keep its place while Dictation's windows use Wayland. "
                                       "Choose Automatic or X11 compatibility above, save, and restart Dictation.")
    if not os.environ.get("DISPLAY"):
        return WARN, "Status window", "This desktop has no X11 compatibility (XWayland), so it cannot stay on top."
    return WARN, "Status window", ("Exit and start Dictation again; it will then use X11 compatibility. If this "
                                   "message is still here afterwards, run linux/setup.sh again to install what that needs.")


def _linux(cfg) -> list[Result]:
    import grp

    from . import linux_input

    results: list[Result] = []
    session = os.environ.get("XDG_SESSION_TYPE", "unknown")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "unknown")
    results.append((INFO, "Desktop", f"{desktop}, {session} session"))

    try:
        in_group = "input" in {grp.getgrgid(g).gr_name for g in os.getgroups()}
    except (KeyError, OSError):
        in_group = False
    hint = linux_input.SETUP_HINT if not in_group else "You are in the 'input' group; if this still fails, log out and back in."
    try:
        readable = [p for p in linux_input.keyboards(open("/proc/bus/input/devices").read()) if os.access(p, os.R_OK)]
    except OSError:
        readable = []
    needed = cfg.linux_hotkey == "devices"
    results.append((OK, "Hotkey: keyboard devices", f"{len(readable)} keyboard(s) readable") if readable else
                   (FAIL if needed else INFO, "Hotkey: keyboard devices", f"No keyboard can be read. {hint}"))
    can_uinput = os.access("/dev/uinput", os.W_OK)
    needed = cfg.linux_keys == "uinput"
    results.append((OK, "Keys: virtual keyboard", "Available") if can_uinput else
                   (FAIL if needed else INFO, "Keys: virtual keyboard", f"/dev/uinput cannot be opened. {hint}"))

    try:
        from . import linux_portal

        remote_desktop = linux_portal.available("RemoteDesktop")
        shortcuts = linux_portal.available("GlobalShortcuts")
        missing = ""
    except Exception as exc:  # jeepney missing, no session bus…
        remote_desktop = shortcuts = 0
        missing = f" ({exc})"
    needed = cfg.linux_keys == "portal"
    results.append((OK, "Keys: GNOME permission", f"Offered by this desktop (version {remote_desktop})")
                   if remote_desktop else
                   (FAIL if needed else INFO, "Keys: GNOME permission", f"Not offered by this desktop{missing}"))
    needed = cfg.linux_hotkey == "portal"
    results.append((OK, "Hotkey: GNOME shortcut", f"Offered by this desktop (version {shortcuts})") if shortcuts else
                   (FAIL if needed else INFO, "Hotkey: GNOME shortcut",
                    f"Not offered by this desktop; it needs a recent GNOME{missing}"))

    xdotool = shutil.which("xdotool")
    needed = cfg.linux_keys == "xdotool"
    if xdotool and session == "x11":
        results.append((OK, "Keys: xdotool", "Installed, and this is an X11 session"))
    elif xdotool:
        results.append((FAIL if needed else INFO, "Keys: xdotool",
                        "Installed, but it only works in an X11 session and this is not one"))
    else:
        results.append((FAIL if needed else INFO, "Keys: xdotool", "Not installed (sudo apt install xdotool)"))

    needed = cfg.linux_hotkey == "x11"
    if session == "x11":
        try:
            import Xlib  # noqa: F401

            results.append((OK, "Hotkey: X11 shortcut", "Available (this is an X11 session)"))
        except ImportError:
            results.append((FAIL if needed else INFO, "Hotkey: X11 shortcut",
                            "Needs the python-xlib package. Run linux/setup.sh again."))
    else:
        results.append((FAIL if needed else INFO, "Hotkey: X11 shortcut", "Only works in an X11 session"))
    if session == "x11" and (cfg.linux_keys, cfg.linux_hotkey) == ("uinput", "devices"):
        results.append((INFO, "Suggestion", "This is an X11 session: \"xdotool\" for keys and \"X11 shortcut\" for "
                        "the hotkey type any character, hide the hotkey from other programs and need no 'input' group."))

    if cfg.status_window:
        results.append(_status_window(cfg))

    tool = "wl-copy" if os.environ.get("WAYLAND_DISPLAY") else "xclip"
    package = "wl-clipboard" if tool == "wl-copy" else "xclip"
    needed = cfg.linux_text != "keys"
    results.append((OK, "Pasting", f"{tool} is installed") if shutil.which(tool) else
                   (FAIL if needed else INFO, "Pasting", f"Needs {package} (sudo apt install {package})"))
    return results


def run(cfg) -> list[Result]:
    results = [_microphone(), _speech(cfg), _hardware(cfg)]
    if sys.platform == "linux":
        results += _linux(cfg)
    return results


def as_text(results: list[Result]) -> str:
    marks = {OK: "OK  ", WARN: "WARN", FAIL: "FAIL", INFO: "    "}
    return "\n".join(f"{marks[status]}  {title}: {detail}" for status, title, detail in results)
