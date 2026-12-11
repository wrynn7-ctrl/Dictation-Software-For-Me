"""Entry point: tray app by default, console mode with --console."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from . import config as config_mod
from . import hotkey

MAX_LOG_BYTES = 1_000_000


def _redirect_output_to_log(config_path: Path) -> Path:
    """Without a console (pythonw) there is nowhere to print, so write a log file."""
    log_path = config_path.with_name("dictation.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if log_path.exists() and log_path.stat().st_size < MAX_LOG_BYTES else "w"
    sys.stdout = sys.stderr = open(log_path, mode, encoding="utf-8", buffering=1)
    print(f"--- started {time.strftime('%Y-%m-%d %H:%M:%S')} ---")
    return log_path


def _run_console(cfg: config_mod.Config) -> int:
    from .controller import READY, Controller

    def on_state(state: str) -> None:
        if state == READY and not on_state.announced:
            on_state.announced = True
            verb = "Hold" if cfg.mode == "hold" else "Press"
            print(f"Ready. {verb} {cfg.hotkey} to dictate. Ctrl+C in this window to exit.")

    on_state.announced = False
    print(f"Loading model '{cfg.model}' (the first run downloads about 1.6 GB)...")
    controller = Controller(
        cfg, on_state=on_state,
        on_phrase=lambda text, audio_s, took_s: print(f"[{audio_s:.1f}s audio, {took_s:.2f}s to transcribe] {text!r}"),
    )
    controller.start()
    try:
        while controller.is_alive():
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\nExiting.")
        controller.quit()
    return 0


def _report_bad_settings(path: Path, exc: Exception, console: bool) -> None:
    message = f"There is a mistake in the settings file:\n{path}\n\n{exc}"
    print(message)
    if not console:
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
        except ImportError:
            return
        app = QApplication(sys.argv[:1])  # noqa: F841
        QMessageBox.critical(None, "Dictation", message)


def _sign_in(address: str, path: Path) -> int:
    """Sign in before the first start, so a device with no GPU never loads a local model."""
    import getpass
    import secrets
    import socket

    from . import edition

    if not edition.NETWORKED:
        print("This is the one-computer edition; it cannot use a dictation server.")
        return 1
    from . import remote

    try:
        url = remote.normalize_url(address)
        fingerprint = remote.server_identity(url)
        if fingerprint:
            print(f"The server's security code is:  {remote.security_code(fingerprint)}")
            if input("Does it match the code the server shows when it starts? [y/N] ").strip().lower() != "y":
                print("Not signed in; nothing was sent.")
                return 1
        user = input("User name: ").strip()
        key_file = path.parent / f"device-{secrets.token_hex(4)}.key"
        device_id, user = remote.enroll(url, fingerprint, user, getpass.getpass("Password: "),
                                        socket.gethostname(), key_file)
    except remote.ServerError as exc:
        print(exc)
        return 1
    cfg = config_mod.load(path)
    cfg.server_enabled, cfg.server_url, cfg.server_fingerprint = True, url, fingerprint
    cfg.server_user, cfg.server_device_id, cfg.server_key_file = user, device_id, str(key_file)
    cfg.settings_version = 0
    config_mod.save(cfg, path)
    print(f"Signed in as {user}. Dictation will use the server from now on.")
    return 0


def _benchmark(recording: str, path: Path) -> int:
    from . import benchmark, desktop

    windowed = sys.stdout is None  # the installed app has no console to print to
    report = path.parent / "benchmark.txt"
    report.parent.mkdir(parents=True, exist_ok=True)
    if windowed:
        _redirect_output_to_log(path)
    try:
        code = benchmark.main(config_mod.load(path), Path(recording) if recording else None, report)
    except Exception as exc:
        report.write_text(f"The speed test could not run: {type(exc).__name__}: {exc}\n", encoding="utf-8")
        print(report.read_text(encoding="utf-8"))
        code = 1
    if windowed:
        desktop.open_path(report)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dictation", description="Local speech-to-text dictation")
    parser.add_argument("--config", type=Path, help="path to config.json")
    parser.add_argument("--console", action="store_true", help="run in this console instead of the tray")
    parser.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    parser.add_argument("--sign-in", metavar="ADDRESS",
                        help="sign this device in to a dictation server from the terminal, then exit")
    parser.add_argument("--toggle", action="store_true",
                        help="Linux: start or stop dictating in the running app (for a desktop keyboard shortcut)")
    parser.add_argument("--self-test", type=Path, metavar="FILE",
                        help="check that every component loads, write a report to FILE and exit")
    parser.add_argument("--benchmark", nargs="?", const="", metavar="RECORDING",
                        help="time Whisper and Parakeet on this computer, using a .wav file or 10 seconds "
                             "from the microphone, and exit")
    parser.add_argument("--hardware", action="store_true",
                        help="show this computer's graphics card and processor and the speech settings that suit it")
    args = parser.parse_args(argv)

    if args.self_test:
        from .selftest import run as self_test

        return self_test(args.self_test)
    if args.toggle:
        if sys.platform != "linux":
            print("--toggle is for Linux.")
            return 1
        from .linux_input import send_toggle

        if send_toggle():
            return 0
        print("Dictation is not running, or its hotkey method is not set to \"A command\" in Settings > Troubleshooting.")
        return 1
    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return 0
    if sys.platform not in ("win32", "linux"):
        print("Dictation runs on Windows and Linux only.")
        return 1

    path = args.config or config_mod.default_path()
    if args.sign_in:
        return _sign_in(args.sign_in, path)
    if args.hardware:
        from . import hardware

        cfg = config_mod.load(path)
        print(hardware.describe(found := hardware.detect(), hardware.recommend(found, cfg.language)))
        return 0
    if args.benchmark is not None:
        return _benchmark(args.benchmark, path)
    log_path = _redirect_output_to_log(path) if sys.stdout is None else None
    try:
        cfg = config_mod.load(path)
        hotkey.parse(cfg.hotkey)  # fail early on a bad hotkey
    except ValueError as exc:  # includes invalid JSON
        _report_bad_settings(path, exc, console=args.console)
        return 1
    print(f"Settings: {path}")

    if args.console:
        return _run_console(cfg)
    try:
        from .tray import run
    except ImportError as exc:
        print(f"The tray could not start: {exc}")
        print(f"Python in use: {sys.executable}")
        print("If that is not the project's .venv, activate it first. Otherwise run: pip install -r requirements.txt")
        return 1
    code = run(cfg, path, log_path)
    # End the process outright. Letting Python unwind normally can hang while the
    # GPU and audio libraries shut down, leaving an invisible copy that blocks restarts.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:
            pass
    os._exit(code)
