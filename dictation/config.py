"""User settings, stored as a JSON file the user can edit by hand."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from .text import DEFAULT_SPOKEN, DEFAULT_VOICE_COMMANDS


MODES = ("hold", "toggle", "continuous", "pause")


@dataclass
class Config:
    hotkey: str = "ctrl+shift+space"
    # "hold" = talk while held; "toggle" = press, talk, press, then it types;
    # "continuous" = press to start, types at every pause, press to stop;
    # "pause" = press once, types at the first pause, then stops by itself
    mode: str = "hold"
    pause_seconds: float = 0.7  # continuous mode: quiet time that ends a phrase
    engine: str = "whisper"  # "whisper", "parakeet-v2" (English) or "parakeet-v3" (25 European languages)
    model: str = "large-v3-turbo"  # which Whisper model; not used by Parakeet
    device: str = "cuda"  # "cuda" or "cpu"
    compute_type: str = "float16"
    language: str = "en"
    # "auto" = the model punctuates; "spoken" = only what you say ("comma", "full stop"…);
    # "both" = the model punctuates and spoken punctuation words are obeyed too
    punctuation: str = "auto"
    beam_size: int = 5
    # Spoken phrase -> text typed, when punctuation is "spoken". "\n" is Enter.
    spoken_commands: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_SPOKEN))
    # Voice command -> phrase that triggers it ("" turns that command off).
    voice_commands: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_VOICE_COMMANDS))
    # If on, voice commands are obeyed only when they start with this word or phrase.
    command_prefix_enabled: bool = False
    command_prefix: str = "computer"
    # If on, saying this before a punctuation word types the word itself ("word comma").
    literal_word_enabled: bool = True
    literal_word: str = "word"
    # "auto" = as the speech model writes them; "digits" = 3; "roman" = III.
    # With the literal word, "word three" types the word.
    numbers: str = "auto"
    # Shortcut phrase -> the longer text typed in its place.
    shortcuts: dict[str, str] = field(default_factory=dict)
    # Names and jargon the speech model should listen out for.
    vocabulary: list[str] = field(default_factory=list)
    # "Heard as" -> "write as": pronunciations and remembered corrections.
    replacements: dict[str, str] = field(default_factory=dict)
    input_device: str | int | None = None  # None = Windows default microphone
    keep_mic_open: bool = True  # avoids clipping the first word
    beep: bool = True
    start_at_login: bool = True  # start Dictation when you sign in to Windows (or log in on Linux)
    # A small box on screen showing "Listening" / "Transcribing"; drag it where you like.
    status_window: bool = False
    status_window_pos: list[int] | None = None  # None = bottom centre of the main screen
    # For programs that lose letters when text arrives at full speed.
    typing_delay_enabled: bool = False
    typing_delay_ms: int = 10  # wait after each character
    # Off = a phrase of a few words ("John Smith.") is typed without the full stop the model adds.
    short_phrase_stop: bool = True
    # Linux only (Settings > Troubleshooting): how keys are pressed, how text is
    # entered, the paste key, and where the hotkey comes from.
    linux_keys: str = "uinput"  # "uinput", "portal" or "xdotool"
    linux_text: str = "keys"  # "keys", "keys+paste" or "paste"
    linux_paste_keys: str = "ctrl+v"  # or "ctrl+shift+v", "shift+insert"
    linux_hotkey: str = "devices"  # "devices", "x11", "portal" or "command"
    # How Dictation's own windows are shown on a Wayland desktop. "x11" (compatibility mode)
    # lets the status window stay on top and where it was put; "auto" uses it only when
    # the status window is switched on. Takes effect the next time the app starts.
    linux_windows: str = "auto"  # "auto", "wayland" or "x11"
    # Dictation server: when on, speech is sent to it instead of this computer's GPU.
    server_enabled: bool = False
    server_url: str = ""
    server_fingerprint: str = ""  # the server's certificate, remembered at sign-in
    server_user: str = ""
    server_device_id: str = ""
    server_fallback: bool = False  # server unreachable: use this computer's own model meanwhile
    server_key_file: str = ""  # this device's private key; set at sign-in
    settings_version: int = 0  # the server's copy of the shared settings last seen

    def validate(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}, not {self.mode!r}")
        if not 0.2 <= self.pause_seconds <= 5:
            raise ValueError("pause_seconds must be between 0.2 and 5")
        if not 1 <= self.typing_delay_ms <= 500:
            raise ValueError("typing_delay_ms must be between 1 and 500")
        pos = self.status_window_pos
        if pos is not None and not (isinstance(pos, list) and len(pos) == 2 and all(isinstance(n, int) for n in pos)):
            raise ValueError("status_window_pos must be two whole numbers, or null")
        for name, allowed in (("linux_keys", ("uinput", "portal", "xdotool")),
                              ("linux_text", ("keys", "keys+paste", "paste")),
                              ("linux_paste_keys", ("ctrl+v", "ctrl+shift+v", "shift+insert")),
                              ("linux_hotkey", ("devices", "x11", "portal", "command")),
                              ("linux_windows", ("auto", "wayland", "x11"))):
            if getattr(self, name) not in allowed:
                raise ValueError(f"{name} must be one of {', '.join(allowed)}, not {getattr(self, name)!r}")
        if self.engine not in ("whisper", "parakeet-v2", "parakeet-v3"):
            raise ValueError(f'engine must be "whisper", "parakeet-v2" or "parakeet-v3", not {self.engine!r}')
        if self.numbers not in ("auto", "digits", "roman"):
            raise ValueError(f'numbers must be "auto", "digits" or "roman", not {self.numbers!r}')
        if self.punctuation not in ("auto", "spoken", "both"):
            raise ValueError(f'punctuation must be "auto", "spoken" or "both", not {self.punctuation!r}')


def default_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "Dictation" / "config.json"


def load(path: Path | None = None) -> Config:
    """Load settings, creating the file with defaults if it does not exist."""
    path = path or default_path()
    if not path.exists():
        cfg = Config()
        if sys.platform == "linux" and os.environ.get("XDG_SESSION_TYPE") == "x11":
            # An X11 desktop: use its own typing and hotkey routes, which need no special permission.
            cfg.linux_keys, cfg.linux_hotkey = "xdotool", "x11"
        save(cfg, path)
        return cfg
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Config)}
    cfg = Config(**{k: v for k, v in data.items() if k in known})
    cfg.validate()
    from . import edition

    if not edition.NETWORKED:
        cfg.server_enabled = False  # this edition has no server support
    # Voice commands added by a newer version get their default phrase.
    cfg.voice_commands = {**DEFAULT_VOICE_COMMANDS, **cfg.voice_commands}
    if known - data.keys() or cfg.voice_commands != data.get("voice_commands"):  # settings added by a newer version: show them in the file
        save(cfg, path)
    return cfg


def save(cfg: Config, path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
