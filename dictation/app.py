"""Milestone 1: hotkey -> record -> transcribe -> type into the active window."""
from __future__ import annotations

import argparse
import queue
import sys
import time
from pathlib import Path

from . import config as config_mod
from . import hotkey
from .audio import SAMPLE_RATE, Recorder
from .text import Formatter

MIN_SECONDS = 0.3  # shorter clips are accidental key taps


def _beep(freq: int) -> None:
    import winsound

    winsound.Beep(freq, 60)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dictation", description="Local speech-to-text dictation")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    args = parser.parse_args(argv)

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0
    if sys.platform != "win32":
        print("Dictation currently runs on Windows only.")
        return 1

    path = args.config or config_mod.default_path()
    cfg = config_mod.load(path)
    hotkey.parse(cfg.hotkey)  # fail early on a bad hotkey
    print(f"Settings: {path}")

    from .engine import FasterWhisperEngine
    from .typer import type_text

    print(f"Loading model '{cfg.model}' (the first run downloads about 1.6 GB)...")
    engine = FasterWhisperEngine(cfg)
    print(f"Model ready on {engine.device.upper()}.")

    recorder = Recorder(device=cfg.input_device, keep_open=cfg.keep_mic_open)
    if cfg.keep_mic_open:
        recorder.open()

    actions: queue.Queue[str] = queue.Queue()
    listener = hotkey.listen(cfg.hotkey, cfg.mode, actions.put)
    verb = "Hold" if cfg.mode == "hold" else "Press"
    print(f"{verb} {cfg.hotkey} to dictate. Ctrl+C in this window to exit.")

    formatter = Formatter(cfg.punctuation, cfg.spoken_commands)
    recording = False
    try:
        while True:
            try:
                action = actions.get(timeout=0.2)  # timeout keeps Ctrl+C responsive
            except queue.Empty:
                continue
            if action == hotkey.START and not recording:
                recorder.start()
                recording = True
                if cfg.beep:
                    _beep(880)
            elif action == hotkey.STOP and recording:
                audio = recorder.stop()
                recording = False
                if cfg.beep:
                    _beep(660)
                seconds = len(audio) / SAMPLE_RATE
                if seconds < MIN_SECONDS:
                    continue
                started = time.perf_counter()
                text = formatter.format(engine.transcribe(audio))
                elapsed = time.perf_counter() - started
                print(f"[{seconds:.1f}s audio, {elapsed:.2f}s to transcribe] {text!r}")
                try:
                    type_text(text)
                except OSError as exc:
                    print(f"Could not type: {exc}")
    except KeyboardInterrupt:
        print("\nExiting.")
    finally:
        listener.stop()
        recorder.close()
    return 0
