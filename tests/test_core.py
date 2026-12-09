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


# -- controller, with stand-ins for the model, microphone, hotkey and keyboard --
import time as _time

from dictation import controller as ctl
from dictation import startup


class _FakeRecorder:
    def __init__(self):
        self.opened = False
    def open(self): self.opened = True
    def close(self): self.opened = False
    def start(self): pass
    def stop(self): return np.zeros(16_000, dtype=np.float32)


class _FakeEngine:
    device = "cuda"
    def transcribe(self, audio): return " Hello, world. "


class _Rig:
    def __init__(self, engine_factory=lambda cfg: _FakeEngine(), **cfg):
        self.states, self.notices, self.typed, self.listeners = [], [], [], []
        self.recorder = _FakeRecorder()
        self.controller = ctl.Controller(
            config.Config(**cfg), on_state=self.states.append, on_notice=self.notices.append,
            engine_factory=engine_factory, recorder_factory=lambda cfg: self.recorder, typer=self.typed.append,
            listen=self._listen, beep=lambda freq: None,
        )
        self.controller.start()

    def _listen(self, combo, mode, on_action):
        rig = self
        class Listener:
            stopped = False
            def stop(self): self.stopped = True
        listener = Listener()
        listener.mode, listener.press = mode, on_action
        self.listeners.append(listener)
        return listener

    def wait(self, state):
        deadline = _time.time() + 2
        while self.controller.state != state:
            assert _time.time() < deadline, f"still {self.controller.state}, wanted {state}"
            _time.sleep(0.005)
        _time.sleep(0.02)


def test_controller_dictates_and_reports_states():
    rig = _Rig()
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.listeners[0].press(STOP)
    rig.wait(ctl.READY)
    assert rig.typed == ["Hello, world. "]
    assert rig.states == [ctl.LOADING, ctl.READY, ctl.RECORDING, ctl.TRANSCRIBING, ctl.READY]
    rig.controller.quit()
    assert rig.listeners[0].stopped and not rig.recorder.opened and not rig.controller.is_alive()


def test_controller_off_on_and_mode_switch():
    rig = _Rig()
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.controller.set_enabled(False)  # turning off mid-phrase discards it
    rig.wait(ctl.OFF)
    assert rig.listeners[0].stopped and not rig.recorder.opened and rig.typed == []
    rig.controller.set_enabled(True)
    rig.wait(ctl.READY)
    rig.controller.set_mode("toggle")
    deadline = _time.time() + 2
    while len(rig.listeners) < 3 and _time.time() < deadline:
        _time.sleep(0.005)
    assert rig.listeners[1].stopped and rig.listeners[2].mode == "toggle"
    rig.controller.quit()


def test_controller_survives_failures():
    def broken(cfg): raise RuntimeError("no model")
    rig = _Rig(engine_factory=broken)
    rig.wait(ctl.ERROR)
    assert "no model" in rig.notices[0]
    rig.controller.quit()
    assert not rig.controller.is_alive()

    rig = _Rig()
    rig.wait(ctl.READY)
    rig.controller._typer = lambda text: (_ for _ in ()).throw(OSError("blocked"))
    rig.listeners[0].press(START)
    rig.listeners[0].press(STOP)
    deadline = _time.time() + 2
    while not rig.notices and _time.time() < deadline:
        _time.sleep(0.005)
    assert "blocked" in rig.notices[0] and rig.controller.state == ctl.READY
    rig.controller.quit()


def test_controller_reports_cpu_fallback():
    class CpuEngine(_FakeEngine):
        device = "cpu"
    rig = _Rig(engine_factory=lambda cfg: CpuEngine())
    rig.wait(ctl.READY)
    assert "CPU" in rig.notices[0]
    rig.controller.quit()


def test_controller_applies_new_settings():
    loads = []
    rig = _Rig(engine_factory=lambda cfg: loads.append(cfg.model) or _FakeEngine())
    rig.wait(ctl.READY)
    rig.controller.apply_config(config.Config(punctuation="spoken", mode="toggle"))
    deadline = _time.time() + 2
    while len(rig.listeners) < 2 and _time.time() < deadline:
        _time.sleep(0.005)
    rig.wait(ctl.READY)
    assert loads == ["large-v3-turbo"]  # same model: not reloaded
    assert rig.listeners[0].stopped and rig.listeners[1].mode == "toggle"
    rig.listeners[1].press(START)
    rig.listeners[1].press(STOP)
    deadline = _time.time() + 2
    while not rig.typed and _time.time() < deadline:
        _time.sleep(0.005)
    assert rig.typed == ["Hello world "]  # spoken mode drops automatic punctuation

    rig.controller.set_enabled(False)
    rig.wait(ctl.OFF)
    rig.controller.apply_config(config.Config(model="small"))
    deadline = _time.time() + 2
    while len(loads) < 2 and _time.time() < deadline:
        _time.sleep(0.005)
    rig.wait(ctl.OFF)  # stays off after a settings change
    assert loads == ["large-v3-turbo", "small"]
    rig.controller.quit()


def test_startup_command(tmp_path):
    (tmp_path / "python.exe").touch()
    launcher = tmp_path / "Dictation.pyw"
    assert startup.command(str(tmp_path / "python.exe"), launcher) == f'"{tmp_path / "python.exe"}" "{launcher}"'
    (tmp_path / "pythonw.exe").touch()
    assert startup.command(str(tmp_path / "python.exe"), launcher) == f'"{tmp_path / "pythonw.exe"}" "{launcher}"'
    assert startup.LAUNCHER.exists()
