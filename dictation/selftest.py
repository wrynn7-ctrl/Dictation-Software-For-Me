"""Checks that a build contains everything it needs, without a microphone or GPU.

Used after packaging: `Dictation.exe --self-test report.txt`. Exit code 0 means
every component loaded.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path


def _checks():
    def qt():
        import os

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        from . import controller, dialogs, macros_ui, settings, tray  # noqa: F401

        app = QApplication.instance() or QApplication([])  # noqa: F841
        tray.make_icon(controller.READY)
        return "windows and icons"

    def speech():
        import ctranslate2
        import faster_whisper
        import onnx_asr  # noqa: F401  (the Parakeet engine)

        return f"faster-whisper {faster_whisper.__version__}, ctranslate2 {ctranslate2.__version__}"

    def pause_detector():
        import numpy as np

        from .vad import FRAME, SileroVad

        return f"speech probability on silence: {SileroVad()(np.zeros(FRAME, dtype=np.float32)):.3f}"

    def audio():
        import sounddevice as sd

        return f"PortAudio {sd.get_portaudio_version()[1]}"

    def hotkey():
        if sys.platform != "win32":
            from . import linux_input  # noqa: F401

            return "Linux keyboard devices"
        from pynput import keyboard  # noqa: F401

        return "keyboard hook available"

    def signing():
        import tempfile

        from .macros import FileKeyStore, MacroStore

        folder = Path(tempfile.mkdtemp())
        store = MacroStore(folder / "macros.json", FileKeyStore(folder / "key"), scrypt_n=2 ** 4)
        store.set_passphrase("self-test")
        macro = [{"phrase": "test", "steps": [{"do": "wait", "value": "1"}]}]
        store.save(macro, "self-test")
        assert store.load() == macro
        return "macro signing and checking"

    def gpu_libraries():
        from .engine import _PRELOAD, _add_nvidia_dlls

        dirs = _add_nvidia_dlls()
        found = [name for name in _PRELOAD if any((d / name).exists() for d in dirs)]
        if sys.platform == "win32" and len(found) != len(_PRELOAD):
            raise RuntimeError(f"NVIDIA libraries missing: found {found} in {[str(d) for d in dirs]}")
        return f"{len(found)} of {len(_PRELOAD)} NVIDIA libraries present"

    def edition_check():
        import importlib.util

        from . import edition

        has_server_code = importlib.util.find_spec("dictation.remote") is not None
        if getattr(sys, "frozen", False) and has_server_code != edition.NETWORKED:
            raise RuntimeError(f"{edition.NAME} edition, but server support present = {has_server_code}")
        if edition.NETWORKED:
            from . import remote  # noqa: F401
        return f"{edition.NAME}; server support {'included' if has_server_code else 'not included'}"

    return [("Edition", edition_check), ("Windows and tray", qt), ("Speech engine", speech), ("Pause detector", pause_detector),
            ("Audio", audio), ("Hotkey", hotkey), ("Macro signing", signing), ("GPU libraries", gpu_libraries)]


def run(report: Path) -> int:
    from . import __version__

    lines, failed = [f"Dictation {__version__} self-test", f"Python {sys.version.split()[0]}, frozen={getattr(sys, 'frozen', False)}"], 0
    for name, check in _checks():
        try:
            lines.append(f"OK    {name}: {check()}")
        except Exception:
            failed += 1
            lines.append(f"FAIL  {name}:\n{traceback.format_exc()}")
    lines.append("RESULT: " + ("all components loaded" if not failed else f"{failed} component(s) failed"))
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 1 if failed else 0
