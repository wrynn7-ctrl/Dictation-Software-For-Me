"""GNOME's official routes for controlling the keyboard on Wayland.

Two "portals" on the session's D-Bus:

* RemoteDesktop: lets this app press keys, after you approve it once. Text is
  sent as characters rather than key positions, so the keyboard layout does
  not matter.
* GlobalShortcuts: lets this app register its hotkey with the desktop, which
  then hides the hotkey from other programs. Needs a recent GNOME.

Neither needs membership of the `input` group.
"""
from __future__ import annotations

import secrets
import threading
import time
from pathlib import Path
from typing import Callable

DESKTOP = "org.freedesktop.portal.Desktop"
OBJECT = "/org/freedesktop/portal/desktop"
APP_ID = "com.dictation.Dictation"  # must match the name of the .desktop file
KEYBOARD = 1
PERSIST = 2  # remember the approval until it is revoked


class PortalError(OSError):
    pass


def _jeepney():
    try:
        import jeepney
        import jeepney.io.blocking as blocking
    except ImportError:
        raise PortalError("The 'jeepney' package is missing. Run linux/setup.sh again.") from None
    return jeepney, blocking


class _Portal:
    """One connection to the desktop portal, with the request/response dance."""

    def __init__(self, interface: str, bus: str = "SESSION", timeout: float = 5.0):
        self.j, blocking = _jeepney()
        try:
            self.conn = blocking.open_dbus_connection(bus=bus)
        except Exception as exc:
            raise PortalError(f"Could not connect to the desktop session: {exc}") from None
        self.timeout = timeout
        self.address = self.j.DBusAddress(OBJECT, bus_name=DESKTOP, interface=f"org.freedesktop.portal.{interface}")
        self._sender = self.conn.unique_name[1:].replace(".", "_")
        self._register()

    def _register(self) -> None:
        """Tell the portal which app this is; some features refuse anonymous programs.
        Older desktops do not have this call, which is fine."""
        registry = self.j.DBusAddress(OBJECT, bus_name=DESKTOP, interface="org.freedesktop.host.portal.Registry")
        try:
            self.conn.send_and_get_reply(
                self.j.new_method_call(registry, "Register", "sa{sv}", (APP_ID, {})), timeout=self.timeout)
        except Exception:
            pass

    def call(self, member: str, signature: str, body: tuple):
        reply = self.conn.send_and_get_reply(
            self.j.new_method_call(self.address, member, signature, body), timeout=self.timeout)
        if reply.header.message_type == self.j.MessageType.error:
            detail = reply.body[0] if reply.body else reply.header.fields.get(self.j.HeaderFields.error_name, "")
            raise PortalError(str(detail))
        return reply.body

    def request(self, member: str, signature: str, build: Callable[[str], tuple], wait: float) -> dict:
        """Make a portal request and wait for its Response signal (the user may be answering a prompt)."""
        token = "dictation_" + secrets.token_hex(6)
        path = f"{OBJECT}/request/{self._sender}/{token}"
        rule = self.j.MatchRule(type="signal", interface="org.freedesktop.portal.Request", member="Response", path=path)
        self.conn.send_and_get_reply(self.j.message_bus.AddMatch(rule), timeout=self.timeout)
        with self.conn.filter(rule) as queue:
            self.call(member, signature, build(token))
            try:
                signal = self.conn.recv_until_filtered(queue, timeout=wait)
            except TimeoutError:
                raise PortalError("The desktop did not answer in time (was the permission prompt left open?).") from None
        code, results = signal.body
        if code != 0:
            raise PortalError("The request was declined." if code == 1 else "The desktop ended the request.")
        return {key: value[1] for key, value in results.items()}

    def version(self) -> int:
        props = self.j.DBusAddress(OBJECT, bus_name=DESKTOP, interface="org.freedesktop.DBus.Properties")
        reply = self.conn.send_and_get_reply(
            self.j.new_method_call(props, "Get", "ss", (self.address.interface, "version")), timeout=self.timeout)
        if reply.header.message_type == self.j.MessageType.error:
            return 0
        return int(reply.body[0][1])

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass


def available(interface: str, bus: str = "SESSION") -> int:
    """The version of a portal interface on this desktop; 0 if it is not offered."""
    try:
        portal = _Portal(interface, bus, timeout=3)
    except PortalError:
        return 0
    try:
        return portal.version()
    except Exception:
        return 0
    finally:
        portal.close()


def keysym(ch: str) -> int:
    """The X keysym for a character: Latin-1 maps directly, the rest by Unicode rule."""
    code = ord(ch)
    return code if 0x20 <= code <= 0x7E or 0xA0 <= code <= 0xFF else 0x01000000 + code


class RemoteKeyboard:
    """Presses keys through the RemoteDesktop portal. The first use shows GNOME's
    permission prompt; the approval is remembered in `token_file`."""

    def __init__(self, token_file: Path | None = None, bus: str = "SESSION", prompt_wait: float = 120.0):
        self._token_file, self._bus, self._prompt_wait = token_file, bus, prompt_wait
        self._portal: _Portal | None = None
        self._session = ""
        self._lock = threading.Lock()

    def _start(self) -> None:
        portal = _Portal("RemoteDesktop", self._bus)
        try:
            session = portal.request(
                "CreateSession", "a{sv}",
                lambda t: ({"handle_token": ("s", t), "session_handle_token": ("s", "dictation_" + secrets.token_hex(6))},),
                wait=10)["session_handle"]
            options = {"types": ("u", KEYBOARD), "persist_mode": ("u", PERSIST)}
            saved = self._token_file.read_text().strip() if self._token_file and self._token_file.exists() else ""
            if saved:
                options["restore_token"] = ("s", saved)
            portal.request("SelectDevices", "oa{sv}", lambda t: (session, {**options, "handle_token": ("s", t)}), wait=10)
            started = portal.request("Start", "osa{sv}", lambda t: (session, "", {"handle_token": ("s", t)}),
                                     wait=self._prompt_wait)
        except BaseException:
            portal.close()
            raise
        if not started.get("devices", KEYBOARD) & KEYBOARD:
            portal.close()
            raise PortalError("The desktop did not allow keyboard control.")
        if self._token_file and started.get("restore_token"):
            self._token_file.parent.mkdir(parents=True, exist_ok=True)
            self._token_file.write_text(started["restore_token"])
        self._portal, self._session = portal, session

    def _notify(self, calls: list[tuple[str, int, int]], gap: float) -> None:
        for kind, value, state in calls:
            member = "NotifyKeyboardKeysym" if kind == "sym" else "NotifyKeyboardKeycode"
            self._portal.call(member, "oa{sv}iu", (self._session, {}, value, state))
            if gap:
                time.sleep(gap)

    def send(self, calls: list[tuple[str, int, int]], gap: float = 0.001) -> None:
        """`calls` are ("sym" | "code", keysym or key code, 1 = down / 0 = up)."""
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._portal is None:
                        self._start()
                    self._notify(calls, gap)
                    return
                except PortalError:
                    raise
                except Exception as exc:  # the session was closed (for example from GNOME's indicator)
                    self.close()
                    if attempt == 2:
                        raise PortalError(f"Lost the connection to the desktop: {exc}") from None

    def close(self) -> None:
        if self._portal is not None:
            self._portal.close()
        self._portal, self._session = None, ""


# Names the desktop understands for the keys a hotkey can use.
_TRIGGER_KEYS = {
    0x20: "space", 0x0D: "Return", 0x09: "Tab", 0x1B: "Escape", 0x08: "BackSpace", 0x2D: "Insert", 0x2E: "Delete",
    0x24: "Home", 0x23: "End", 0x21: "Page_Up", 0x22: "Page_Down", 0x13: "Pause", 0x91: "Scroll_Lock",
    0x14: "Caps_Lock", 0xC0: "grave", 0xDC: "backslash", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down",
    0x2C: "Print",
}


def trigger(combo: str) -> str:
    """'ctrl+shift+space' in the desktop's notation: 'CTRL+SHIFT+space'."""
    from .hotkey import parse

    mods, vk = parse(combo)
    if 0x70 <= vk <= 0x87:
        key = f"F{vk - 0x6F}"
    else:
        key = _TRIGGER_KEYS.get(vk) or chr(vk).lower()
    names = {"ctrl": "CTRL", "shift": "SHIFT", "alt": "ALT", "win": "LOGO"}
    return "+".join([names[m] for m in ("ctrl", "shift", "alt", "win") if m in mods] + [key])


class ShortcutListener:
    """The hotkey, registered with the desktop through the GlobalShortcuts portal."""

    def __init__(self, combo: str, mode: str, on_action: Callable[[str], None], bus: str = "SESSION",
                 prompt_wait: float = 120.0):
        from .hotkey import START, STOP

        self._mode, self._on_action, self._active = mode, on_action, False
        self._start, self._stop_action = START, STOP
        self._portal = _Portal("GlobalShortcuts", bus)
        try:
            if not self._portal.version():
                raise PortalError("This desktop does not offer shortcut registration (it needs a recent GNOME). "
                                  "Choose another hotkey method in Settings > Troubleshooting.")
            self._session = self._portal.request(
                "CreateSession", "a{sv}",
                lambda t: ({"handle_token": ("s", t), "session_handle_token": ("s", "dictation_" + secrets.token_hex(6))},),
                wait=10)["session_handle"]
            shortcut = ("dictate", {"description": ("s", "Start or stop dictation"),
                                    "preferred_trigger": ("s", trigger(combo))})
            j = self._portal.j
            for member in ("Activated", "Deactivated"):
                rule = j.MatchRule(type="signal", interface="org.freedesktop.portal.GlobalShortcuts", member=member)
                self._portal.conn.send_and_get_reply(j.message_bus.AddMatch(rule), timeout=5)
            self._portal.request("BindShortcuts", "oa(sa{sv})sa{sv}",
                                 lambda t: (self._session, [shortcut], "", {"handle_token": ("s", t)}), wait=prompt_wait)
        except BaseException:
            self._portal.close()
            raise
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stopping.set()

    def handle(self, member: str) -> None:
        if self._mode == "hold":
            self._on_action(self._start if member == "Activated" else self._stop_action)
        elif member == "Activated":  # toggle and continuous: each press flips
            self._active = not self._active
            self._on_action(self._start if self._active else self._stop_action)

    def _run(self) -> None:
        fields = self._portal.j.HeaderFields
        try:
            while not self._stopping.is_set():
                try:
                    message = self._portal.conn.receive(timeout=0.25)
                except TimeoutError:
                    continue
                except Exception:
                    return  # the desktop session went away
                member = message.header.fields.get(fields.member)
                if member in ("Activated", "Deactivated") and message.body and message.body[0] == self._session:
                    self.handle(member)
        finally:
            self._portal.close()
