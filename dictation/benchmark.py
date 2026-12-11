"""Times the speech engines on this computer: `python -m dictation --benchmark`.

Each engine transcribes the same recording several times; the report shows how
long it took, what hardware it really ran on, and the words it wrote.
"""
from __future__ import annotations

import gc
import statistics
import time
import wave
from dataclasses import replace
from pathlib import Path

import numpy as np

from .config import Config

RATE = 16_000
NAMES = {"whisper": "Whisper", "parakeet-v2": "Parakeet, English", "parakeet-v3": "Parakeet, 25 languages"}


def load_audio(path: Path) -> np.ndarray:
    """A .wav (16-bit) or .npy recording as 16 kHz mono floats."""
    if path.suffix.lower() == ".npy":
        return np.load(path).astype(np.float32)
    with wave.open(str(path), "rb") as wav:
        if wav.getsampwidth() != 2:
            raise ValueError("The recording must be a 16-bit .wav file.")
        rate, channels = wav.getframerate(), wav.getnchannels()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    samples = samples.reshape(-1, channels).mean(axis=1)
    if rate != RATE:
        wanted = np.arange(0, len(samples), rate / RATE)
        samples = np.interp(wanted, np.arange(len(samples)), samples)
    return samples.astype(np.float32)


def record(seconds: float, device=None) -> np.ndarray:
    import sounddevice as sd

    audio = sd.rec(int(seconds * RATE), samplerate=RATE, channels=1, dtype="float32", device=device)
    sd.wait()
    return audio[:, 0]


def plan(cfg: Config, engines=None) -> list[tuple[str, str]]:
    """(engine, device) pairs to time: each engine on the GPU if the settings use one, and Parakeet on the processor."""
    engines = engines or ["whisper", "parakeet-v2"]
    rows = [(name, cfg.device) for name in engines]
    if cfg.device != "cpu":
        rows += [(name, "cpu") for name in engines if name != "whisper"]
    return rows


def run(cfg: Config, audio: np.ndarray, rows=None, runs: int = 3, create=None, clock=time.perf_counter,
        progress=lambda text: None) -> list[dict]:
    if create is None:
        from .engine import create
    results = []
    for name, device in rows or plan(cfg):
        row = {"engine": name, "asked": device}
        progress(f"{NAMES.get(name, name)} on the {'processor' if device == 'cpu' else 'graphics card'}...")
        try:
            started = clock()
            engine = create(replace(cfg, engine=name, device=device,
                                    compute_type="int8" if device == "cpu" else cfg.compute_type))
            row["load_s"] = clock() - started
            row["device"] = getattr(engine, "device", device)
            row["detail"] = getattr(engine, "provider", "")
            times = []
            for _ in range(runs):
                started = clock()
                row["text"] = engine.transcribe(audio)
                times.append(clock() - started)
            row["best_s"], row["typical_s"] = min(times), statistics.median(times)
            del engine
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        gc.collect()  # hand the graphics memory back before the next engine loads
        results.append(row)
    return results


def as_text(results: list[dict], audio_s: float) -> str:
    from . import __version__

    lines = [f"Dictation {__version__} speed test, recording of {audio_s:.1f} seconds", ""]
    for row in results:
        asked = "processor" if row["asked"] == "cpu" else "graphics card"
        title = f"{NAMES.get(row['engine'], row['engine'])}, {asked}"
        if "error" in row:
            lines += [title, f"  FAILED: {row['error']}", ""]
            continue
        ran = "processor" if row["device"] == "cpu" else "graphics card"
        if row.get("detail"):
            ran += f" ({row['detail']})"
        if row["device"] != row["asked"]:
            ran += "  <-- NOT the graphics card; this row is a processor result"
        lines += [title, f"  ran on:     {ran}",
                  f"  to load:    {row['load_s']:.1f} s (includes any download the first time)",
                  f"  to write:   {row['typical_s']:.2f} s typical, {row['best_s']:.2f} s best "
                  f"({audio_s / max(row['typical_s'], 1e-6):.0f} times faster than speaking)",
                  f"  wrote:      {row.get('text', '')!r}", ""]
    return "\n".join(lines)


def main(cfg: Config, recording: Path | None, report: Path, say=print, seconds: float = 10.0) -> int:
    if recording:
        audio = load_audio(recording)
    else:
        say(f"Speak for {seconds:.0f} seconds after the beep. Dictate the way you normally would.")
        from . import desktop

        desktop.beep(880)
        audio = record(seconds, cfg.input_device)
        desktop.beep(440)
    say("Timing the engines. The first time, the Parakeet files are downloaded (about 3 GB in all).")
    results = run(cfg, audio, progress=say)
    text = as_text(results, len(audio) / RATE)
    report.write_text(text + "\n", encoding="utf-8")
    say("\n" + text)
    say(f"Saved to {report}")
    return 1 if any("error" in row for row in results) else 0
