"""User settings, stored as a JSON file the user can edit by hand."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .text import DEFAULT_SPOKEN


@dataclass
class Config:
    hotkey: str = "ctrl+shift+space"
    mode: str = "hold"  # "hold" = talk while held, "toggle" = press to start/stop
    model: str = "large-v3-turbo"
    device: str = "cuda"  # "cuda" or "cpu"
    compute_type: str = "float16"
    language: str = "en"
    punctuation: str = "auto"  # "auto" = model punctuates, "spoken" = say "comma", "period"...
    beam_size: int = 5
    # Spoken phrase -> text typed, when punctuation is "spoken". "\n" is Enter.
    spoken_commands: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SPOKEN))
    input_device: str | int | None = None  # None = Windows default microphone
    keep_mic_open: bool = True  # avoids clipping the first word
    beep: bool = True

    def validate(self) -> None:
        if self.mode not in ("hold", "toggle"):
            raise ValueError(f'mode must be "hold" or "toggle", not {self.mode!r}')
        if self.punctuation not in ("auto", "spoken"):
            raise ValueError(f'punctuation must be "auto" or "spoken", not {self.punctuation!r}')


def default_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "Dictation" / "config.json"


def load(path: Path | None = None) -> Config:
    """Load settings, creating the file with defaults if it does not exist."""
    path = path or default_path()
    if not path.exists():
        cfg = Config()
        save(cfg, path)
        return cfg
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Config)}
    cfg = Config(**{k: v for k, v in data.items() if k in known})
    cfg.validate()
    if known - data.keys():  # settings added by a newer version: show them in the file
        save(cfg, path)
    return cfg


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
