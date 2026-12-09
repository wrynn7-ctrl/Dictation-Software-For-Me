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
from .audio import SAMPLE_RATE, Recorder
from .config import Config
from .text import Formatter, match_command

MIN_SECONDS = 0.3  # shorter clips are accidental key taps

HISTORY = 50  # phrases "scratch that" can step back through

LOADING, OFF, READY, RECORDING, TRANSCRIBING, SLEEPING, ERROR = (
    "loading", "off", "ready", "recording", "transcribing", "sleeping", "error",
)


def _default_engine(cfg: Config):
    from .engine import FasterWhisperEngine

    return FasterWhisperEngine(cfg)


def _default_typer(text: str) -> None:
    from .typer import type_text

    type_text(text)


def _default_vad():
    from .vad import SileroVad

    return SileroVad()


def _default_beep(freq: int) -> None:
    import winsound

    winsound.Beep(freq, 60)


class Controller:
    def __init__(
        self,
        cfg: Config,
        *,
        on_state: Callable[[str], None] = lambda state: None,
        on_notice: Callable[[str], None] = print,
        on_phrase: Callable[[str, float, float], None] = lambda text, audio_s, took_s: None,
        engine_factory: Callable[[Config], object] = _default_engine,
        recorder_factory: Callable[[Config], object] = lambda cfg: Recorder(
            device=cfg.input_device, keep_open=cfg.keep_mic_open
        ),
        typer: Callable[[str], None] = _default_typer,
        listen=hotkey.listen,
        beep: Callable[[int], None] = _default_beep,
        vad_factory: Callable[[], Callable] = _default_vad,
    ):
        self.cfg = cfg
        self.state = LOADING
        self._on_state, self._on_notice, self._on_phrase = on_state, on_notice, on_phrase
        self._engine_factory, self._typer, self._listen, self._beep = engine_factory, typer, listen, beep
        self._recorder_factory = recorder_factory
        self._recorder = recorder_factory(cfg)
        self._formatter = Formatter(cfg.punctuation, cfg.spoken_commands)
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
        except Exception as exc:
            self._on_notice(f"Could not load the speech model: {exc}")
            self._set(ERROR)
            return False
        device = getattr(self._engine, "device", self.cfg.device)
        if device != self.cfg.device:
            self._on_notice("The GPU could not be used; running on the CPU, which is much slower. See the log.")
        return True

    def _apply_config(self, cfg: Config) -> None:
        old, was_off = self.cfg, self.state == OFF
        self._disable()
        self.cfg = cfg
        self._formatter = Formatter(cfg.punctuation, cfg.spoken_commands)
        self._recorder = self._recorder_factory(cfg)
        model_changed = (old.model, old.device, old.compute_type) != (cfg.model, cfg.device, cfg.compute_type)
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
        elif kind == "hotkey" and self._listener is not None:
            if self.cfg.mode == "continuous":  # every press flips listening on or off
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
                if self._segmenter is None:  # a voice command just stopped listening
                    break
                self._transcribe_and_act(phrase)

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

    def _stop_listening(self) -> None:
        self._recorder.stream_to(None)
        unfinished = self._segmenter.flush()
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
        try:
            if not self._asleep:
                self._set(TRANSCRIBING)
            started = time.perf_counter()
            transcript = self._engine.transcribe(audio)
            took = time.perf_counter() - started
            command = match_command(transcript, self.cfg.voice_commands)
            if self._asleep:
                if command == "wake":
                    self._asleep = False
                    if self.cfg.beep:
                        self._beep(880)
                return
            if command == "scratch":
                self._scratch()
            elif command == "sleep" and self._segmenter is not None:
                self._asleep = True
                if self.cfg.beep:
                    self._beep(440)
            elif command == "stop" and self._segmenter is not None:
                self._stop_listening()
            elif command in (None, "sleep", "stop", "wake"):  # not a command here: ordinary words
                before = self._formatter.snapshot()
                text = self._formatter.format(transcript)
                self._on_phrase(text, len(audio) / SAMPLE_RATE, took)
                if text:
                    self._typer(text)
                    self._typed = (self._typed + [(text, before)])[-HISTORY:]
        finally:
            self._set(self._resting_state())

    def _scratch(self) -> None:
        """Delete the most recent phrase by pressing Backspace once per character."""
        if not self._typed:
            return
        text, before = self._typed.pop()
        self._typer("\b" * len(text))
        self._formatter.restore(before)
