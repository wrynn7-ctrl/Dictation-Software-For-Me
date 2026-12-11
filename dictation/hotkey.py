"""Global hotkey handling.

`HotkeyState` is a pure state machine fed with raw key events, so it can be
tested anywhere. `listen` connects it to a Windows low-level keyboard hook.
"""
from __future__ import annotations

from typing import Callable

START = "start"
STOP = "stop"

# Modifier name -> every virtual-key code that counts as that modifier.
MODIFIERS = {
    "ctrl": {0x11, 0xA2, 0xA3},
    "shift": {0x10, 0xA0, 0xA1},
    "alt": {0x12, 0xA4, 0xA5},
    "win": {0x5B, 0x5C},
}
_VK_TO_MODIFIER = {vk: name for name, vks in MODIFIERS.items() for vk in vks}

_NAMED_KEYS = {
    "space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "backspace": 0x08,
    "insert": 0x2D, "delete": 0x2E, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "pause": 0x13, "scrolllock": 0x91,
    "capslock": 0x14, "`": 0xC0, "\\": 0xDC,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "printscreen": 0x2C,
}
_ALIASES = {
    "control": "ctrl", "windows": "win", "meta": "win", "escape": "esc", "return": "enter",
    "pgup": "pageup", "pgdown": "pagedown", "del": "delete", "ins": "insert",
}


def parse(combo: str) -> tuple[frozenset[str], int]:
    """Parse e.g. 'ctrl+shift+space' into ({'ctrl', 'shift'}, 0x20)."""
    mods: set[str] = set()
    key: int | None = None
    for part in combo.lower().replace(" ", "").split("+"):
        part = _ALIASES.get(part, part)
        if part in MODIFIERS:
            mods.add(part)
            continue
        if key is not None:
            raise ValueError(f"hotkey {combo!r} has more than one non-modifier key")
        if part in _NAMED_KEYS:
            key = _NAMED_KEYS[part]
        elif len(part) == 1 and part.isalnum():
            key = ord(part.upper())
        elif part[:1] == "f" and part[1:].isdigit() and 1 <= int(part[1:]) <= 24:
            key = 0x70 + int(part[1:]) - 1
        else:
            raise ValueError(f"unknown key {part!r} in hotkey {combo!r}")
    if key is None:
        raise ValueError(f"hotkey {combo!r} needs a non-modifier key, e.g. 'ctrl+shift+space'")
    return frozenset(mods), key


class HotkeyState:
    """Turns key events into START/STOP actions for one hotkey."""

    def __init__(self, combo: str, mode: str = "hold"):
        self.mods, self.key = parse(combo)
        self.mode = mode
        self._held_mods: set[int] = set()
        self._key_down = False  # trigger key held as part of our combo
        self._active = False  # toggle mode: currently dictating

    def on_event(self, vk: int, down: bool) -> tuple[str | None, bool]:
        """Feed one key event. Returns (action, suppress_the_key)."""
        if vk in _VK_TO_MODIFIER:
            (self._held_mods.add if down else self._held_mods.discard)(vk)
            return None, False
        if vk != self.key:
            return None, False

        if down:
            if self._key_down:  # keyboard auto-repeat
                return None, True
            held = {_VK_TO_MODIFIER[m] for m in self._held_mods}
            if held != self.mods:
                return None, False
            self._key_down = True
            if self.mode == "hold":
                return START, True
            self._active = not self._active
            return (START if self._active else STOP), True

        if not self._key_down:
            return None, False
        self._key_down = False
        return (STOP if self.mode == "hold" else None), True


def listen(combo: str, mode: str, on_action: Callable[[str], None]):
    """Start a global keyboard hook; returns the listener (call .stop() to end).

    `on_action` runs on the hook thread and must return quickly.
    """
    import sys

    if sys.platform != "win32":
        from . import linux_input

        return linux_input.listen(combo, mode, on_action)
    from pynput import keyboard

    state = HotkeyState(combo, mode)
    key_down_msgs = (0x0100, 0x0104)  # WM_KEYDOWN, WM_SYSKEYDOWN
    key_up_msgs = (0x0101, 0x0105)
    injected = 0x10  # LLKHF_INJECTED: ignore keys typed by programs (incl. us)

    def event_filter(msg, data):
        if data.flags & injected or msg not in key_down_msgs + key_up_msgs:
            return True
        action, suppress = state.on_event(data.vkCode, msg in key_down_msgs)
        if action:
            on_action(action)
        if suppress:
            listener.suppress_event()
        return True

    listener = keyboard.Listener(win32_event_filter=event_filter)
    listener.start()
    return listener
