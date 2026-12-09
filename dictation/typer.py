"""Type text into whichever window has keyboard focus (Windows SendInput)."""
from __future__ import annotations

import ctypes
import time

INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
VK_RETURN = 0x0D
VK_BACK = 0x08
_MODIFIER_VKS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # shift, ctrl, alt, left/right win


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_uint16), ("wScan", ctypes.c_uint16), ("dwFlags", ctypes.c_uint32),
                ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _MOUSEINPUT(ctypes.Structure):  # only here so INPUT has the right size
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("mouseData", ctypes.c_uint32),
                ("dwFlags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("dwExtraInfo", ctypes.c_size_t)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("u", _INPUTUNION)]


def key_events(text: str) -> list[tuple[int, int, int]]:
    """Return (virtual_key, scan_code, flags) down/up pairs that type `text`."""
    events: list[tuple[int, int, int]] = []
    for ch in text.replace("\r\n", "\n"):
        if ch in "\n\b":  # Enter and Backspace are real key presses
            vk = VK_RETURN if ch == "\n" else VK_BACK
            events += [(vk, 0, 0), (vk, 0, KEYEVENTF_KEYUP)]
            continue
        units = ch.encode("utf-16-le")  # characters outside the BMP need two units
        for i in range(0, len(units), 2):
            unit = int.from_bytes(units[i:i + 2], "little")
            events += [(0, unit, KEYEVENTF_UNICODE), (0, unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)]
    return events


_MODIFIER_VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B}
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C}  # arrows, home/end…
KEYEVENTF_EXTENDEDKEY = 0x0001


def combo_events(combo: str) -> list[tuple[int, int, int]]:
    """Key events for a combination such as 'ctrl+s': modifiers down, key, modifiers up."""
    from .hotkey import parse

    mods, key = parse(combo)
    held = [_MODIFIER_VK[m] for m in ("ctrl", "shift", "alt", "win") if m in mods]
    flag = lambda vk: KEYEVENTF_EXTENDEDKEY if vk in _EXTENDED else 0  # noqa: E731
    return (
        [(vk, 0, flag(vk)) for vk in held]
        + [(key, 0, flag(key)), (key, 0, flag(key) | KEYEVENTF_KEYUP)]
        + [(vk, 0, flag(vk) | KEYEVENTF_KEYUP) for vk in reversed(held)]
    )


def _wait_for_modifiers_released(timeout: float = 1.0) -> None:
    """Typing while Ctrl/Alt/Win is still held would trigger shortcuts instead."""
    user32 = ctypes.windll.user32
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in _MODIFIER_VKS):
            return
        time.sleep(0.01)


def press_keys(combo: str) -> None:
    """Press a key combination in the active window (used by macros)."""
    _send(combo_events(combo))


def type_text(text: str, chunk: int = 200) -> None:
    if text:
        _send(key_events(text), chunk)


def _send(events: list[tuple[int, int, int]], chunk: int = 200) -> None:
    _wait_for_modifiers_released()
    send = ctypes.windll.user32.SendInput
    for start in range(0, len(events), chunk):
        part = events[start:start + chunk]
        inputs = (_INPUT * len(part))()
        for inp, (vk, scan, flags) in zip(inputs, part):
            inp.type = INPUT_KEYBOARD
            inp.u.ki = _KEYBDINPUT(vk, scan, flags, 0, 0)
        if send(len(part), inputs, ctypes.sizeof(_INPUT)) != len(part):
            raise OSError("Windows blocked the simulated keys (is the target window running as administrator?)")
