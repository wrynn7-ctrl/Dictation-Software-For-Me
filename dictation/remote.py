"""Using a dictation server instead of this computer's own speech model.

The device signs in once with a user name and password. From then on it
proves who it is with its own key: every request is signed, so the password
is never stored or sent again.
"""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import ssl
import threading
import time
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

from .config import Config

DEFAULT_PORT = 8765
CONNECT_TIMEOUT = 4.0
RETRY_SERVER_AFTER = 60.0  # seconds on the local model before trying the server again
# Settings that follow the user from device to device. The rest (hotkey,
# microphone, mode…) belong to each device.
SYNCED = (
    "language", "punctuation", "spoken_commands", "voice_commands", "command_prefix_enabled",
    "command_prefix", "literal_word_enabled", "literal_word", "numbers", "shortcuts", "vocabulary", "replacements",
)
_LOOPBACK = ("127.0.0.1", "localhost", "::1")


class ServerError(Exception):
    """A message fit to show the user."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def normalize_url(text: str) -> str:
    """Accepts "192.168.1.50", "server:9000" or a full address."""
    text = text.strip()
    if not text:
        raise ServerError("Type the server's address, for example 192.168.1.50")
    if "://" not in text:
        text = "https://" + text
    parts = urlsplit(text)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ServerError(f"\"{text}\" is not a server address.")
    if parts.scheme == "http" and parts.hostname not in _LOOPBACK:
        raise ServerError("Unencrypted (http) addresses are only allowed for this same computer.")
    try:
        port = parts.port or DEFAULT_PORT
    except ValueError:
        raise ServerError(f"\"{text}\" is not a server address.") from None
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"{parts.scheme}://{host}:{port}"


def security_code(fingerprint: str) -> str:
    return "-".join(fingerprint[i:i + 4] for i in range(0, 16, 4)).upper()


def _connect(url: str, fingerprint: str, timeout: float, probing: bool = False) -> http.client.HTTPConnection:
    """Open a connection; with a fingerprint, refuse any server whose certificate differs."""
    parts = urlsplit(url)
    try:
        if parts.scheme == "http":
            conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=min(timeout, CONNECT_TIMEOUT))
            conn.connect()
            conn.sock.settimeout(timeout)
            return conn
        if fingerprint:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE  # checked against the remembered fingerprint just below
        else:
            ctx = ssl.create_default_context()
        # A short wait to connect, so a server that is switched off is noticed quickly;
        # the full wait applies once connected (a long phrase can take a while).
        conn = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=min(timeout, CONNECT_TIMEOUT), context=ctx)
        conn.connect()
        conn.sock.settimeout(timeout)
    except ssl.SSLCertVerificationError:
        if probing:
            raise
        raise ServerError("The dictation server's certificate is not trusted. Sign this device in again from Settings.") from None
    except (OSError, http.client.HTTPException) as exc:
        raise ServerError(f"Could not reach the dictation server at {parts.hostname}: {exc}") from None
    if fingerprint:
        seen = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if seen != fingerprint:
            conn.close()
            raise ServerError(
                "The dictation server's identity has changed, so nothing was sent to it. If the server "
                "was reinstalled, sign this device in again from Settings; otherwise check your network.")
    return conn


def server_identity(url: str, timeout: float = 10) -> str:
    """The fingerprint to remember for this server, or "" if it has an ordinary
    trusted certificate (for example when it sits behind Caddy with a domain)."""
    parts = urlsplit(url)
    if parts.scheme == "http":
        return ""
    try:
        _connect(url, "", timeout, probing=True).close()
        return ""
    except ssl.SSLCertVerificationError:
        pass
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        conn = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=timeout, context=ctx)
        conn.connect()
        seen = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        conn.close()
    except (OSError, http.client.HTTPException) as exc:
        raise ServerError(f"Could not reach the dictation server at {parts.hostname}: {exc}") from None
    return seen


def _exchange(conn, method: str, path: str, body: bytes, headers: dict) -> dict:
    conn.request(method, path, body=body, headers=headers)
    response = conn.getresponse()
    raw = response.read()
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
    if response.status != 200:
        raise ServerError(data.get("error") or f"The server answered with error {response.status}.", response.status)
    return data


def enroll(url: str, fingerprint: str, username: str, password: str, device_name: str, key_file: Path) -> tuple[str, str]:
    """Sign this device in. Creates its key, registers the public half, and
    returns (device id, user name). The password is used once and not kept."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    body = json.dumps({"username": username, "password": password, "device_name": device_name,
                       "public_key": base64.b64encode(public).decode()}).encode()
    conn = _connect(url, fingerprint, 30)
    try:
        data = _exchange(conn, "POST", "/enroll", body, {"Content-Type": "application/json"})
    except (OSError, http.client.HTTPException) as exc:
        raise ServerError(f"The connection to the dictation server failed: {exc}") from None
    finally:
        conn.close()
    private = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    key_file.parent.mkdir(parents=True, exist_ok=True)
    key_file.write_bytes(base64.b64encode(private))
    if os.name != "nt":
        os.chmod(key_file, 0o600)
    return data["device_id"], data["user"]


class Client:
    """Signed requests to the server over one connection that is kept open."""

    def __init__(self, url: str, fingerprint: str, device_id: str, key_file: str | Path, timeout: float = 60):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        self.url, self.fingerprint, self.device_id, self.timeout = url, fingerprint, device_id, timeout
        try:
            self._key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(Path(key_file).read_bytes()))
        except (OSError, ValueError):
            raise ServerError("This device is not signed in to the dictation server. Sign in from Settings.") from None
        self._conn = None
        self._lock = threading.Lock()

    @classmethod
    def from_config(cls, cfg: Config, timeout: float = 60) -> "Client":
        if not (cfg.server_url and cfg.server_device_id and cfg.server_key_file):
            raise ServerError("This device is not signed in to the dictation server. Sign in from Settings.")
        return cls(cfg.server_url, cfg.server_fingerprint, cfg.server_device_id, cfg.server_key_file, timeout)

    def _headers(self, method: str, path: str, body: bytes) -> dict:
        when, nonce = f"{time.time():.3f}", secrets.token_hex(12)
        text = "\n".join((method, path, when, nonce, hashlib.sha256(body).hexdigest())).encode()
        return {"X-Device": self.device_id, "X-Time": when, "X-Nonce": nonce,
                "X-Signature": base64.b64encode(self._key.sign(text)).decode(),
                "Content-Type": "application/octet-stream"}

    def request(self, method: str, path: str, body: bytes = b"") -> dict:
        with self._lock:
            for attempt in (1, 2):  # a kept-open connection may have gone stale: reconnect once
                fresh = self._conn is None
                try:
                    if fresh:
                        self._conn = _connect(self.url, self.fingerprint, self.timeout)
                    return _exchange(self._conn, method, path, body, self._headers(method, path, body))
                except (OSError, http.client.HTTPException) as exc:
                    self.close()
                    if fresh or attempt == 2:
                        raise ServerError(f"The connection to the dictation server failed: {exc}") from None
                except ServerError:
                    if self._conn is not None and self._conn.sock is None:
                        self._conn = None
                    raise
        raise AssertionError("unreachable")

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    # -- what the server offers -----------------------------------------------------
    def ping(self) -> dict:
        return self.request("GET", "/ping")

    def transcribe(self, audio: np.ndarray, language: str, punctuation: str, vocabulary: list[str]) -> str:
        options = json.dumps({"language": language, "punctuation": punctuation, "vocabulary": vocabulary})
        pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
        return self.request("POST", "/transcribe", options.encode() + b"\n" + pcm)["text"]

    def get_settings(self) -> tuple[int, dict]:
        data = self.request("GET", "/settings")
        return data["version"], data["settings"]

    def put_settings(self, settings: dict) -> int:
        return self.request("PUT", "/settings", json.dumps({"settings": settings}).encode())["version"]

    def catalog(self) -> list[dict]:
        return self.request("GET", "/catalog")["macros"]

    def share_macro(self, phrase: str, steps: list[dict]) -> None:
        self.request("PUT", "/catalog", json.dumps({"phrase": phrase, "steps": steps}).encode())

    def delete_macro(self, item_id: int) -> None:
        self.request("DELETE", f"/catalog/{int(item_id)}")


class RemoteEngine:
    """Looks like the local speech engine to the rest of the app."""

    def __init__(self, cfg: Config, client: Client | None = None, local_factory=None, clock=time.monotonic):
        self.cfg = cfg
        self.on_notice = print  # the controller points this at the tray's notifications
        self._local_factory, self._clock = local_factory or _local_engine, clock
        self._local = None  # this computer's own model, loaded the first time it is needed
        self._local_until = 0.0  # while the clock is below this, do not bother the server
        self.device = cfg.device  # where it runs is the server's business
        self.client = client or Client.from_config(cfg)
        try:
            info = self.client.ping()
            if info.get("runs_on") == "cpu":
                print("WARNING: the dictation server is running on its CPU, which is slow.")
        except ServerError as exc:
            if exc.status:  # the server answered and said no (signed out, clock wrong…)
                raise
            print(f"WARNING: {exc} Dictation will work once the server can be reached.")

    def transcribe(self, audio: np.ndarray) -> str:
        cfg = self.cfg
        on_local = self._local_until > 0
        if not (on_local and self._clock() < self._local_until):
            try:
                text = self.client.transcribe(audio, cfg.language, cfg.punctuation, cfg.vocabulary)
            except ServerError as exc:
                # Only when the server cannot be reached or has broken down. If it answers
                # and refuses (signed out, clock wrong), that needs attention, not hiding.
                if not cfg.server_fallback or 0 < exc.status < 500:
                    raise
                if not on_local:
                    if self._local is None:
                        self.on_notice("The dictation server cannot be reached. Please be patient: loading this "
                                       "computer's own speech model, which should take about 30 seconds. "
                                       "What you just said will be typed when it is ready.")
                    else:
                        self.on_notice("The dictation server cannot be reached. Using this computer's own "
                                       "speech model until it is back.")
                self._local_until = self._clock() + RETRY_SERVER_AFTER
            else:
                if on_local:
                    self._local_until = 0.0
                    self.on_notice("The dictation server is back; using it again.")
                return text
        if self._local is None:
            self._local = self._local_factory(cfg)  # takes a few seconds the first time
            if cfg.engine == "whisper" and getattr(self._local, "device", "") == "cpu":
                self.on_notice("This computer's own speech model is running on the processor, which is slow. "
                               "Settings > Advanced > \"Detect this computer's hardware\" can suggest a quicker one.")
        self._local.cfg = cfg
        return self._local.transcribe(audio)


def _local_engine(cfg: Config):
    from .engine import create

    return create(cfg)


def synced(cfg: Config) -> dict:
    return {name: getattr(cfg, name) for name in SYNCED}


def with_synced(cfg: Config, settings: dict, version: int) -> Config:
    """This device's settings with the server's copy of the shared ones laid over them."""
    new = replace(cfg, settings_version=version, **{k: v for k, v in settings.items() if k in SYNCED})
    new.validate()
    return new
