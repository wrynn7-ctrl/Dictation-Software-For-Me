"""Speech recognition engines. Others can be added behind the same interface."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Protocol

import numpy as np

from .config import Config
from .text import SPOKEN_PROMPT


class Engine(Protocol):
    def transcribe(self, audio: np.ndarray) -> str:
        """Transcribe 16 kHz mono float32 audio to text."""


_PRELOAD = ("cublasLt64_12.dll", "cublas64_12.dll", "cudnn64_9.dll")  # dependency order


def _add_nvidia_dlls() -> list[Path]:
    """Make the pip-installed NVIDIA libraries (cuBLAS, cuDNN) loadable on Windows.

    Returns the folders found, so a failure can say whether they are missing.
    """
    if sys.platform == "linux":
        return _add_nvidia_libs_linux()
    if sys.platform != "win32":
        return []
    import ctypes

    dirs = [d for site in map(Path, sys.path) for d in site.glob("nvidia/*/bin")]
    for bin_dir in dirs:
        os.add_dll_directory(str(bin_dir))
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}"
    # Loading by full path makes later lookups by bare name succeed regardless
    # of how Windows is configured to search for DLLs.
    for name in _PRELOAD:
        for bin_dir in dirs:
            if (bin_dir / name).exists():
                try:
                    ctypes.WinDLL(str(bin_dir / name))
                except OSError as exc:
                    print(f"WARNING: found {bin_dir / name} but could not load it: {exc}")
                break
    return dirs


def linux_load_order(names: list[str]) -> list[str]:
    """cuBLAS before cuDNN, and each library's core before its parts."""
    rank = lambda n: (0 if n.startswith("libcublasLt") else 1 if n.startswith("libcublas") else  # noqa: E731
                      2 if n.startswith("libcudnn.so") else 3, n)
    wanted = [n for n in names if n.startswith(("libcublas", "libcudnn")) and n.endswith((".so.12", ".so.9"))]
    return sorted(wanted, key=rank)


def _add_nvidia_libs_linux() -> list[Path]:
    """Load the pip-installed NVIDIA libraries by full path, so they are found
    without setting LD_LIBRARY_PATH. Does nothing if they are installed system-wide instead."""
    import ctypes

    dirs = [d for site in map(Path, sys.path) for d in site.glob("nvidia/*/lib")]
    for lib_dir in dirs:
        for name in linux_load_order([p.name for p in lib_dir.iterdir()]):
            try:
                ctypes.CDLL(str(lib_dir / name), mode=ctypes.RTLD_GLOBAL)
            except OSError as exc:
                print(f"WARNING: found {lib_dir / name} but could not load it: {exc}")
    return dirs


def _gpu_help(dirs: list[Path]) -> str:
    if sys.platform == "linux":
        if dirs:
            return f"         NVIDIA library folders found: {', '.join(map(str, dirs))}\n"
        return ("         The NVIDIA libraries are not installed in this Python environment.\n"
                "         Run: pip install -r requirements-gpu-linux.txt   (and check nvidia-smi works)\n")
    if sys.platform != "win32":
        return ""
    if not dirs:
        return (
            "         The NVIDIA libraries are not installed in this Python environment"
            f" ({sys.prefix}).\n"
            "         Activate the .venv and run: pip install -r requirements.txt\n"
        )
    found = ", ".join(str(d) for d in dirs)
    return f"         NVIDIA library folders found: {found}\n"


class FasterWhisperEngine:
    def __init__(self, cfg: Config):
        dll_dirs = _add_nvidia_dlls()
        from faster_whisper import WhisperModel

        self.cfg = cfg
        self.device = cfg.device
        try:
            self.model = WhisperModel(cfg.model, device=cfg.device, compute_type=cfg.compute_type)
            self._run(np.zeros(16_000, dtype=np.float32), vad=False)  # warm up; surfaces GPU errors now
        except Exception as exc:
            if cfg.device == "cpu":
                raise
            print(
                f"WARNING: could not use the GPU ({exc}).\n{_gpu_help(dll_dirs)}"
                "         Falling back to the CPU, which is much slower."
            )
            self.device = "cpu"
            self.model = WhisperModel(cfg.model, device="cpu", compute_type="int8")

    def _run(self, audio: np.ndarray, vad: bool, language=None, punctuation=None, vocabulary=None) -> str:
        cfg = self.cfg
        language = cfg.language if language is None else language
        punctuation = cfg.punctuation if punctuation is None else punctuation
        vocabulary = cfg.vocabulary if vocabulary is None else vocabulary
        segments, _ = self.model.transcribe(
            audio,
            language=language or None,
            beam_size=cfg.beam_size,
            vad_filter=vad,  # drops silence, which otherwise causes invented text
            condition_on_previous_text=False,
            initial_prompt=SPOKEN_PROMPT if punctuation == "spoken" else None,
            hotwords=", ".join(vocabulary) or None,  # nudges the model toward these words
        )
        return "".join(segment.text for segment in segments)

    def transcribe(self, audio: np.ndarray, language=None, punctuation=None, vocabulary=None) -> str:
        """The three options default to the settings; the server passes each device's own."""
        return self._run(audio, True, language, punctuation, vocabulary)
