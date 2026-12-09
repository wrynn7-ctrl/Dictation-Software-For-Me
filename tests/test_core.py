import numpy as np
import pytest

from dictation import config, typer
from dictation.audio import BLOCK, Recorder
from dictation.hotkey import START, STOP, HotkeyState, parse
from dictation.text import Formatter, prepare

CTRL, SHIFT, ALT, SPACE = 0xA2, 0xA0, 0xA4, 0x20


def test_parse():
    assert parse("Ctrl + Shift + Space") == (frozenset({"ctrl", "shift"}), 0x20)
    assert parse("f9") == (frozenset(), 0x78)
    assert parse("alt+d") == (frozenset({"alt"}), ord("D"))
    for bad in ("ctrl+shift", "ctrl+a+b", "ctrl+nope"):
        with pytest.raises(ValueError):
            parse(bad)


def test_hold_mode():
    s = HotkeyState("ctrl+shift+space", "hold")
    assert s.on_event(SPACE, True) == (None, False)  # plain space passes through
    assert s.on_event(SPACE, False) == (None, False)
    s.on_event(CTRL, True)
    s.on_event(SHIFT, True)
    assert s.on_event(SPACE, True) == (START, True)
    assert s.on_event(SPACE, True) == (None, True)  # auto-repeat swallowed
    s.on_event(CTRL, False)  # releasing a modifier first still ends cleanly
    assert s.on_event(SPACE, False) == (STOP, True)


def test_extra_modifier_does_not_trigger():
    s = HotkeyState("ctrl+shift+space", "hold")
    for vk in (CTRL, SHIFT, ALT):
        s.on_event(vk, True)
    assert s.on_event(SPACE, True) == (None, False)


def test_toggle_mode():
    s = HotkeyState("f9", "toggle")
    assert s.on_event(0x78, True) == (START, True)
    assert s.on_event(0x78, False) == (None, True)
    assert s.on_event(0x78, True) == (STOP, True)


def test_prepare():
    assert prepare("  Hello   world. ") == "Hello world. "
    assert prepare("   ") == ""


def test_key_events():
    U, UP = typer.KEYEVENTF_UNICODE, typer.KEYEVENTF_KEYUP
    assert typer.key_events("a\n") == [
        (0, ord("a"), U), (0, ord("a"), U | UP),
        (typer.VK_RETURN, 0, 0), (typer.VK_RETURN, 0, UP),
    ]
    assert len(typer.key_events("😀")) == 4  # surrogate pair


def test_recorder_keeps_preroll_and_recorded_audio():
    r = Recorder(keep_open=True, preroll_s=0.2)  # 2 blocks of pre-roll
    for value in (1, 2, 3):
        r.feed(np.full(BLOCK, value, dtype=np.float32))
    r.start()
    r.feed(np.full(BLOCK, 4, dtype=np.float32))
    audio = r.stop()
    assert [audio[i * BLOCK] for i in range(len(audio) // BLOCK)] == [2, 3, 4]
    assert len(r.stop()) == 0


def test_config_roundtrip(tmp_path):
    path = tmp_path / "sub" / "config.json"
    assert config.load(path) == config.Config()  # created with defaults
    path.write_text('{"mode": "toggle", "unknown": 1}')
    assert config.load(path).mode == "toggle"
    assert "spoken_commands" in path.read_text()  # new settings are written back
    path.write_text('{"mode": "bogus"}')
    with pytest.raises(ValueError):
        config.load(path)


def test_spoken_punctuation():
    f = Formatter("spoken")
    assert f.format(" It seems to be working so far, comma. Is there a way") == "It seems to be working so far, is there a way "
    assert f.format("To do this question mark New line. I'm sure NASA can full stop") == "to do this?\nI'm sure NASA can. "
    assert f.format("New paragraph, it costs $1,000.50 exclamation point") == "\n\nIt costs $1,000.50! "
    assert f.format("next. Phrase") == "Next phrase "
    assert f.format("  ") == ""
    assert f.format("a period of time") == "a period of time "  # "period" is not a command


def test_custom_spoken_commands():
    f = Formatter("spoken", {"Dot": ".", "open paren": "(", "close paren": ")", "at sign": "@"})
    assert f.format("Done dot. Comma open paren see at sign me close paren") == "Done. Comma (see @ me) "


def test_auto_punctuation_unchanged():
    assert Formatter("auto").format(" Hello, world. ") == "Hello, world. "
