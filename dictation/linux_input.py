"""Linux: the global hotkey and typing into the active window.

Wayland (the default on Ubuntu) does not let one program watch the keyboard
or type into another, so both are done one level down, through the kernel's
input layer: keyboards are read from /dev/input, and text is typed by a
virtual keyboard created through /dev/uinput. That works on Wayland and X11
alike, and needs the permissions that linux/setup.sh grants.

Typing assumes a US keyboard layout for ordinary characters. Anything else
(accented letters, curly quotes, dashes) is entered with the desktop's
Ctrl+Shift+U Unicode method.
"""
from __future__ import annotations

import os
import struct
import threading
import time
from typing import Callable

from .hotkey import HotkeyState, parse

EV_SYN, EV_KEY = 0, 1
_EVENT = struct.Struct("llHHi")  # struct input_event on 64-bit Linux
DEVICE_NAME = "Dictation virtual keyboard"
SETUP_HINT = "Run linux/setup.sh once, then log out and back in."

# Key codes from linux/input-event-codes.h, as laid out on a US keyboard.
_ROWS = (("1234567890-=", 2), ("qwertyuiop[]", 16), ("asdfghjkl;'`", 30), ("\\zxcvbnm,./", 43))
PLAIN = {ch: start + i for row, start in _ROWS for i, ch in enumerate(row)}
PLAIN[" "] = 57
SHIFTED = {s: PLAIN[p] for s, p in zip('!@#$%^&*()_+{}:"~|<>?', "1234567890-=[];'`\\,./")}
SHIFTED.update({ch.upper(): code for ch, code in PLAIN.items() if ch.isalpha()})
ENTER, BACKSPACE, TAB, SPACE = 28, 14, 15, 57
LEFT_CTRL, LEFT_SHIFT, LEFT_ALT, LEFT_META = 29, 42, 56, 125
MODIFIER_CODES = {"ctrl": (29, 97), "shift": (42, 54), "alt": (56, 100), "win": (125, 126)}
_ALL_MODIFIERS = {code for codes in MODIFIER_CODES.values() for code in codes}

# Windows virtual-key code (what hotkey.parse speaks) -> Linux key code.
VK_TO_CODE = {ord(ch.upper()): code for ch, code in PLAIN.items() if ch.isalnum()}
VK_TO_CODE.update({
    0x20: 57, 0x0D: 28, 0x09: 15, 0x1B: 1, 0x08: 14, 0x2D: 110, 0x2E: 111, 0x24: 102, 0x23: 107,
    0x21: 104, 0x22: 109, 0x13: 119, 0x91: 70, 0x14: 58, 0xC0: 41, 0xDC: 43,
    0x25: 105, 0x26: 103, 0x27: 106, 0x28: 108, 0x2C: 99,
})
VK_TO_CODE.update({0x70 + i: code for i, code in enumerate([*range(59, 69), 87, 88, *range(183, 195)])})  # F1-F24
CODE_TO_VK = {code: vk for vk, code in VK_TO_CODE.items()}
CODE_TO_VK.update({29: 0xA2, 97: 0xA3, 42: 0xA0, 54: 0xA1, 56: 0xA4, 100: 0xA5, 125: 0x5B, 126: 0x5C})

_held_modifiers: set[int] = set()  # physical modifier keys down now, kept current by the listener


# -- what to press ----------------------------------------------------------------------
def _tap(code: int) -> list[tuple[int, int]]:
    return [(code, 1), (code, 0)]


def key_events(text: str) -> list[tuple[int, int]]:
    """(key code, 1 = down / 0 = up) pairs that type `text` on a US layout."""
    events: list[tuple[int, int]] = []
    for ch in text.replace("\r\n", "\n"):
        if ch in PLAIN:
            events += _tap(PLAIN[ch])
        elif ch in SHIFTED:
            events += [(LEFT_SHIFT, 1), *_tap(SHIFTED[ch]), (LEFT_SHIFT, 0)]
        elif ch in "\n\b\t":
            events += _tap({"\n": ENTER, "\b": BACKSPACE, "\t": TAB}[ch])
        else:  # Ctrl+Shift+U, the character's number in hex, then Space to confirm
            events += [(LEFT_CTRL, 1), (LEFT_SHIFT, 1), *_tap(PLAIN["u"]), (LEFT_SHIFT, 0), (LEFT_CTRL, 0)]
            for digit in f"{ord(ch):x}":
                events += _tap(PLAIN[digit])
            events += _tap(SPACE)
    return events


def combo_events(combo: str) -> list[tuple[int, int]]:
    """Key events for a combination such as 'ctrl+s': modifiers down, key, modifiers up."""
    mods, vk = parse(combo)
    if vk not in VK_TO_CODE:
        raise ValueError(f"The key in \"{combo}\" is not available on Linux.")
    held = [MODIFIER_CODES[m][0] for m in ("ctrl", "shift", "alt", "win") if m in mods]
    return [(c, 1) for c in held] + _tap(VK_TO_CODE[vk]) + [(c, 0) for c in reversed(held)]


# -- the virtual keyboard ---------------------------------------------------------------
class VirtualKeyboard:
    """A keyboard made through /dev/uinput. Created once and kept, because the
    desktop needs a moment to notice a new keyboard before it accepts its keys."""

    UI_SET_EVBIT, UI_SET_KEYBIT, UI_DEV_SETUP, UI_DEV_CREATE = 0x40045564, 0x40045565, 0x405C5503, 0x5501

    def __init__(self, path: str = "/dev/uinput", settle: float = 0.6):
        import fcntl

        try:
            self._fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            raise OSError(f"Cannot create a virtual keyboard ({exc.strerror}). {SETUP_HINT}") from None
        fcntl.ioctl(self._fd, self.UI_SET_EVBIT, EV_KEY)
        for code in sorted({*PLAIN.values(), *VK_TO_CODE.values(), *_ALL_MODIFIERS}):
            fcntl.ioctl(self._fd, self.UI_SET_KEYBIT, code)
        setup = struct.pack("HHHH80sI", 0x06, 0x1D1C, 0x0001, 1, DEVICE_NAME.encode(), 0)  # BUS_VIRTUAL
        fcntl.ioctl(self._fd, self.UI_DEV_SETUP, setup)
        fcntl.ioctl(self._fd, self.UI_DEV_CREATE)
        time.sleep(settle)

    def send(self, events: list[tuple[int, int]], gap: float = 0.001) -> None:
        for code, value in events:
            os.write(self._fd, _EVENT.pack(0, 0, EV_KEY, code, value) + _EVENT.pack(0, 0, EV_SYN, 0, 0))
            time.sleep(gap)  # some programs drop keys that arrive faster than a person could type


# -- settings (Settings > Troubleshooting) ---------------------------------------------
KEY_METHODS = ("uinput", "portal", "xdotool")
TEXT_METHODS = ("keys", "keys+paste", "paste")
PASTE_KEYS = ("ctrl+v", "ctrl+shift+v", "shift+insert")
HOTKEY_METHODS = ("devices", "x11", "portal", "command")


class Settings:
    keys = "uinput"  # how keys are pressed
    text = "keys"  # how text is entered: key by key, or pasted
    paste_keys = "ctrl+v"
    hotkey = "devices"
    token_file = None  # where GNOME's remembered approval is kept


settings = Settings()
_senders: dict[str, object] = {}
_lock = threading.Lock()


def configure(cfg, folder=None) -> None:
    """Take the Linux input choices from the app's settings."""
    from pathlib import Path

    from .config import default_path

    settings.keys, settings.text = cfg.linux_keys, cfg.linux_text
    settings.paste_keys, settings.hotkey = cfg.linux_paste_keys, cfg.linux_hotkey
    settings.token_file = Path(folder or default_path().parent) / "portal.token"


# -- ways of pressing keys --------------------------------------------------------------
class UinputSender:
    """The virtual keyboard: ordinary US-layout characters only."""

    def __init__(self):
        self._keyboard = VirtualKeyboard()

    @staticmethod
    def can_type(ch: str) -> bool:
        return ch in PLAIN or ch in SHIFTED or ch in "\n\b\t"

    def type(self, text: str) -> None:
        self._keyboard.send(key_events(text))

    def combo(self, combo: str) -> None:
        self._keyboard.send(combo_events(combo))


class PortalSender:
    """GNOME's remote-control permission: characters are sent by name, so the
    layout does not matter, but only characters the current layout has can be typed."""

    def __init__(self, keyboard=None):
        from .linux_portal import RemoteKeyboard

        self._keyboard = keyboard or RemoteKeyboard(settings.token_file)

    @staticmethod
    def can_type(ch: str) -> bool:
        return ch in "\n\b\t" or 0x20 <= ord(ch) <= 0x7E

    def type(self, text: str) -> None:
        from .linux_portal import keysym

        calls = []
        for ch in text:
            if ch in "\n\b\t":
                code = {"\n": ENTER, "\b": BACKSPACE, "\t": TAB}[ch]
                calls += [("code", code, 1), ("code", code, 0)]
            else:
                calls += [("sym", keysym(ch), 1), ("sym", keysym(ch), 0)]
        self._keyboard.send(calls)

    def combo(self, combo: str) -> None:
        self._keyboard.send([("code", code, value) for code, value in combo_events(combo)])


_XDOTOOL_KEYS = {
    0x20: "space", 0x0D: "Return", 0x09: "Tab", 0x1B: "Escape", 0x08: "BackSpace", 0x2D: "Insert", 0x2E: "Delete",
    0x24: "Home", 0x23: "End", 0x21: "Prior", 0x22: "Next", 0x13: "Pause", 0x91: "Scroll_Lock", 0x14: "Caps_Lock",
    0xC0: "grave", 0xDC: "backslash", 0x25: "Left", 0x26: "Up", 0x27: "Right", 0x28: "Down", 0x2C: "Print",
}


def x_key_name(vk: int) -> str:
    """The X11 name of a key, as xdotool and the X server know it."""
    return f"F{vk - 0x6F}" if 0x70 <= vk <= 0x87 else _XDOTOOL_KEYS.get(vk) or chr(vk).lower()


def xdotool_combo(combo: str) -> str:
    mods, vk = parse(combo)
    key = x_key_name(vk)
    names = {"ctrl": "ctrl", "shift": "shift", "alt": "alt", "win": "super"}
    return "+".join([names[m] for m in ("ctrl", "shift", "alt", "win") if m in mods] + [key])


class XdotoolSender:
    """The xdotool program. Works only in an X11 session, where it can type anything."""

    def __init__(self, run=None):
        import shutil
        import subprocess

        if run is None and not shutil.which("xdotool"):
            raise OSError("xdotool is not installed. Install it with: sudo apt install xdotool")
        self._run = run or (lambda args: subprocess.run(["xdotool", *args], check=True, timeout=20))

    @staticmethod
    def can_type(ch: str) -> bool:
        return True

    def type(self, text: str) -> None:
        import re

        for chunk in re.findall(r"[\b\n\t]|[^\b\n\t]+", text):
            if chunk in ("\b", "\n", "\t"):
                self._run(["key", "--clearmodifiers", {"\b": "BackSpace", "\n": "Return", "\t": "Tab"}[chunk]])
            else:
                self._run(["type", "--clearmodifiers", "--delay", "1", "--", chunk])

    def combo(self, combo: str) -> None:
        self._run(["key", "--clearmodifiers", xdotool_combo(combo)])


def _sender():
    method = settings.keys
    if method not in _senders:
        _senders[method] = {"uinput": UinputSender, "portal": PortalSender, "xdotool": XdotoolSender}[method]()
    return _senders[method]


def reset() -> None:
    """Forget open keyboards, so a changed setting or a fixed permission is picked up."""
    _senders.clear()


# -- the clipboard ----------------------------------------------------------------------
def _clipboard(action: str) -> list[str]:
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    if action == "read":
        return ["wl-paste", "--no-newline"] if wayland else ["xclip", "-selection", "clipboard", "-out"]
    if action == "primary":
        return ["wl-copy", "--primary"] if wayland else ["xclip", "-selection", "primary", "-in"]
    return ["wl-copy"] if wayland else ["xclip", "-selection", "clipboard", "-in"]


def _run_clipboard(action: str, text: str | None = None) -> str | None:
    import subprocess

    command = _clipboard(action)
    try:
        if text is None:
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=1)
            return done.stdout.decode("utf-8") if done.returncode == 0 else None
        subprocess.run(command, input=text.encode("utf-8"), stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=2, check=True)
    except FileNotFoundError:
        package = "wl-clipboard" if command[0].startswith("wl-") else "xclip"
        raise OSError(f"Pasting needs the {package} package: sudo apt install {package}") from None
    except (subprocess.SubprocessError, UnicodeDecodeError):
        if text is not None:
            raise OSError("Could not put the text on the clipboard.") from None
    return None


class _Paster:
    """Pastes pieces of text, then puts back what was on the clipboard (if it was text)."""

    def __init__(self, sender, clipboard=_run_clipboard, sleep=time.sleep):
        self._sender, self._clipboard, self._sleep = sender, clipboard, sleep
        self._before, self._used = None, False

    def paste(self, text: str) -> None:
        if not self._used:
            self._before, self._used = self._clipboard("read"), True
        self._clipboard("copy", text)
        if settings.paste_keys == "shift+insert":  # terminals paste the other ("primary") clipboard with it
            self._clipboard("primary", text)
        self._sleep(0.08)  # let the desktop notice the new clipboard contents
        self._sender.combo(settings.paste_keys)
        self._sleep(0.15)  # let the program read it before it changes again

    def finish(self) -> None:
        if self._used and self._before is not None:
            self._sleep(0.2)
            try:
                self._clipboard("copy", self._before)
            except OSError:
                pass


def plan(text: str, can_type, method: str) -> list[tuple[str, str]]:
    """Split text into ("type", …), ("paste", …) and ("unicode", ch) pieces for the chosen method."""
    pieces: list[tuple[str, str]] = []

    def add(kind: str, chunk: str) -> None:
        if pieces and pieces[-1][0] == kind and kind != "unicode":
            pieces[-1] = (kind, pieces[-1][1] + chunk)
        else:
            pieces.append((kind, chunk))

    for ch in text.replace("\r\n", "\n"):
        if ch in "\n\b\t":
            add("type", ch)  # Enter, Backspace and Tab are always real key presses
        elif method == "paste":
            add("paste", ch)
        elif can_type(ch):
            add("type", ch)
        else:
            add("paste" if method == "keys+paste" else "unicode", ch)
    return pieces


def _wait_for_modifiers() -> None:
    deadline = time.monotonic() + 1.0
    while _held_modifiers and time.monotonic() < deadline:
        time.sleep(0.01)  # typing while Ctrl/Alt is still held would trigger shortcuts instead


def type_text(text: str) -> None:
    if not text:
        return
    _wait_for_modifiers()
    with _lock:
        sender = _sender()
        paster = _Paster(sender)
        try:
            for kind, chunk in plan(text, sender.can_type, settings.text):
                if kind == "type":
                    sender.type(chunk)
                elif kind == "paste":
                    paster.paste(chunk)
                else:  # Ctrl+Shift+U, the character's number in hex, then Space to confirm
                    sender.combo("ctrl+shift+u")
                    sender.type(f"{ord(chunk):x} ")
        finally:
            paster.finish()


def press_keys(combo: str) -> None:
    _wait_for_modifiers()
    with _lock:
        _sender().combo(combo)


# -- the global hotkey ------------------------------------------------------------------
def keyboards(listing: str) -> list[str]:
    """Event device paths of real keyboards, from the text of /proc/bus/input/devices."""
    found = []
    for block in listing.strip().split("\n\n"):
        name = handlers = ""
        keys = 0
        for line in block.splitlines():
            if line.startswith("N: Name="):
                name = line[8:].strip('"')
            elif line.startswith("H: Handlers="):
                handlers = line[12:]
            elif line.startswith("B: KEY="):
                keys = int("".join(word.rjust(16, "0") for word in line[7:].split()), 16)
        events = [h for h in handlers.split() if h.startswith("event")]
        if name != DEVICE_NAME and "kbd" in handlers.split() and keys >> PLAIN["a"] & 1 and events:
            found.append(f"/dev/input/{events[0]}")
    return found


class Listener:
    """Watches every keyboard for the hotkey. Keyboards plugged in later are picked up."""

    def __init__(self, combo: str, mode: str, on_action: Callable[[str], None],
                 find=lambda: keyboards(open("/proc/bus/input/devices").read()), rescan: float = 3.0):
        parse(combo)
        self._state, self._on_action = HotkeyState(combo, mode), on_action
        self._find, self._rescan = find, rescan
        self._open: dict[str, int] = {}
        self._stop = threading.Event()
        self._scan()
        if not self._open:
            raise OSError(f"Cannot read any keyboard, so the hotkey would not work. {SETUP_HINT}")
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _scan(self) -> None:
        for path in self._find():
            if path not in self._open:
                try:
                    self._open[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
                except OSError:
                    pass  # no permission, or unplugged between listing and opening

    def feed(self, code: int, value: int) -> None:
        """One key event: value 1 = pressed, 0 = released, 2 = auto-repeat."""
        if code in _ALL_MODIFIERS:
            (_held_modifiers.discard if value == 0 else _held_modifiers.add)(code)
        vk = CODE_TO_VK.get(code)
        if vk is not None:
            action, _ = self._state.on_event(vk, value != 0)
            if action:
                self._on_action(action)

    def _run(self) -> None:
        import select

        next_scan = time.monotonic() + self._rescan
        try:
            while not self._stop.is_set():
                ready, _, _ = select.select(list(self._open.values()), [], [], 0.25)
                for fd in ready:
                    try:
                        data = os.read(fd, _EVENT.size * 64)
                    except BlockingIOError:
                        continue
                    except OSError:  # keyboard unplugged
                        os.close(fd)
                        self._open = {p: f for p, f in self._open.items() if f != fd}
                        continue
                    for offset in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
                        _, _, kind, code, value = _EVENT.unpack_from(data, offset)
                        if kind == EV_KEY:
                            self.feed(code, value)
                if time.monotonic() >= next_scan:
                    self._scan()
                    next_scan = time.monotonic() + self._rescan
        finally:
            for fd in self._open.values():
                os.close(fd)
            _held_modifiers.clear()


class X11Listener:
    """The hotkey registered with the X server (X11 sessions only). The server
    then keeps the key from other programs, and no special permission is needed."""

    def __init__(self, combo: str, mode: str, on_action: Callable[[str], None], display_name: str | None = None):
        from .hotkey import START, STOP

        try:
            from Xlib import XK, X, display
            from Xlib.error import DisplayError, XError
        except ImportError:
            raise OSError("The 'python-xlib' package is missing. Run linux/setup.sh again.") from None
        self._X, self._mode, self._on_action = X, mode, on_action
        self._actions, self._active, self._down = (START, STOP), False, False
        mods, vk = parse(combo)
        try:
            self._display = display.Display(display_name)
        except (DisplayError, XError, OSError) as exc:
            raise OSError(f"Cannot reach an X11 display ({exc}). This hotkey method works only in an X11 "
                          "session; choose another in Settings > Troubleshooting.") from None
        self._keycode = self._display.keysym_to_keycode(XK.string_to_keysym(x_key_name(vk)))
        if not self._keycode:
            raise OSError(f"The key in \"{combo}\" is not on this keyboard layout.")
        masks = {"ctrl": X.ControlMask, "shift": X.ShiftMask, "alt": X.Mod1Mask, "win": X.Mod4Mask}
        wanted = 0
        for name in mods:
            wanted |= masks[name]
        root = self._display.screen().root
        from Xlib.error import BadAccess, CatchError

        clash = CatchError(BadAccess)
        for lock in (0, X.LockMask, X.Mod2Mask, X.LockMask | X.Mod2Mask):  # with Caps Lock / Num Lock on too
            root.grab_key(self._keycode, wanted | lock, True, X.GrabModeAsync, X.GrabModeAsync,
                          onerror=clash)
        self._display.sync()
        if clash.get_error():
            self._display.close()
            raise OSError(f"Another program already uses \"{combo}\" as a shortcut. Choose a different hotkey.")
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _press(self) -> None:
        if self._down:
            return
        self._down = True
        if self._mode == "hold":
            self._on_action(self._actions[0])
        else:
            self._active = not self._active
            self._on_action(self._actions[0] if self._active else self._actions[1])

    def _release(self) -> None:
        self._down = False
        if self._mode == "hold":
            self._on_action(self._actions[1])

    def _next(self, timeout: float):
        import select

        if not self._display.pending_events():
            select.select([self._display.fileno()], [], [], timeout)
        return self._display.next_event() if self._display.pending_events() else None

    def _run(self) -> None:
        X = self._X
        try:
            event = None
            while not self._stop.is_set():
                event = event or self._next(0.25)
                if event is None:
                    continue
                current, event = event, None
                if current.type == X.KeyPress and current.detail == self._keycode:
                    self._press()
                elif current.type == X.KeyRelease and current.detail == self._keycode:
                    # A held key repeats as release+press pairs with the same time: not a real release.
                    following = self._next(0.02)
                    if (following is not None and following.type == X.KeyPress
                            and following.detail == self._keycode and following.time == current.time):
                        continue
                    self._release()
                    event = following
        except Exception:
            pass  # the display went away
        finally:
            try:
                self._display.close()
            except Exception:
                pass


def control_socket() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/dictation-{os.getuid()}"
    os.makedirs(runtime, mode=0o700, exist_ok=True)
    return os.path.join(runtime, "dictation.sock")


class CommandListener:
    """No hotkey of its own: each `dictation --toggle` flips dictation. Bind that
    command to a key in GNOME's Settings > Keyboard > Custom Shortcuts."""

    def __init__(self, mode: str, on_action: Callable[[str], None], path: str | None = None):
        import socket

        from .hotkey import START, STOP

        self._on_action, self._active, self._actions = on_action, False, (START, STOP)
        self._path = path or control_socket()
        if os.path.exists(self._path):
            os.unlink(self._path)
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._socket.bind(self._path)
        os.chmod(self._path, 0o600)
        self._socket.settimeout(0.25)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="hotkey", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    message = self._socket.recv(64)
                except TimeoutError:
                    continue
                except OSError:
                    return
                if message == b"toggle":
                    self._active = not self._active
                    self._on_action(self._actions[0] if self._active else self._actions[1])
        finally:
            self._socket.close()
            try:
                os.unlink(self._path)
            except OSError:
                pass


def send_toggle(path: str | None = None) -> bool:
    """Ask the running app to start or stop dictating. False if it is not running
    or is not set to take commands."""
    import socket

    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        try:
            client.sendto(b"toggle", path or control_socket())
        except OSError:
            return False
    return True


def listen(combo: str, mode: str, on_action: Callable[[str], None]):
    if settings.hotkey == "portal":
        from .linux_portal import ShortcutListener

        listener = ShortcutListener(combo, mode, on_action)
    elif settings.hotkey == "x11":
        listener = X11Listener(combo, mode, on_action)
    elif settings.hotkey == "command":
        listener = CommandListener(mode, on_action)
    else:
        listener = Listener(combo, mode, on_action)
    listener.start()
    return listener
