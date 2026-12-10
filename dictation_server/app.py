"""The HTTPS service.

Every request except /enroll must be signed with the device's private key.
The signature covers the method, path, time, a one-time number and the body,
so a request cannot be forged, altered or replayed.
"""
from __future__ import annotations

import base64
import hashlib
import json
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from .store import Store

MAX_BODY = 8 * 1024 * 1024  # a 30-second phrase is about 1 MB
CLOCK_SLACK = 120  # seconds a device's clock may differ from the server's
MAX_FAILURES, LOCKOUT = 5, 60  # wrong passwords before a pause, and its length in seconds


def signing_text(method: str, path: str, when: str, nonce: str, body: bytes) -> bytes:
    return "\n".join((method, path, when, nonce, hashlib.sha256(body).hexdigest())).encode()


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class Service:
    """Everything the handler needs; separate from HTTP so it is easy to test."""

    def __init__(self, store: Store, engine, version: str = ""):
        self.store, self.engine, self.version = store, engine, version
        self._gpu = threading.Lock()  # one transcription at a time
        self._nonces: dict[str, float] = {}
        self._failures: dict[str, tuple[int, float]] = {}
        self._lock = threading.Lock()

    # -- sign-in --------------------------------------------------------------------
    def enroll(self, body: bytes) -> dict:
        try:
            data = json.loads(body)
            user, password = str(data["username"]).strip().lower(), str(data["password"])
            public_key = base64.b64decode(data["public_key"])
            name = str(data.get("device_name", "device"))
        except (ValueError, KeyError, TypeError):
            raise Refused(400, "Malformed sign-in request.") from None
        if len(public_key) != 32:
            raise Refused(400, "Malformed device key.")
        with self._lock:
            count, until = self._failures.get(user, (0, 0.0))
            if time.time() < until:
                raise Refused(429, "Too many wrong passwords. Wait a minute and try again.")
        user_id = self.store.check_password(user, password)
        with self._lock:
            if user_id is None:
                count += 1
                self._failures[user] = (0, time.time() + LOCKOUT) if count >= MAX_FAILURES else (count, 0.0)
            else:
                self._failures.pop(user, None)
        if user_id is None:
            raise Refused(403, "Wrong user name or password.")
        return {"device_id": self.store.add_device(user_id, name, public_key), "user": user}

    def authenticate(self, method: str, path: str, headers, body: bytes):
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        device_id, when = headers.get("X-Device", ""), headers.get("X-Time", "")
        nonce, signature = headers.get("X-Nonce", ""), headers.get("X-Signature", "")
        device = self.store.device(device_id) if device_id else None
        if device is None or device["revoked"]:
            raise Refused(401, "This device is not signed in to the server.")
        try:
            Ed25519PublicKey.from_public_bytes(device["public_key"]).verify(
                base64.b64decode(signature), signing_text(method, path, when, nonce, body))
            sent = float(when)
        except (InvalidSignature, ValueError):
            raise Refused(401, "The request's signature is not valid.") from None
        now = time.time()
        if abs(now - sent) > CLOCK_SLACK:
            raise Refused(401, "This device's clock differs too much from the server's.")
        with self._lock:
            for old in [n for n, t in self._nonces.items() if now - t > 2 * CLOCK_SLACK]:
                del self._nonces[old]
            key = f"{device_id}:{nonce}"
            if not nonce or key in self._nonces:
                raise Refused(401, "Repeated request refused.")
            self._nonces[key] = now
        self.store.touch(device_id)
        return device

    # -- what devices can ask for ---------------------------------------------------
    def handle(self, method: str, path: str, headers, body: bytes) -> dict:
        if (method, path) == ("POST", "/enroll"):
            return self.enroll(body)
        device = self.authenticate(method, path, headers, body)
        user_id = device["user_id"]
        if (method, path) == ("GET", "/ping"):
            return {"user": device["user"], "device": device["name"], "version": self.version,
                    "runs_on": getattr(self.engine, "device", "")}
        if (method, path) == ("POST", "/transcribe"):
            return self.transcribe(body)
        if (method, path) == ("GET", "/settings"):
            version, settings = self.store.settings(user_id)
            return {"version": version, "settings": settings}
        if (method, path) == ("PUT", "/settings"):
            settings = self._json(body).get("settings")
            if not isinstance(settings, dict):
                raise Refused(400, "Malformed settings.")
            return {"version": self.store.put_settings(user_id, settings)}
        if (method, path) == ("GET", "/catalog"):
            return {"macros": self.store.catalog(user_id)}
        if (method, path) == ("PUT", "/catalog"):
            data = self._json(body)
            phrase, steps = data.get("phrase"), data.get("steps")
            if not isinstance(phrase, str) or not phrase.strip() or not isinstance(steps, list):
                raise Refused(400, "Malformed macro.")
            self.store.put_catalog(user_id, phrase.strip(), steps, device["name"])
            return {"ok": True}
        if method == "DELETE" and path.startswith("/catalog/") and path[9:].isdigit():
            if not self.store.delete_catalog(user_id, int(path[9:])):
                raise Refused(404, "No such macro in the catalog.")
            return {"ok": True}
        raise Refused(404, "Unknown request.")

    @staticmethod
    def _json(body: bytes) -> dict:
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise Refused(400, "Malformed request.")
        return data

    def transcribe(self, body: bytes) -> dict:
        """Body: one line of JSON options, a newline, then 16 kHz mono 16-bit audio."""
        head, _, pcm = body.partition(b"\n")
        options = self._json(head)
        if len(pcm) % 2:
            raise Refused(400, "Malformed audio.")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        vocabulary = [str(w) for w in options.get("vocabulary", [])][:500]
        started = time.perf_counter()
        with self._gpu:
            text = self.engine.transcribe(
                audio, language=str(options.get("language", "en")),
                punctuation=str(options.get("punctuation", "auto")), vocabulary=vocabulary)
        return {"text": text, "seconds": round(time.perf_counter() - started, 3)}


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keeps the connection open between phrases
    timeout = 120
    service: Service

    def _serve(self) -> None:
        status, reply = 200, {}
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.close_connection = True
                raise Refused(413, "Request too large.")
            body = self.rfile.read(length) if length else b""
            reply = self.service.handle(self.command, self.path, self.headers, body)
        except Refused as exc:
            status, reply = exc.status, {"error": str(exc)}
        except Exception as exc:  # a bug or a model failure: say so without details
            print(f"ERROR handling {self.command} {self.path}: {exc!r}")
            status, reply = 500, {"error": "The server hit an error; see its log."}
        data = json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_PUT = do_DELETE = _serve

    def log_message(self, format, *args):  # noqa: A002  (quiet: one line per phrase is too much)
        pass


class _Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        import sys

        exc = sys.exc_info()[1]
        if isinstance(exc, OSError):  # dropped connections and failed handshakes are routine
            return
        print(f"ERROR from {client_address[0]}: {exc!r}")


def make_server(service: Service, host: str, port: int, cert: Path | None = None, key: Path | None = None):
    """An HTTPS server (plain HTTP when no certificate is given, for use behind a proxy)."""
    handler = type("Handler", (_Handler,), {"service": service})
    httpd = _Server((host, port), handler)
    httpd.daemon_threads = True
    if cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert, key)
        # Handshake in the per-connection thread, so one stalled client cannot block the rest.
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True, do_handshake_on_connect=False)
    return httpd
