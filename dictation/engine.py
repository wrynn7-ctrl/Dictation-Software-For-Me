"""Speech recognition engines. Others can be added behind the same interface."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol

import numpy as np

from .config import Config


class Engine(Protocol):
    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe 16 kHz mono float32 audio to text."""


def _add_nvidia_dlls() -> None:
    """Make the pip-installed NVIDIA libraries (cuBLAS, cuDNN) loadable on Windows."""
    if sys.platform != "win32":
        return
    for site in map(Path, sys.path):
        for bin_dir in site.glob("nvidia/*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"


class FasterWhisperEngine:
    def __init__(self, cfg: Config):
        _add_nvidia_dlls()
        from faster_whisper import WhisperModel

        self.cfg = cfg
        self.device = cfg.device
        try:
            self.model = WhisperModel(cfg.model, device=cfg.device, compute_type=cfg.compute_type)
            self._run(np.zeros(16_000, dtype=np.float32), vad=False)  # warm up; surfaces GPU errors now
        except Exception as exc:
            if cfg.device == "cpu":
                raise
            print(f"WARNING: could not use the GPU ({exc}).\n         Falling back to the CPU, which is much slower.")
            self.device = "cpu"
            self.model = WhisperModel(cfg.model, device="cpu", compute_type="int8")

    def _run(self, audio: np.ndarray, vad: bool) -> str:
        segments, _ = self.model.transcribe(
            audio,
            language=self.cfg.language or None,
            beam_size=self.cfg.beam_size,
            vad_filter=vad,  # drops silence, which otherwise causes invented text
            condition_on_previous_text=False,
        )
        return "".join(segment.text for segment in segments)

    def transcribe(self, audio: np.ndarray) -> str:
        return self._run(audio, vad=True)
