"""Accounts, devices, synced settings and the macro catalog, in one SQLite file."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, salt BLOB NOT NULL, hash BLOB NOT NULL,
    settings TEXT NOT NULL DEFAULT '{}', settings_version INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), name TEXT NOT NULL,
    public_key BLOB NOT NULL, created REAL NOT NULL, last_seen REAL, revoked INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS catalog (
    id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), phrase TEXT NOT NULL,
    steps TEXT NOT NULL, from_device TEXT NOT NULL, updated REAL NOT NULL, UNIQUE(user_id, phrase));
"""
MIN_PASSWORD = 8


class Store:
    def __init__(self, path: Path | str, scrypt_n: int = 2 ** 15):
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._scrypt_n = scrypt_n
        with self._lock, self._db:
            self._db.executescript(SCHEMA)
        if path != ":memory:" and os.name != "nt":
            os.chmod(path, 0o600)

    # -- accounts -----------------------------------------------------------------
    def _hash(self, password: str, salt: bytes) -> bytes:
        return hashlib.scrypt(password.encode(), salt=salt, n=self._scrypt_n, r=8, p=1, maxmem=2 ** 27, dklen=32)

    def set_user(self, name: str, password: str) -> None:
        """Create the account, or change its password if it exists."""
        name = name.strip().lower()
        if not name or not name.replace("-", "").replace("_", "").isalnum():
            raise ValueError("User names may contain only letters, digits, - and _.")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"The password must be at least {MIN_PASSWORD} characters.")
        salt = secrets.token_bytes(16)
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO users (name, salt, hash) VALUES (?, ?, ?) "
                "ON CONFLICT(name) DO UPDATE SET salt = excluded.salt, hash = excluded.hash",
                (name, salt, self._hash(password, salt)))

    def check_password(self, name: str, password: str) -> int | None:
        """The user's id if the password is right."""
        with self._lock:
            row = self._db.execute("SELECT id, salt, hash FROM users WHERE name = ?", (name.strip().lower(),)).fetchone()
        # Hash even for unknown names, so the reply time does not reveal which names exist.
        digest = self._hash(password, row["salt"] if row else b"\0" * 16)
        if row and hmac.compare_digest(digest, row["hash"]):
            return row["id"]
        return None

    def users(self) -> list[str]:
        with self._lock:
            return [r["name"] for r in self._db.execute("SELECT name FROM users ORDER BY name")]

    # -- devices ------------------------------------------------------------------
    def add_device(self, user_id: int, name: str, public_key: bytes) -> str:
        device_id = secrets.token_hex(8)
        with self._lock, self._db:
            self._db.execute("INSERT INTO devices (id, user_id, name, public_key, created) VALUES (?, ?, ?, ?, ?)",
                             (device_id, user_id, name.strip()[:60] or "device", public_key, time.time()))
        return device_id

    def device(self, device_id: str) -> sqlite3.Row | None:
        with self._lock:
            return self._db.execute(
                "SELECT d.*, u.name AS user FROM devices d JOIN users u ON u.id = d.user_id WHERE d.id = ?",
                (device_id,)).fetchone()

    def touch(self, device_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE devices SET last_seen = ? WHERE id = ?", (time.time(), device_id))

    def devices(self) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(
                "SELECT d.*, u.name AS user FROM devices d JOIN users u ON u.id = d.user_id ORDER BY u.name, d.created"
            ).fetchall()

    def revoke(self, device_id: str) -> bool:
        with self._lock, self._db:
            return self._db.execute("UPDATE devices SET revoked = 1 WHERE id = ?", (device_id,)).rowcount > 0

    # -- synced settings ----------------------------------------------------------
    def settings(self, user_id: int) -> tuple[int, dict]:
        with self._lock:
            row = self._db.execute("SELECT settings, settings_version FROM users WHERE id = ?", (user_id,)).fetchone()
        return row["settings_version"], json.loads(row["settings"])

    def put_settings(self, user_id: int, settings: dict) -> int:
        with self._lock, self._db:
            self._db.execute("UPDATE users SET settings = ?, settings_version = settings_version + 1 WHERE id = ?",
                             (json.dumps(settings), user_id))
            return self._db.execute("SELECT settings_version FROM users WHERE id = ?", (user_id,)).fetchone()[0]

    # -- macro catalog ------------------------------------------------------------
    def catalog(self, user_id: int) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM catalog WHERE user_id = ? ORDER BY phrase", (user_id,)).fetchall()
        return [{"id": r["id"], "phrase": r["phrase"], "steps": json.loads(r["steps"]),
                 "from_device": r["from_device"], "updated": r["updated"]} for r in rows]

    def put_catalog(self, user_id: int, phrase: str, steps: list, from_device: str) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO catalog (user_id, phrase, steps, from_device, updated) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(user_id, phrase) DO UPDATE SET steps = excluded.steps, "
                "from_device = excluded.from_device, updated = excluded.updated",
                (user_id, phrase, json.dumps(steps), from_device, time.time()))

    def delete_catalog(self, user_id: int, item_id: int) -> bool:
        with self._lock, self._db:
            return self._db.execute("DELETE FROM catalog WHERE user_id = ? AND id = ?", (user_id, item_id)).rowcount > 0
