"""Splitting a live microphone stream into phrases at the speaker's pauses."""
from __future__ import annotations

from collections import deque
from typing import Callable

import numpy as np

from .audio import SAMPLE_RATE

FRAME = 512  # samples per decision (32 ms), fixed by the Silero model
_CONTEXT = 64


class SileroVad:
    """Speech probability for one frame at a time, using the voice-activity
    model that ships inside faster-whisper (runs on the CPU, well under 1 ms)."""

    def __init__(self):
        from faster_whisper.vad import get_vad_model

        self._session = get_vad_model().session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(_CONTEXT, dtype=np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        data = np.concatenate([self._context, frame]).astype(np.float32)[None, :]
        out, self._h, self._c = self._session.run(None, {"input": data, "h": self._h, "c": self._c})
        self._context = frame[-_CONTEXT:]
        return float(np.ravel(out)[0])


class Segmenter:
    """Feed it microphone blocks; it hands back each finished phrase.

    A phrase starts when speech is detected (plus a little audio from just
    before, so the first sound is not clipped) and ends after `pause_s` of quiet.
    """

    def __init__(
        self,
        speech_prob: Callable[[np.ndarray], float],
        pause_s: float = 0.7,
        threshold: float = 0.5,
        preroll_s: float = 0.3,
        min_speech_s: float = 0.2,
        max_s: float = 30.0,
    ):
        per_second = SAMPLE_RATE / FRAME
        self._prob = speech_prob
        self._start_at = threshold
        self._stay_above = max(threshold - 0.15, 0.05)  # hysteresis: harder to start than to continue
        self._pause_frames = max(1, round(pause_s * per_second))
        self._min_speech_frames = max(1, round(min_speech_s * per_second))
        self._max_frames = round(max_s * per_second)
        self._preroll: deque[np.ndarray] = deque(maxlen=max(1, round(preroll_s * per_second)))
        self._pending = np.zeros(0, dtype=np.float32)  # samples not yet making a full frame
        self._frames: list[np.ndarray] = []
        self._in_speech = False
        self._speech_frames = 0
        self._quiet_frames = 0

    def feed(self, block: np.ndarray) -> list[np.ndarray]:
        phrases = []
        data = np.concatenate([self._pending, block])
        whole = len(data) - len(data) % FRAME
        self._pending = data[whole:]
        for start in range(0, whole, FRAME):
            phrase = self._frame(data[start:start + FRAME])
            if phrase is not None:
                phrases.append(phrase)
        return phrases

    def flush(self) -> np.ndarray | None:
        """End the current phrase now (listening was stopped mid-sentence)."""
        return self._finish() if self._in_speech else None

    def _frame(self, frame: np.ndarray) -> np.ndarray | None:
        prob = self._prob(frame)
        if not self._in_speech:
            if prob < self._start_at:
                self._preroll.append(frame)
                return None
            self._in_speech = True
            self._frames = list(self._preroll) + [frame]
            self._preroll.clear()
            self._speech_frames, self._quiet_frames = 1, 0
            return None
        self._frames.append(frame)
        if prob >= self._stay_above:
            self._speech_frames += 1
            self._quiet_frames = 0
        else:
            self._quiet_frames += 1
        if self._quiet_frames >= self._pause_frames or len(self._frames) >= self._max_frames:
            return self._finish()
        return None

    def _finish(self) -> np.ndarray | None:
        frames, enough = self._frames, self._speech_frames >= self._min_speech_frames
        self._frames, self._in_speech = [], False
        return np.concatenate(frames) if enough else None  # too short: a click or cough
