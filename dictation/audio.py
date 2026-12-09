"""Microphone capture at the 16 kHz mono format the speech model expects."""
from __future__ import annotations

import threading
from collections import deque

import numpy as np

SAMPLE_RATE = 16_000
BLOCK = 1_600  # 0.1 s


class Recorder:
    """Collects microphone audio between start() and stop().

    With keep_open the input stream runs all the time and a short pre-roll is
    kept, so the first syllable is not lost if you speak as you press the key.
    """

    def __init__(self, device=None, keep_open: bool = True, preroll_s: float = 0.3):
        self.device = device
        self.keep_open = keep_open
        self._lock = threading.Lock()
        self._preroll: deque[np.ndarray] = deque(maxlen=max(1, round(preroll_s * SAMPLE_RATE / BLOCK)))
        self._chunks: list[np.ndarray] = []
        self._recording = False
        self._sink = None
        self._stream = None

    # -- stream handling (needs a real microphone) ------------------------
    def open(self) -> None:
        if self._stream is None:
            import sounddevice as sd

            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                blocksize=BLOCK, device=self.device, callback=self._callback,
            )
            self._stream.start()

    def close(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None

    def _callback(self, indata, frames, time, status) -> None:
        self.feed(indata[:, 0].copy())

    # -- buffering (pure logic) -------------------------------------------
    def feed(self, block: np.ndarray) -> None:
        sink = self._sink
        if sink is not None:
            sink(block)
            return
        with self._lock:
            if self._recording:
                self._chunks.append(block)
            else:
                self._preroll.append(block)

    def stream_to(self, sink) -> None:
        """Send every microphone block to `sink` (continuous mode); None stops."""
        if sink is not None and not self.keep_open:
            self.open()
        self._sink = sink
        if sink is None and not self.keep_open:
            self.close()

    def start(self) -> None:
        if not self.keep_open:
            self.open()
        with self._lock:
            self._chunks = list(self._preroll)
            self._preroll.clear()
            self._recording = True

    def stop(self) -> np.ndarray:
        with self._lock:
            self._recording = False
            chunks, self._chunks = self._chunks, []
        if not self.keep_open:
            self.close()
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)


def list_microphones() -> list[str]:
    """Names usable as `input_device`, for Windows' default audio system only
    (each microphone otherwise appears once per audio system)."""
    try:
        import sounddevice as sd

        api_index = sd.default.hostapi
        api_name = sd.query_hostapis(api_index)["name"]
        return [
            f"{d['name']}, {api_name}"
            for d in sd.query_devices()
            if d["max_input_channels"] > 0 and d["hostapi"] == api_index
        ]
    except Exception:
        return []
