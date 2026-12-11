"""Finds out what this computer has and which speech settings suit it."""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field

MIN_GPU_MB = 3000  # Whisper's default model needs about 2 GB of graphics memory with room to spare
SLOW_CORES = 4


@dataclass
class Hardware:
    nvidia: list[tuple[str, int]] = field(default_factory=list)  # (name, memory in MB)
    other_cards: list[str] = field(default_factory=list)
    gpu_ready: bool = False  # the speech engine can actually start the NVIDIA card
    cores: int = 1
    processor: str = ""
    memory_gb: float = 0.0


@dataclass
class Advice:
    engine: str
    device: str
    compute_type: str
    reasons: list[str]

    def settings(self) -> dict:
        return {"engine": self.engine, "device": self.device, "compute_type": self.compute_type}


def _output(command: list[str], run=subprocess.run) -> str:
    """What a program prints, or '' if it is missing, fails or hangs."""
    if not shutil.which(command[0]):
        return ""
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}  # no console window flashing up
    try:
        done = run(command, capture_output=True, text=True, timeout=8, **flags)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def parse_nvidia(text: str) -> list[tuple[str, int]]:
    cards = []
    for line in text.splitlines():
        name, _, memory = line.rpartition(",")
        if name.strip() and memory.strip().isdigit():
            cards.append((name.strip(), int(memory.strip())))
    return cards


def parse_cards(text: str) -> list[str]:
    """Graphics card names from `lspci` or from PowerShell's list, without the NVIDIA ones."""
    names = []
    for line in text.splitlines():
        found = re.match(r"[0-9a-f:.]+ ([^:]+): (.+)", line)  # lspci: "00:02.0 VGA compatible controller: Intel ..."
        if found:
            if not any(kind in found[1] for kind in ("VGA", "3D", "Display")):
                continue
            line = found[2]
        name = line.strip()
        if name and "nvidia" not in name.lower() and name not in names:
            names.append(name)
    return names


def _memory_gb() -> float:
    try:
        if sys.platform == "win32":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in
                    ("total", "free", "page_total", "page_free", "virtual_total", "virtual_free", "extended")]

            status = Status(length=ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return status.total / 2 ** 30
        with open("/proc/meminfo") as info:
            return int(info.readline().split()[1]) / 2 ** 20
    except Exception:
        return 0.0


def _gpu_ready() -> bool:
    try:
        from .engine import _add_nvidia_dlls

        _add_nvidia_dlls()
        import ctranslate2

        return ctranslate2.get_cuda_device_count() > 0
    except Exception:
        return False


def detect(output=_output, gpu_ready=_gpu_ready) -> Hardware:
    nvidia = parse_nvidia(output(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]))
    if sys.platform == "win32":
        listed = output(["powershell", "-NoProfile", "-Command",
                         "(Get-CimInstance Win32_VideoController).Name"])
    else:
        listed = output(["lspci"])
    return Hardware(nvidia=nvidia, other_cards=parse_cards(listed), gpu_ready=bool(nvidia) and gpu_ready(),
                    cores=os.cpu_count() or 1, processor=platform.processor() or platform.machine(),
                    memory_gb=_memory_gb())


def recommend(hw: Hardware, language: str = "") -> Advice:
    english = language.strip().lower() in ("", "en")
    parakeet = "parakeet-v2" if english else "parakeet-v3"
    best = max(hw.nvidia, key=lambda card: card[1], default=None)
    if best and hw.gpu_ready and best[1] >= MIN_GPU_MB:
        # Older GTX cards are slow or wrong at half precision.
        old = "GTX" in best[0].upper()
        reasons = [f"{best[0]} can run Whisper, the most accurate engine and the one that can be taught words."]
        if old:
            reasons.append("This older card works best with the \"int8\" precision.")
        return Advice("whisper", "cuda", "int8" if old else "float16", reasons)
    reasons = []
    if best and not hw.gpu_ready:
        reasons.append(f"{best[0]} was found but could not be started. Install or update the NVIDIA driver, "
                       "restart, and detect again; until then the processor is used.")
    elif best:
        reasons.append(f"{best[0]} has too little memory ({best[1] / 1024:.0f} GB) for Whisper's default model.")
    elif hw.other_cards:
        reasons.append(f"{hw.other_cards[0]} cannot run Whisper, which needs an NVIDIA card.")
    else:
        reasons.append("No NVIDIA graphics card was found.")
    reasons.append("Parakeet is several times quicker than Whisper on a processor, with similar accuracy.")
    if not english:
        reasons.append(f"The 25-language Parakeet is suggested because the language is set to \"{language.strip()}\". "
                       "If it does not cover that language, use Whisper on the processor.")
    if hw.cores < SLOW_CORES:
        reasons.append(f"With {hw.cores} processor core(s), expect a noticeable wait after each phrase.")
    return Advice(parakeet, "cpu", "int8", reasons)


ENGINE_NAMES = {"whisper": "Whisper", "parakeet-v2": "Parakeet, English", "parakeet-v3": "Parakeet, 25 European languages"}


def describe(hw: Hardware, advice: Advice) -> str:
    lines = [f"NVIDIA card: {name}, {memory / 1024:.0f} GB" + ("" if hw.gpu_ready else " (could not be started)")
             for name, memory in hw.nvidia] or ["NVIDIA card: none found"]
    lines += [f"Other graphics: {name}" for name in hw.other_cards]
    memory = f", {hw.memory_gb:.0f} GB of memory" if hw.memory_gb else ""
    lines.append(f"Processor: {hw.processor + ', ' if hw.processor else ''}{hw.cores} cores{memory}")
    where = "the NVIDIA card" if advice.device == "cuda" else "the processor"
    lines += ["", f"Suggested: {ENGINE_NAMES[advice.engine]} on {where}, precision {advice.compute_type}."]
    return "\n".join(lines + advice.reasons)


def suits(cfg, advice: Advice) -> bool:
    """Whether the current settings already match the suggestion closely enough."""
    return (cfg.engine == "whisper") == (advice.engine == "whisper") and cfg.device == advice.device
