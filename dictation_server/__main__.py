"""Command line for the dictation server.

    python -m dictation_server add-user NAME      create an account or change its password
    python -m dictation_server serve              run the server
    python -m dictation_server devices            list signed-in devices
    python -m dictation_server revoke DEVICE_ID   sign a device out for good
    python -m dictation_server code               show the security code
"""
from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from pathlib import Path


def default_data() -> Path:
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DictationServer"
    return Path.home() / ".local" / "share" / "dictation-server"


class _ServerEngine:
    """The same speech engine the desktop app uses, taking options per request."""

    def __init__(self, model: str, device: str, compute_type: str, engine: str = "whisper"):
        from dictation.config import Config
        from dictation.engine import create

        self._engine = create(Config(engine=engine, model=model, device=device, compute_type=compute_type))
        self.device = self._engine.device

    def transcribe(self, audio, language: str, punctuation: str, vocabulary: list[str]) -> str:
        return self._engine.transcribe(audio, language=language, punctuation=punctuation, vocabulary=vocabulary)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dictation_server", description="Home dictation server")
    parser.add_argument("--data", type=Path, default=default_data(), help="folder for accounts and the certificate")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run the server")
    serve.add_argument("--host", default="0.0.0.0", help="address to listen on (default: all)")
    serve.add_argument("--port", type=int, default=8765)
    serve.add_argument("--engine", default="whisper", choices=["whisper", "parakeet-v2", "parakeet-v3"],
                       help="speech engine (parakeet-v2 is English only and fast without a GPU)")
    serve.add_argument("--model", default="large-v3-turbo", help="Whisper model; not used by Parakeet")
    serve.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    serve.add_argument("--compute-type", default="float16", help="float16, float32, int8_float16 or int8")
    serve.add_argument("--no-tls", action="store_true",
                       help="plain HTTP on this computer only, for use behind a proxy such as Caddy")
    sub.add_parser("add-user", help="create an account or change its password").add_argument("name")
    sub.add_parser("devices", help="list signed-in devices")
    sub.add_parser("code", help="show the security code devices see when signing in")
    sub.add_parser("revoke", help="sign a device out for good").add_argument("device_id")
    args = parser.parse_args(argv)

    from . import tls
    from .store import Store

    args.data.mkdir(parents=True, exist_ok=True)
    store = Store(args.data / "server.db")

    if args.command == "add-user":
        password = getpass.getpass(f"Password for {args.name}: ")
        if password != getpass.getpass("Again: "):
            print("The two passwords differ; nothing was changed.")
            return 1
        try:
            store.set_user(args.name, password)
        except ValueError as exc:
            print(exc)
            return 1
        print(f"Account {args.name.strip().lower()} saved.")
        return 0
    if args.command == "devices":
        for d in store.devices():
            seen = time.strftime("%Y-%m-%d %H:%M", time.localtime(d["last_seen"])) if d["last_seen"] else "never"
            print(f"{d['id']}  {d['user']:<12} {d['name']:<24} last used {seen}{'  REVOKED' if d['revoked'] else ''}")
        return 0
    if args.command == "code":
        cert = args.data / "cert.pem"
        if not cert.exists():
            print("No security code yet: it is created the first time the server runs.")
            return 1
        print(f"Security code: {tls.security_code(tls.fingerprint(cert))}")
        return 0
    if args.command == "revoke":
        print("Device signed out." if store.revoke(args.device_id) else "No device has that id.")
        return 0

    if not store.users():
        print("No accounts yet. Create one first:  python -m dictation_server add-user NAME")
        return 1
    from dictation import __version__

    from .app import Service, make_server

    name = args.model if args.engine == "whisper" else args.engine
    print(f"Loading the speech model ({name} on {args.device})...")
    engine = _ServerEngine(args.model, args.device, args.compute_type, args.engine)
    service = Service(store, engine, __version__)
    if args.no_tls:
        httpd = make_server(service, "127.0.0.1", args.port)
        print(f"Listening on http://127.0.0.1:{args.port} (no encryption: put a proxy such as Caddy in front).")
    else:
        cert, key = tls.ensure_certificate(args.data)
        httpd = make_server(service, args.host, args.port, cert, key)
        print(f"Listening on https://{args.host}:{args.port}")
        print(f"Security code: {tls.security_code(tls.fingerprint(cert))}   (devices show this when signing in)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
