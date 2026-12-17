import sys
from pathlib import Path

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
    def stream_to(self, sink): self.sink = sink


class _FakeEngine:
    device = "cuda"
    def __init__(self, script=()):
        self.script = list(script)  # what to "hear" next; then the default
    def transcribe(self, audio):
        return self.script.pop(0) if self.script else " Hello, world. "


class _Rig:
    def __init__(self, engine_factory=lambda cfg: _FakeEngine(), **cfg):
        self.states, self.notices, self.typed, self.listeners, self.requests = [], [], [], [], []
        self.recorder = _FakeRecorder()
        self.controller = ctl.Controller(
            config.Config(**cfg), on_state=self.states.append, on_notice=self.notices.append,
            on_request=lambda kind, text: self.requests.append((kind, text)),
            engine_factory=engine_factory, recorder_factory=lambda cfg: self.recorder, typer=self.typed.append,
            listen=self._listen, beep=lambda freq: None,
            vad_factory=lambda: (lambda frame: float(np.abs(frame).max() > 0.1)),  # loud = speech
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

    def until(self, condition):
        deadline = _time.time() + 2
        while not condition():
            assert _time.time() < deadline, "timed out"
            _time.sleep(0.005)

    def say(self, seconds=1.0):
        """A burst of 'speech' followed by a pause long enough to end the phrase."""
        self.recorder.sink(np.ones(int(seconds * 16_000), dtype=np.float32))
        self.recorder.sink(np.zeros(16_000, dtype=np.float32))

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
    assert "processor" in rig.notices[0] and "Detect this computer" in rig.notices[0]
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


def test_backspace_key_events():
    assert typer.key_events("\b") == [(typer.VK_BACK, 0, 0), (typer.VK_BACK, 0, typer.KEYEVENTF_KEYUP)]


def test_match_command():
    from dictation.text import DEFAULT_VOICE_COMMANDS, match_command
    assert match_command(" Scratch that. ", DEFAULT_VOICE_COMMANDS) == "scratch"
    assert match_command("Wake up!", DEFAULT_VOICE_COMMANDS) == "wake"
    assert match_command("please scratch that", DEFAULT_VOICE_COMMANDS) is None  # must be the whole phrase
    assert match_command("...", DEFAULT_VOICE_COMMANDS) is None
    assert match_command("scratch that", {"scratch": ""}) is None  # switched off


def test_segmenter_splits_at_pauses():
    from dictation.vad import FRAME, Segmenter
    loud, quiet = np.ones(FRAME, dtype=np.float32), np.zeros(FRAME, dtype=np.float32)
    seg = Segmenter(lambda frame: float(frame[0]), pause_s=0.5, preroll_s=0.064, min_speech_s=0.2)
    stream = np.concatenate([quiet] * 10 + [loud] * 30 + [quiet] * 20 + [loud] * 2 + [quiet] * 20 + [loud] * 10)
    phrases = []
    for start in range(0, len(stream), 1600):  # microphone-sized blocks, not frame-aligned
        phrases += seg.feed(stream[start:start + 1600])
    assert len(phrases) == 1  # the 2-frame click is ignored; the last burst has not ended yet
    assert len(phrases[0]) == (2 + 30 + 16) * FRAME  # pre-roll + speech + the pause that ended it
    assert phrases[0][:2 * FRAME].max() == 0 and phrases[0][2 * FRAME] == 1
    assert len(seg.flush()) == (2 + 10) * FRAME and seg.flush() is None


def test_segmenter_cuts_very_long_phrases():
    from dictation.vad import FRAME, Segmenter
    seg = Segmenter(lambda frame: 1.0, max_s=1.0)
    assert len(seg.feed(np.ones(16_000 * 3, dtype=np.float32))) >= 2


def test_continuous_mode_types_at_each_pause():
    rig = _Rig(mode="continuous")
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.say()
    rig.say()
    rig.until(lambda: len(rig.typed) == 2)
    rig.wait(ctl.RECORDING)  # still listening, no key held
    rig.recorder.sink(np.ones(16_000, dtype=np.float32))  # mid-sentence...
    rig.listeners[0].press(STOP)  # ...when the hotkey stops listening
    rig.wait(ctl.READY)
    assert len(rig.typed) == 3 and rig.recorder.sink is None
    rig.controller.quit()


def test_scratch_that_and_sleep():
    heard = ["One.", "Two.", "Scratch that.", "scratch that", "Go to sleep.", "ignored", "Wake up.", "Three.", "Stop listening"]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard), mode="continuous")
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    for _ in range(4):
        rig.say()
    rig.until(lambda: len(rig.typed) == 4)
    assert rig.typed == ["One. ", "Two. ", "\b" * 5, "\b" * 5]  # each scratch removes one more phrase
    rig.say()
    rig.wait(ctl.SLEEPING)
    rig.say()  # "ignored" while asleep
    rig.say()  # "Wake up."
    rig.wait(ctl.RECORDING)
    rig.say()
    rig.until(lambda: len(rig.typed) == 5)
    assert rig.typed[-1] == "Three. "
    rig.say()  # "Stop listening"
    rig.wait(ctl.READY)
    assert rig.recorder.sink is None and len(rig.typed) == 5
    rig.listeners[0].press(START)  # the hotkey starts it again after a voice stop
    rig.wait(ctl.RECORDING)
    rig.controller.quit()


def test_scratch_restores_capitalisation_in_spoken_mode():
    heard = ["hello full stop", "more words", "scratch that", "again"]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard), punctuation="spoken")
    rig.wait(ctl.READY)
    for _ in heard:
        rig.listeners[0].press(START)
        rig.listeners[0].press(STOP)
    rig.until(lambda: len(rig.typed) == 4)
    assert rig.typed == ["Hello. ", "More words ", "\b" * 11, "Again "]
    rig.controller.quit()


# -- shortcuts, replacements and corrections ---------------------------------
from dictation.text import derive_rule, replace_phrases

HOME = "Client verified to be at home, provider provided treatment in a private office."


def test_replace_phrases():
    rules = {"E M D R": "EMDR", "shavon": "Siobhan", "e-mail": "email"}
    assert replace_phrases("We did E-M-D-R, then (emdr) again.", {"e m d r": "EMDR", "emdr": "EMDR"}) == "We did EMDR, then (EMDR) again."
    assert replace_phrases("I met shavon. Shavon's fine", rules) == "I met Siobhan. Shavon's fine"  # whole words only
    assert replace_phrases("E-mail me. An e mail.", rules) == "Email me. An email."  # keeps the sentence capital
    assert replace_phrases("nothing here", rules) == "nothing here"
    assert replace_phrases("anything", {}) == "anything"


def test_shortcuts_in_automatic_mode():
    f = Formatter("auto", shortcuts={"location statement": HOME, "no risk": "No SI/HI, with no plan or access to means."})
    assert f.format(" Location statement. ") == HOME + " "  # the model's own full stop is dropped
    assert f.format("Session began. Location statement, no risk. Then we talked.") == (
        "Session began. " + HOME + " No SI/HI, with no plan or access to means. Then we talked. ")


def test_shortcuts_and_replacements_in_spoken_mode():
    f = Formatter("spoken", shortcuts={"location statement": HOME}, replacements={"shavon": "Siobhan"})
    assert f.format("Location statement. Shavon was calm full stop") == HOME + " Siobhan was calm. "
    assert f.format("then location statement") == "Then " + HOME + " "


def test_derive_rule():
    assert derive_rule("I saw shavon today. ", "I saw Siobhan today.") == ("shavon", "Siobhan")
    assert derive_rule("we used e m d r.", "we used EMDR.") == ("e m d r", "EMDR")
    assert derive_rule("call (shavon) now", "call (Siobhan) now") == ("shavon", "Siobhan")
    assert derive_rule("same text", "same text") is None
    assert derive_rule("one two three four", "uno two three cuatro") is None  # two separate changes
    assert derive_rule("add a word", "add a new word") is None  # an insertion, nothing was misheard


def test_correct_that_flow_in_controller():
    heard = ["I saw shavon.", "Correct that.", "typed while the box is open", "After."]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard), mode="continuous")
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.say()
    rig.say()
    rig.until(lambda: rig.requests)
    assert rig.requests == [("correct", "I saw shavon. ")] and rig.typed == ["I saw shavon. "]
    rig.say()  # the box is open: this must not be transcribed or typed
    rig.controller.correct("I saw shavon. ", "I saw Siobhan. ")
    rig.until(lambda: len(rig.typed) == 2)
    assert rig.typed[1] == "\b" * 14 + "I saw Siobhan. "
    rig.controller.apply_config(config.Config(mode="continuous", replacements={"shavon": "Siobhan"}))
    rig.controller.resume()
    _time.sleep(0.05)
    assert rig.controller.state == ctl.RECORDING  # learning a rule did not stop listening
    rig.say()
    rig.until(lambda: len(rig.typed) == 3)
    assert rig.typed[2] == "typed while the box is open "  # next thing heard after resuming
    rig.controller.quit()


def test_shortcut_typed_by_controller_and_scratched_whole():
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(["Location statement.", "scratch that"]),
               shortcuts={"location statement": HOME})
    rig.wait(ctl.READY)
    for _ in range(2):
        rig.listeners[0].press(START)
        rig.listeners[0].press(STOP)
    rig.until(lambda: len(rig.typed) == 2)
    assert rig.typed == [HOME + " ", "\b" * (len(HOME) + 1)]
    rig.controller.quit()


def test_config_gains_new_voice_commands(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"voice_commands": {"scratch": "delete that", "sleep": ""}}')
    cfg = config.load(path)
    assert cfg.voice_commands["scratch"] == "delete that" and cfg.voice_commands["sleep"] == ""
    assert cfg.voice_commands["correct"] == "correct that"
    assert "add_word" in path.read_text()


def test_literal_word_types_punctuation_words():
    spoken = {"period": ".", "comma": ",", "new line": "\n"}
    f = Formatter("spoken", spoken, literal_word="word")
    assert f.format("the Victorian period") == "The Victorian. "
    assert f.format("the Victorian word period") == "The Victorian period "
    assert f.format("press word new line comma then word comma period") == "press new line, then comma. "
    assert f.format("a word about this") == "A word about this "  # not before punctuation: ordinary word
    off = Formatter("spoken", spoken)  # setting switched off
    assert off.format("the Victorian word period") == "The Victorian word. "


def test_command_prefix():
    from dictation.text import DEFAULT_VOICE_COMMANDS, match_command
    assert match_command("Computer, scratch that.", DEFAULT_VOICE_COMMANDS, "computer") == "scratch"
    assert match_command("scratch that", DEFAULT_VOICE_COMMANDS, "computer") is None
    assert match_command("computer", {"scratch": ""}, "computer") is None  # a switched-off command never fires

    heard = ["One.", "Scratch that.", "Computer, scratch that."]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard), command_prefix_enabled=True)
    rig.wait(ctl.READY)
    for _ in heard:
        rig.listeners[0].press(START)
        rig.listeners[0].press(STOP)
    rig.until(lambda: len(rig.typed) == 3)
    assert rig.typed == ["One. ", "Scratch that. ", "\b" * 14]  # without the prefix it is just text
    rig.controller.quit()


def test_controller_runs_macros():
    ran = []
    chrome = {"phrase": "open chrome", "steps": [{"do": "open", "value": "chrome"}]}
    heard = ["Open Chrome.", "I said open chrome today.", "Computer, open chrome.", "Open Chrome."]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard))
    rig.controller._macro_runner = ran.append
    rig.controller.set_macros([chrome])
    rig.wait(ctl.READY)

    def dictate():
        rig.listeners[-1].press(START)
        rig.listeners[-1].press(STOP)

    dictate()
    rig.until(lambda: ran)
    assert ran == [chrome["steps"]] and rig.typed == []  # obeyed, not typed
    dictate()
    rig.until(lambda: rig.typed)
    assert rig.typed == ["I said open chrome today. "] and len(ran) == 1  # only when said on its own

    rig.controller.apply_config(config.Config(command_prefix_enabled=True))
    dictate()
    rig.until(lambda: len(ran) == 2)
    dictate()  # without the command word it is just text
    rig.until(lambda: len(rig.typed) == 2)
    assert rig.typed[-1] == "Open Chrome. " and len(ran) == 2
    rig.controller.quit()


# -- alternatives, combined punctuation, "what it heard" -----------------------------
def test_alternatives_with_bar():
    from dictation.text import alternatives, match_command
    assert alternatives(" Liza | lies, uh |  ") == ["liza", "lies uh"]
    assert replace_phrases("I met Liza. Lies, uh, came too", {"liza | lies uh": "Lyza"}) == "I met Lyza. Lyza, came too"
    voice = {"add_word": "add word | edward"}
    assert match_command("Edward.", voice) == "add_word" and match_command("Add word", voice) == "add_word"
    assert match_command("computer edward", voice, "computer") == "add_word"
    f = Formatter("spoken", {"full stop | period": "."}, shortcuts={"location statement | location note": HOME})
    assert f.format("done period location note") == "Done. " + HOME + " "


def test_automatic_plus_spoken_punctuation():
    f = Formatter("both", literal_word="word")
    assert f.format(" Maybe 0.5 seconds as a test question mark. ") == "Maybe 0.5 seconds as a test? "
    assert f.format("It works so far, comma. Is there more question mark and then") == "It works so far, Is there more? And then "
    assert f.format("First line. New line. second line, new paragraph third") == "First line.\nsecond line,\n\nThird "
    assert f.format("The word comma is a word.") == "The comma is a word. "
    assert f.format("Nothing special here.") == "Nothing special here. "
    assert f.format("  ") == ""


def test_what_it_heard_is_reported():
    heard = []
    script = ["Hello there.", "Scratch that.", "Open Chrome."]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(script))
    rig.controller._on_heard = lambda transcript, outcome: heard.append((transcript, outcome))
    rig.controller._macro_runner = lambda steps: (_ for _ in ()).throw(OSError("cannot open"))
    rig.controller.set_macros([{"phrase": "open chrome", "steps": [{"do": "open", "value": "chrome"}]}])
    rig.wait(ctl.READY)
    for _ in script:
        rig.listeners[0].press(START)
        rig.listeners[0].press(STOP)
    rig.until(lambda: len(heard) == 3)
    assert heard == [("Hello there.", "typed: Hello there."), ("Scratch that.", "command: scratch"),
                     ("Open Chrome.", "failed: cannot open")]
    rig.controller.quit()


def test_quotes_and_brackets_hug_the_right_word():
    from dictation.text import DEFAULT_SPOKEN
    for mode in ("spoken", "both"):
        f = Formatter(mode, DEFAULT_SPOKEN, literal_word="word")
        assert f.format("he said open quote hello there close quote comma and left").strip() in (
            'He said "hello there", and left', 'he said "hello there", and left')
        assert f.format("see open paren page two close paren").strip().lower() == "see (page two)"
    assert Formatter("both", DEFAULT_SPOKEN).format('He said, open quote, hello. Close quote.') == 'He said, "hello." '


# -- choosing a speech engine --------------------------------------------------------------
def test_parakeet_engine_and_engine_choice(monkeypatch):
    import os
    from dataclasses import replace

    from dictation import engine

    class Model:
        heard = []
        def recognize(self, audio, sample_rate): Model.heard.append(len(audio)); return "Hello there."

    loaded = []

    def load(name, quantization, providers):
        loaded.append((name, quantization, providers))
        return Model()

    cfg = replace(config.Config(), engine="parakeet-v2", device="cpu")
    spoken = [True]
    parakeet = engine.ParakeetEngine(cfg, load=load, speech=lambda audio: spoken[0])
    assert loaded == [("nemo-parakeet-tdt-0.6b-v2", "int8", ["CPUExecutionProvider"])] and parakeet.device == "cpu"
    audio = np.zeros(16_000, dtype=np.float32)
    assert parakeet.transcribe(audio, language="en", punctuation="auto", vocabulary=["EMDR"]) == "Hello there."
    Model.heard.clear()
    spoken[0] = False
    assert parakeet.transcribe(audio) == "" and Model.heard == []  # nobody talking: the model is not asked
    spoken[0] = True
    assert parakeet.transcribe(audio[:2000]) == ""  # too short to be a word

    made = []
    monkeypatch.setattr(engine, "ParakeetEngine", lambda cfg: made.append(("parakeet", cfg.engine)))
    monkeypatch.setattr(engine, "FasterWhisperEngine", lambda cfg: made.append(("whisper", cfg.model)))
    engine.create(replace(cfg, engine="parakeet-v3"))
    engine.create(config.Config())
    assert made == [("parakeet", "parakeet-v3"), ("whisper", "large-v3-turbo")]
    with pytest.raises(ValueError, match="engine must be"):
        replace(config.Config(), engine="telepathy").validate()

    frames = iter([0.1, 0.2, 0.9])
    assert engine.contains_speech(np.zeros(512 * 3, dtype=np.float32), vad=lambda frame: next(frames))
    assert not engine.contains_speech(np.zeros(512 * 3, dtype=np.float32), vad=lambda frame: 0.2)


@pytest.mark.skipif(not __import__("os").environ.get("DICTATION_REAL_MODELS"),
                    reason="downloads real speech models; set DICTATION_REAL_MODELS=1 and DICTATION_SAMPLE to a "
                           "16 kHz .npy recording of the JFK 'ask not' line")
@pytest.mark.parametrize("name", ["parakeet-v2", "parakeet-v3", "whisper"])
def test_real_models_transcribe_speech(name):
    import os
    from dataclasses import replace

    from dictation import engine
    from dictation.text import Formatter

    audio = np.load(os.environ["DICTATION_SAMPLE"]).astype(np.float32)
    cfg = replace(config.Config(), engine=name, model="base.en", device="cpu", compute_type="int8")
    model = engine.create(cfg)
    text = model.transcribe(audio)
    words = Formatter("spoken", {}, {}, {}).format(text).lower().split()
    assert words[:5] == ["and", "so", "my", "fellow", "americans"] and words[-3:] == ["for", "your", "country"]
    assert model.transcribe(np.zeros(32_000, dtype=np.float32)).strip() == ""  # silence gives nothing
    assert model.transcribe(np.zeros(1_600, dtype=np.float32)).strip() == ""


def test_parakeet_falls_back_when_the_graphics_card_will_not_start(monkeypatch):
    from dataclasses import replace

    from dictation import config, engine

    class Session:
        def __init__(self, providers):
            self._providers = providers

        def get_providers(self):
            return self._providers

    class Model:
        def __init__(self, providers):
            self.asr = type("Asr", (), {})()
            self.asr._encoder = Session(providers)

        def recognize(self, audio, sample_rate):
            return "ok"

    loaded = []

    def load(name, quantization, providers):
        loaded.append((quantization, providers[0]))
        return Model(["CPUExecutionProvider"] if broken[0] else providers)

    monkeypatch.setattr(engine.ParakeetEngine, "_providers",
                        staticmethod(lambda wanted: (["CUDAExecutionProvider", "CPUExecutionProvider"], "cuda")))
    monkeypatch.setattr(engine.ParakeetEngine, "_prepare_gpu", staticmethod(lambda: None))
    cfg = replace(config.Config(), engine="parakeet-v2", device="cuda")
    broken = [False]
    working = engine.ParakeetEngine(cfg, load=load, speech=lambda audio: True)
    assert (working.device, working.provider) == ("cuda", "CUDAExecutionProvider") and loaded == [(None, "CUDAExecutionProvider")]
    broken[0], loaded[:] = True, []
    fallen = engine.ParakeetEngine(cfg, load=load, speech=lambda audio: True)
    assert (fallen.device, fallen.provider) == ("cpu", "CPUExecutionProvider")
    assert loaded == [(None, "CUDAExecutionProvider"), ("int8", "CPUExecutionProvider")]  # compact files for the processor
    assert engine.session_providers(object()) == []


def test_benchmark_times_each_engine_and_reports_honestly(tmp_path):
    import wave
    from dataclasses import replace

    from dictation import benchmark, config

    cfg = replace(config.Config(), device="cuda")
    assert benchmark.plan(cfg) == [("whisper", "cuda"), ("parakeet-v2", "cuda"), ("parakeet-v2", "cpu")]
    assert benchmark.plan(replace(cfg, device="cpu")) == [("whisper", "cpu"), ("parakeet-v2", "cpu")]

    ticks = iter(range(1000))
    made = []

    class Fake:
        def __init__(self, cfg):
            made.append((cfg.engine, cfg.device, cfg.compute_type))
            if cfg.engine == "whisper":
                raise RuntimeError("no card")
            self.device, self.provider = "cpu", "CPUExecutionProvider"  # could not use the GPU

        def transcribe(self, audio):
            return "hello"

    results = benchmark.run(cfg, np.zeros(32_000, dtype=np.float32), create=Fake, clock=lambda: next(ticks))
    assert made == [("whisper", "cuda", "float16"), ("parakeet-v2", "cuda", "float16"), ("parakeet-v2", "cpu", "int8")]
    assert "no card" in results[0]["error"] and results[1]["typical_s"] == 1 and results[1]["text"] == "hello"
    text = benchmark.as_text(results, 2.0)
    assert "FAILED: RuntimeError: no card" in text and "NOT the graphics card" in text and "'hello'" in text
    assert text.count("NOT the graphics card") == 1  # the processor row is what was asked for

    path = tmp_path / "clip.wav"
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(2), wav.setsampwidth(2), wav.setframerate(48_000)
        wav.writeframes((np.ones((48_000, 2)) * 16384).astype(np.int16).tobytes())
    audio = benchmark.load_audio(path)
    assert len(audio) == 16_000 and abs(float(audio.mean()) - 0.5) < 0.01
    report = tmp_path / "benchmark.txt"
    said = []


def test_hardware_detection_and_advice():
    from dataclasses import replace

    from dictation import config, diagnose, hardware

    assert hardware.parse_nvidia("NVIDIA GeForce RTX 5080, 16303\nNVIDIA GeForce GTX 1650, 4096\n\nnonsense\n") == [
        ("NVIDIA GeForce RTX 5080", 16303), ("NVIDIA GeForce GTX 1650", 4096)]
    lspci = ("00:02.0 VGA compatible controller: Intel Corporation UHD Graphics 630\n"
             "00:1f.3 Audio device: Intel Corporation Cannon Lake PCH cAVS\n"
             "01:00.0 3D controller: NVIDIA Corporation GA106M\n"
             "00:14.0 USB controller: Intel Corporation USB 3.1 xHCI Host Controller\n")
    assert hardware.parse_cards(lspci) == ["Intel Corporation UHD Graphics 630"]
    assert hardware.parse_cards("NVIDIA GeForce RTX 5080\r\nAMD Radeon(TM) Graphics\r\n") == ["AMD Radeon(TM) Graphics"]

    asked = []

    def output(command):
        asked.append(command[0])
        return "NVIDIA GeForce RTX 5080, 16303\n" if command[0] == "nvidia-smi" else ""

    found = hardware.detect(output=output, gpu_ready=lambda: True)
    assert found.nvidia == [("NVIDIA GeForce RTX 5080", 16303)] and found.gpu_ready and found.cores >= 1
    assert asked[0] == "nvidia-smi" and len(asked) == 2
    assert not hardware.detect(output=lambda command: "", gpu_ready=lambda: True).gpu_ready  # no card, nothing to start
    assert hardware._output(["no-such-program-anywhere"]) == ""

    Hardware = hardware.Hardware
    advice = hardware.recommend(found)
    assert advice.settings() == {"engine": "whisper", "device": "cuda", "compute_type": "float16"}
    old = hardware.recommend(Hardware(nvidia=[("NVIDIA GeForce GTX 1660", 6144)], gpu_ready=True, cores=8))
    assert old.settings()["compute_type"] == "int8" and old.engine == "whisper"
    no_driver = hardware.recommend(Hardware(nvidia=[("NVIDIA GeForce RTX 4070", 12288)], gpu_ready=False, cores=8))
    assert (no_driver.engine, no_driver.device) == ("parakeet-v2", "cpu") and "driver" in no_driver.reasons[0]
    small = hardware.recommend(Hardware(nvidia=[("NVIDIA GeForce MX150", 2048)], gpu_ready=True, cores=4))
    assert small.engine == "parakeet-v2" and "too little memory" in small.reasons[0]
    laptop = hardware.recommend(Hardware(cores=2), language="de")
    assert laptop.settings() == {"engine": "parakeet-v3", "device": "cpu", "compute_type": "int8"}
    assert any("2 processor core" in reason for reason in laptop.reasons)
    text = hardware.describe(Hardware(other_cards=["Intel UHD"], cores=4, memory_gb=15.6), hardware.recommend(Hardware(cores=4)))
    assert "NVIDIA card: none found" in text and "Other graphics: Intel UHD" in text and "16 GB" in text

    cfg = config.Config()  # Whisper on an NVIDIA card
    status, _, detail = diagnose._hardware(cfg, detect=lambda: Hardware(cores=8))
    assert status == diagnose.WARN and "Parakeet, English on the processor would suit it better" in detail
    assert diagnose._hardware(cfg, detect=lambda: found)[0] == diagnose.OK
    assert diagnose._hardware(replace(cfg, engine="parakeet-v2", device="cpu"), detect=lambda: Hardware(cores=8))[0] == diagnose.OK


def test_press_once_mode_types_one_phrase_then_stops():
    rig = _Rig(mode="pause")
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.say()
    rig.wait(ctl.READY)  # stopped by itself at the pause
    assert len(rig.typed) == 1 and rig.recorder.sink is None
    rig.listeners[0].press(STOP)  # the next press starts again, whatever the key hook calls it
    rig.wait(ctl.RECORDING)
    rig.say()
    rig.wait(ctl.READY)
    assert len(rig.typed) == 2
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    rig.listeners[0].press(STOP)  # pressed again before speaking: just stops
    rig.wait(ctl.READY)
    assert len(rig.typed) == 2
    rig.controller.quit()


def test_short_phrases_can_lose_their_full_stop():
    from dictation.text import drop_short_stop

    assert drop_short_stop(" John Smith.") == " John Smith"
    assert drop_short_stop("One two three four.") == "One two three four"
    assert drop_short_stop("One two three four five.") == "One two three four five."  # a real sentence
    assert drop_short_stop("Really?") == "Really?" and drop_short_stop("Wait...") == "Wait..."
    assert drop_short_stop("") == "" and drop_short_stop(".") == ""

    heard = ["John Smith.", "This is a longer sentence.", "Scratch that."]
    rig = _Rig(engine_factory=lambda cfg: _FakeEngine(heard), mode="continuous", short_phrase_stop=False)
    rig.wait(ctl.READY)
    rig.listeners[0].press(START)
    rig.wait(ctl.RECORDING)
    for _ in heard:
        rig.say()
    rig.until(lambda: len(rig.typed) == 3)
    assert rig.typed[0].strip() == "John Smith" and rig.typed[0][0] == "J"  # capital kept
    assert rig.typed[1].strip() == "This is a longer sentence."
    assert rig.typed[2] == "\b" * len(rig.typed[1])  # commands are still obeyed
    rig.controller.quit()

    kept = _Rig(engine_factory=lambda cfg: _FakeEngine(["John Smith."]), mode="continuous")  # the default
    kept.wait(ctl.READY)
    kept.listeners[0].press(START)
    kept.wait(ctl.RECORDING)
    kept.say()
    kept.until(lambda: len(kept.typed) == 1)
    assert kept.typed[0].strip() == "John Smith."
    kept.controller.quit()


def test_typing_delay(monkeypatch):
    from dataclasses import replace

    typed, waits = [], []
    ctl.type_slowly("Hi\b", typed.append, 0.01, sleep=waits.append)
    assert typed == ["H", "i", "\b"] and waits == [0.01] * 3

    class Keys:
        @staticmethod
        def type_text(text):
            typed.append(text)

    monkeypatch.setattr(ctl, "_keys", lambda: Keys)
    monkeypatch.setattr(ctl.time, "sleep", waits.append)
    typed.clear(), waits.clear()
    ctl._configure_input(config.Config())  # off by default: one piece, no waiting
    ctl._default_typer("Hello")
    assert typed == ["Hello"] and waits == []
    ctl._configure_input(replace(config.Config(), typing_delay_enabled=True, typing_delay_ms=20))
    ctl._default_typer("Hey")
    assert typed[1:] == ["H", "e", "y"] and waits == [0.02] * 3
    ctl._configure_input(config.Config())
    assert ctl._typing_delay == 0

    with pytest.raises(ValueError):
        replace(config.Config(), typing_delay_ms=0).validate()
    with pytest.raises(ValueError):
        replace(config.Config(), status_window_pos=[1]).validate()


def test_startup_waits_for_a_drive_that_may_be_locked():
    assert startup.on_other_drive(r"E:\Github\Dictation\.venv\Scripts\pythonw.exe", "C:")
    assert not startup.on_other_drive(r"c:\Program Files\Dictation\Dictation.exe", "C:")
    assert not startup.on_other_drive("/usr/bin/python3", "C:")
    text = startup.wait_script(r"E:\it's\pythonw.exe", r"E:\it's\Dictation.pyw", r"E:\it's")
    assert r"$exe = 'E:\it''s\pythonw.exe'" in text and "Test-Path -LiteralPath $exe" in text
    assert "Start-Sleep" in text and "Start-Process" in text
    assert startup.waiting_command(Path(r"C:\x\s.ps1")).endswith(r'-File "C:\x\s.ps1"')


@pytest.mark.skipif(sys.platform != "win32", reason="runs real PowerShell")
def test_the_waiting_script_really_starts_the_program(tmp_path):
    import subprocess
    import time

    folder = tmp_path / "it's here"  # a space and an apostrophe in the path
    folder.mkdir()
    marker = folder / "started.txt"
    launcher = folder / "launch.py"
    launcher.write_text("import os, pathlib\npathlib.Path('started.txt').write_text(os.getcwd())\n")
    script = folder / "start.ps1"
    script.write_text(startup.wait_script(sys.executable, str(launcher), str(folder)), encoding="utf-8-sig")
    subprocess.run(startup.waiting_command(script), check=True, timeout=60)
    for _ in range(100):
        if marker.exists() and marker.read_text():
            break
        time.sleep(0.1)
    assert Path(marker.read_text()) == folder


def test_numbers_as_digits_or_roman_numerals():
    from dictation import numbers

    d = lambda text: numbers.convert(text, "digits", "word")  # noqa: E731
    r = lambda text: numbers.convert(text, "roman", "word")  # noqa: E731
    assert numbers.convert("I saw three clients.", "auto", "word") == "I saw three clients."  # setting off
    assert d("I saw three clients today.") == "I saw 3 clients today."
    assert d("Twenty-three came, and one hundred and five left.") == "23 came, and 105 left."
    assert d("two thousand five hundred and a hundred more") == "2500 and 100 more"
    assert d("one, two, three") == "1, 2, 3"  # punctuation ends each number
    assert d("in nineteen ninety nine and twenty twenty six") == "in 1999 and 2026"
    assert d("three point one four dollars") == "3.14 dollars"
    assert d("zero risk, fifteen hundred") == "0 risk, 1500"
    assert d("No one knows which one of the two it was.") == "No one knows which one of the 2 it was."
    assert d("I have one.") == "I have 1."
    assert d("Session 25 stays as it is") == "Session 25 stays as it is"
    # the literal word: the number as a word, however the speech model wrote it
    assert d("Word three people and word 3 more, word twenty five.") == "Three people and three more, twenty five."
    assert d("word comma") == "word comma"  # left for the punctuation step
    assert numbers.convert("word three", "digits", "") == "word 3"  # literal word switched off

    assert r("Chapter three, page 12.") == "Chapter III, page XII."
    assert r("in nineteen ninety nine") == "in MCMXCIX"
    assert r("zero risk and three point five and five thousand") == "zero risk and three point five and 5000"
    assert r("word three and word 4") == "three and four"
    assert r("$25 and 10:30 and 3rd") == "$25 and 10:30 and 3rd"
    assert [numbers.roman(n) for n in (4, 9, 14, 40, 90, 400, 3999)] == ["IV", "IX", "XIV", "XL", "XC", "CD", "MMMCMXCIX"]
    assert numbers.words(1250) == "one thousand two hundred and fifty" and numbers.words(21) == "twenty-one"


def test_numbers_work_with_shortcuts_and_spoken_punctuation():
    f = Formatter("auto", shortcuts={"note three": "Reviewed plan 3."}, literal_word="word", numbers="digits")
    assert f.format("Add note three and four more.") == "Add Reviewed plan 3. and 4 more. "
    f = Formatter("spoken", literal_word="word", numbers="digits")
    assert f.format("Three people comma word three comma word comma full stop") == "3 people, three, comma. "
    f = Formatter("both", literal_word="word", numbers="roman")
    assert f.format("Chapter three comma page 12.") == "Chapter III, page XII. "
    assert Formatter("auto").format("three people") == "three people "  # off unless chosen
    with pytest.raises(ValueError):
        config.Config(numbers="binary").validate()
