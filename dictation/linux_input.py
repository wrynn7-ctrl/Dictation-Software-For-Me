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


_keyboard: VirtualKeyboard | None = None
_keyboard_lock = threading.Lock()


def _send(events: list[tuple[int, int]]) -> None:
    global _keyboard
    deadline = time.monotonic() + 1.0
    while _held_modifiers and time.monotonic() < deadline:
        time.sleep(0.01)  # typing while Ctrl/Alt is still held would trigger shortcuts instead
    with _keyboard_lock:
        if _keyboard is None:
            _keyboard = VirtualKeyboard()
        _keyboard.send(events)


def type_text(text: str) -> None:
    if text:
        _send(key_events(text))


def press_keys(combo: str) -> None:
    _send(combo_events(combo))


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


def listen(combo: str, mode: str, on_action: Callable[[str], None]) -> Listener:
    listener = Listener(combo, mode, on_action)
    listener.start()
    return listener
