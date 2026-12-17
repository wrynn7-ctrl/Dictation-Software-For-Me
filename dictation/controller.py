"""The dictation engine room: owns the model, microphone and hotkey.

Runs on its own thread and reports through callbacks, so the same code drives
both the tray app and the console mode. Hardware pieces can be replaced with
fakes for testing.
"""
from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from . import hotkey
from . import macros as macros_mod
from .audio import SAMPLE_RATE, Recorder
from .config import Config
from .text import Formatter, drop_short_stop, match_command

MIN_SECONDS = 0.3  # shorter clips are accidental key taps

HISTORY = 50  # phrases "scratch that" can step back through

LOADING, OFF, READY, RECORDING, TRANSCRIBING, SLEEPING, ERROR = (
    "loading", "off", "ready", "recording", "transcribing", "sleeping", "error",
)


def _default_engine(cfg: Config):
    from . import edition

    if cfg.server_enabled and edition.NETWORKED:
        from .remote import RemoteEngine

        return RemoteEngine(cfg)
    from .engine import create

    return create(cfg)


def _keys():
    """The module that types into the active window on this system."""
    import sys

    if sys.platform == "win32":
        from . import typer

        return typer
    from . import linux_input

    return linux_input


_typing_delay = 0.0  # seconds to wait after each character; 0 = type at full speed


def type_slowly(text: str, type_text, delay: float, sleep=None) -> None:
    """Type one character at a time with a wait after each, for programs that drop letters."""
    for ch in text:
        type_text(ch)
        (sleep or time.sleep)(delay)


def _configure_input(cfg: Config) -> None:
    import sys

    global _typing_delay
    _typing_delay = cfg.typing_delay_ms / 1000 if cfg.typing_delay_enabled else 0.0
    if sys.platform == "linux" and cfg.linux_text == "paste":
        _typing_delay = 0.0  # pasted text arrives in one piece; there is nothing to slow down

    if sys.platform == "linux":
        from . import linux_input

        linux_input.configure(cfg)


def _default_typer(text: str) -> None:
    if _typing_delay > 0:
        type_slowly(text, _keys().type_text, _typing_delay)
    else:
        _keys().type_text(text)


def _default_macro_runner(steps: list[dict]) -> None:
    type_text, press_keys = _default_typer, _keys().press_keys
    macros_mod.run(steps, type_text=type_text, press_keys=press_keys)


def _default_vad():
    from .vad import SileroVad

    return SileroVad()


def _default_beep(freq: int) -> None:
    from .desktop import beep

    beep(freq)


class Controller:
    def __init__(
        self,
        cfg: Config,
        *,
        on_state: Callable[[str], None] = lambda state: None,
        on_notice: Callable[[str], None] = print,
        on_phrase: Callable[[str, float, float], None] = lambda text, audio_s, took_s: None,
        on_request: Callable[[str, str], None] | None = None,  # ("correct" | "add_word", last phrase)
        on_heard: Callable[[str, str], None] = lambda transcript, outcome: None,  # for "What it heard"
        engine_factory: Callable[[Config], object] = _default_engine,
        recorder_factory: Callable[[Config], object] = lambda cfg: Recorder(
            device=cfg.input_device, keep_open=cfg.keep_mic_open
        ),
        typer: Callable[[str], None] = _default_typer,
        listen=hotkey.listen,
        beep: Callable[[int], None] = _default_beep,
        vad_factory: Callable[[], Callable] = _default_vad,
        macros: list[dict] | None = None,  # already verified by MacroStore
        macro_runner: Callable[[list[dict]], None] = _default_macro_runner,
    ):
        self.cfg = cfg
        _configure_input(cfg)
        self.state = LOADING
        self._on_state, self._on_notice, self._on_phrase = on_state, on_notice, on_phrase
        self._on_request = on_request
        self._on_heard = on_heard
        self._suspended = False  # a correction box is open: ignore the hotkey and microphone
        self._macros = list(macros or [])
        self._macro_runner = macro_runner
        self._engine_factory, self._typer, self._listen, self._beep = engine_factory, typer, listen, beep
        self._recorder_factory = recorder_factory
        self._recorder = recorder_factory(cfg)
        self._formatter = self._make_formatter(cfg)
        self._commands: queue.Queue[tuple] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="dictation", daemon=True)
        self._engine = None
        self._listener = None
        self._recording = False
        self._vad_factory = vad_factory
        self._segmenter = None  # set while listening in continuous mode
        self._asleep = False
        self._typed: list[tuple[str, bool]] = []  # (text, formatter state before it)

    # -- called from any thread ---------------------------------------------
    def start(self) -> None:
        self._thread.start()

    def set_enabled(self, enabled: bool) -> None:
        self._commands.put(("enable", enabled))

    def set_mode(self, mode: str) -> None:
        self._commands.put(("mode", mode))

    def apply_config(self, cfg: Config) -> None:
        """Switch to new settings; the model is reloaded only if it changed."""
        self._commands.put(("config", cfg))

    def set_macros(self, macros: list[dict]) -> None:
        """Replace the macros in use (only ever called with a verified list)."""
        self._commands.put(("macros", list(macros)))

    def correct(self, old: str, new: str) -> None:
        """Replace the last phrase typed (if it is still `old`) with `new`."""
        self._commands.put(("correct", old, new))

    def resume(self) -> None:
        """The correction or add-word box has closed."""
        self._commands.put(("resume",))

    def quit(self, timeout: float | None = 5.0) -> None:
        self._commands.put(("quit",))
        if self._thread.is_alive():
            self._thread.join(timeout)

    def is_alive(self) -> bool:
        return self._thread.is_alive()

    # -- worker thread --------------------------------------------------------
    def _set(self, state: str) -> None:
        self.state = state
        self._on_state(state)

    def _run(self) -> None:
        if self._load_engine():
            self._enable()

        while True:
            command = self._commands.get()
            if command[0] == "quit":
                break
            if self._engine is None and command[0] != "config":
                continue  # model failed to load; only new settings or quitting can help
            try:
                self._handle(command)
            except Exception as exc:
                self._on_notice(f"Dictation error: {exc}")
        self._disable()

    def _load_engine(self) -> bool:
        self._set(LOADING)
        self._engine = None
        try:
            self._engine = self._engine_factory(self.cfg)
            if hasattr(self._engine, "on_notice"):
                self._engine.on_notice = self._on_notice
        except Exception as exc:
            what = "Could not use the dictation server" if self.cfg.server_enabled else "Could not load the speech model"
            self._on_notice(f"{what}: {exc}")
            self._set(ERROR)
            return False
        device = getattr(self._engine, "device", self.cfg.device)
        if device != self.cfg.device:
            self._on_notice("The graphics card could not be used; running on the processor, which is much slower. "
                            "Settings > Advanced > \"Detect this computer's hardware\" can suggest a quicker setup.")
        return True

    @staticmethod
    def _make_formatter(cfg: Config) -> Formatter:
        return Formatter(
            cfg.punctuation, cfg.spoken_commands, cfg.shortcuts, cfg.replacements,
            literal_word=cfg.literal_word if cfg.literal_word_enabled else "", numbers=cfg.numbers,
        )

    def _apply_config(self, cfg: Config) -> None:
        old, was_off = self.cfg, self.state == OFF
        engine = ("engine", "model", "device", "compute_type", "server_enabled", "server_url", "server_device_id")
        restart = ("hotkey", "mode", "input_device", "keep_mic_open", "linux_hotkey") + engine
        _configure_input(cfg)
        if self._engine is not None and all(getattr(old, f) == getattr(cfg, f) for f in restart):
            # Only wording changed (vocabulary, shortcuts, commands…): carry on listening.
            self.cfg = cfg
            capitalize = self._formatter.snapshot()
            self._formatter = self._make_formatter(cfg)
            self._formatter.restore(capitalize)
            if hasattr(self._engine, "cfg"):
                self._engine.cfg = cfg
            return
        self._disable()
        self.cfg = cfg
        self._formatter = self._make_formatter(cfg)
        self._recorder = self._recorder_factory(cfg)
        model_changed = any(getattr(old, f) != getattr(cfg, f) for f in engine)
        if self._engine is None or model_changed:
            if not self._load_engine():
                return
        elif hasattr(self._engine, "cfg"):
            self._engine.cfg = cfg  # language, punctuation hint
        if was_off:
            self._set(OFF)
        else:
            self._enable()

    def _handle(self, command: tuple) -> None:
        kind = command[0]
        if kind == "config":
            self._apply_config(command[1])
        elif kind == "enable":
            if command[1] and self.state in (OFF, ERROR):
                self._enable()
            elif not command[1] and self.state not in (OFF, ERROR):
                self._disable()
                self._set(OFF)
        elif kind == "mode":
            self.cfg.mode = command[1]
            if self._listener is not None:  # restart the hotkey with the new mode
                self._disable()
                self._enable()
        elif kind == "macros":
            self._macros = command[1]
        elif kind == "resume":
            self._suspended = False
        elif kind == "correct":
            _, old, new = command
            if self._typed and self._typed[-1][0] == old and new != old:
                self._typer("\b" * len(old) + new)
                self._typed[-1] = (new, self._typed[-1][1])
        elif self._suspended:
            pass
        elif kind == "hotkey" and self._listener is not None:
            if self.cfg.mode in ("continuous", "pause"):  # every press flips listening on or off
                if self._segmenter is None:
                    self._start_listening()
                else:
                    self._stop_listening()
            elif command[1] == hotkey.START and not self._recording:
                self._start_recording()
            elif command[1] == hotkey.STOP and self._recording:
                self._finish_recording()
        elif kind == "audio" and self._segmenter is not None:
            for phrase in self._segmenter.feed(command[1]):
                if self._segmenter is None or self._suspended:  # a voice command just took over
                    break
                self._transcribe_and_act(phrase)
                if self.cfg.mode == "pause" and self._segmenter is not None:
                    self._stop_listening(type_rest=False)  # one phrase per press
                    break

    def _enable(self) -> None:
        try:
            if self.cfg.keep_mic_open:
                self._recorder.open()
            self._listener = self._listen(
                self.cfg.hotkey, self.cfg.mode, lambda action: self._commands.put(("hotkey", action))
            )
        except Exception as exc:
            self._disable()
            self._on_notice(f"Could not start dictation: {exc}")
            self._set(ERROR)
            return
        self._set(READY)

    def _disable(self) -> None:
        if self._listener is not None:
            self._listener.stop()
            self._listener = None
        if self._recording:
            self._recorder.stop()  # discard
            self._recording = False
        if self._segmenter is not None:
            self._recorder.stream_to(None)
            self._segmenter = None
        self._asleep = False
        self._suspended = False
        self._recorder.close()

    def _start_recording(self) -> None:
        self._recorder.start()
        self._recording = True
        self._set(RECORDING)
        if self.cfg.beep:
            self._beep(880)

    def _finish_recording(self) -> None:
        audio = self._recorder.stop()
        self._recording = False
        if self.cfg.beep:
            self._beep(660)
        if len(audio) / SAMPLE_RATE >= MIN_SECONDS:
            self._transcribe_and_act(audio)
        else:
            self._set(READY)

    # -- continuous mode ----------------------------------------------------------
    def _start_listening(self) -> None:
        from .vad import Segmenter

        self._segmenter = Segmenter(self._vad_factory(), pause_s=self.cfg.pause_seconds)
        self._asleep = False
        self._recorder.stream_to(lambda block: self._commands.put(("audio", block)))
        self._set(RECORDING)
        if self.cfg.beep:
            self._beep(880)

    def _stop_listening(self, type_rest: bool = True) -> None:
        self._recorder.stream_to(None)
        unfinished = self._segmenter.flush() if type_rest else None
        asleep, self._segmenter, self._asleep = self._asleep, None, False
        if self.cfg.beep:
            self._beep(660)
        if unfinished is not None and not asleep:
            self._transcribe_and_act(unfinished)  # type what was said before the key press
        self._set(READY)

    # -- from audio to action -------------------------------------------------------
    def _resting_state(self) -> str:
        if self._segmenter is None:
            return READY
        return SLEEPING if self._asleep else RECORDING

    def _transcribe_and_act(self, audio) -> None:
        transcript, outcome = "", "nothing"
        try:
            if not self._asleep:
                self._set(TRANSCRIBING)
            started = time.perf_counter()
            transcript = self._engine.transcribe(audio)
            took = time.perf_counter() - started
            outcome = self._act(transcript, len(audio) / SAMPLE_RATE, took)
        except Exception as exc:
            outcome = f"failed: {exc}"
            raise
        finally:
            if transcript.strip():
                self._on_heard(transcript.strip(), outcome)
            self._set(self._resting_state())

    def _act(self, transcript: str, audio_s: float, took: float) -> str:
        """Obey or type one transcribed phrase; returns a short note of what was done."""
        prefix = self.cfg.command_prefix if self.cfg.command_prefix_enabled else ""
        command = match_command(transcript, self.cfg.voice_commands, prefix)
        if self._asleep:
            if command != "wake":
                return "ignored (asleep)"
            self._asleep = False
            if self.cfg.beep:
                self._beep(880)
            return "command: wake"
        if command == "scratch":
            self._scratch()
        elif command == "sleep" and self._segmenter is not None:
            self._asleep = True
            if self.cfg.beep:
                self._beep(440)
        elif command == "stop" and self._segmenter is not None:
            self._stop_listening()
        elif command in ("correct", "add_word") and self._on_request is not None:
            if command == "add_word" or self._typed:
                self._suspended = True
                self._on_request(command, self._typed[-1][0] if self._typed else "")
        elif command is None and (macro := macros_mod.match(transcript, self._macros, prefix)):
            self._macro_runner(macro["steps"])
            return f"macro: {macro['phrase']}"
        else:  # ordinary words, or a command that does not apply right now
            before = self._formatter.snapshot()
            if not self.cfg.short_phrase_stop and self.cfg.punctuation != "spoken":
                transcript = drop_short_stop(transcript)
            text = self._formatter.format(transcript)
            self._on_phrase(text, audio_s, took)
            if text:
                self._typer(text)
                self._typed = (self._typed + [(text, before)])[-HISTORY:]
            return f"typed: {text.strip()}" if text.strip() else "typed"
        return f"command: {command}"

    def _scratch(self) -> None:
        """Delete the most recent phrase by pressing Backspace once per character."""
        if not self._typed:
            return
        text, before = self._typed.pop()
        self._typer("\b" * len(text))
        self._formatter.restore(before)
