"""Voice macros: spoken phrase -> a list of steps, stored in a signed file.

Protection model: saving needs a passphrase, which (with a random salt)
regenerates the private signing key; the key itself is never stored. The
matching public key lives where changing it needs Windows administrator
approval, so the app can check the file at every start without the
passphrase, and nobody can alter a macro, or swap in their own key, silently.
"""
from __future__ import annotations

import hashlib
import json
import os
import shlex
import sys
import time
from pathlib import Path
from typing import Callable

from . import hotkey
from .text import alternatives, normalize

STEP_KINDS = {  # kind -> label shown in the editor
    "text": "Type text",
    "keys": "Press keys",
    "open": "Open program, file or web address",
    "wait": "Wait (seconds)",
}
MAX_WAIT = 60.0
EMPTY, OK, TAMPERED = "empty", "ok", "tampered"


class WrongPassphrase(Exception):
    pass


# -- validation and running --------------------------------------------------------
def validate(macros: list[dict]) -> None:
    """Raise ValueError with a message for the user if anything is malformed."""
    seen = set()
    for macro in macros:
        phrase = str(macro.get("phrase", ""))
        if not alternatives(phrase):
            raise ValueError("Every macro needs a phrase to say.")
        for alt in alternatives(phrase):
            if alt in seen:
                raise ValueError(f"Two macros use the phrase \"{alt}\".")
            seen.add(alt)
        steps = macro.get("steps")
        if not isinstance(steps, list) or not steps:
            raise ValueError(f"The macro \"{phrase}\" has no steps.")
        for step in steps:
            kind, value = step.get("do"), step.get("value")
            if kind not in STEP_KINDS or not isinstance(value, str) or not value.strip():
                raise ValueError(f"The macro \"{phrase}\" has an empty or unknown step.")
            if kind == "keys":
                try:
                    hotkey.parse(value)
                except ValueError:
                    raise ValueError(f"\"{value}\" in the macro \"{phrase}\" is not a key combination "
                                     "such as ctrl+s, alt+f4 or enter.") from None
            if kind == "wait":
                try:
                    ok = 0 < float(value) <= MAX_WAIT
                except ValueError:
                    ok = False
                if not ok:
                    raise ValueError(f"A wait in the macro \"{phrase}\" must be a number of seconds up to {MAX_WAIT:.0f}.")


def match(transcript: str, macros: list[dict], prefix: str = "") -> dict | None:
    """The macro whose phrase is exactly what was said (after the command word, if any)."""
    heard = normalize(transcript)
    for macro in macros:
        if heard and any(heard == normalize(f"{prefix} {alt}") for alt in alternatives(macro["phrase"])):
            return macro
    return None


def split_target(value: str) -> tuple[str, str]:
    """Split 'chrome https://mail.google.com' into (program, arguments).

    A whole value that is an existing path (even with spaces) is kept in one piece.
    """
    value = value.strip()
    if os.path.exists(value):
        return value, ""
    parts = shlex.split(value, posix=False)
    if len(parts) < 2:
        return value.strip('"'), ""
    return parts[0].strip('"'), value[len(parts[0]):].strip()


def open_target(value: str) -> None:
    """Open a program (optionally with arguments), a file, a folder or a web address.

    Goes through the Windows shell, as the Run box does, so program names such
    as "chrome" are found even though they are not on the PATH.
    """
    program, arguments = split_target(value)
    if sys.platform != "win32":
        _open_on_linux(program, arguments)
        return
    import ctypes

    result = ctypes.windll.shell32.ShellExecuteW(None, "open", program, arguments or None, None, 1)
    if result <= 32:
        raise OSError(f"Windows could not open \"{program}\" (code {result}). Check the name or path.")


def _open_on_linux(program: str, arguments: str) -> None:
    """A program on the PATH is started with its arguments; anything else (a
    file, folder or web address) is handed to the desktop to open."""
    import shlex
    import shutil
    import subprocess

    quiet = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "start_new_session": True}
    if shutil.which(program):
        subprocess.Popen([program, *shlex.split(arguments)], **quiet)
    elif "://" in program or os.path.exists(os.path.expanduser(program)):
        subprocess.Popen(["xdg-open", os.path.expanduser(program)], **quiet)
    else:
        raise OSError(f"Could not find \"{program}\". Use a program name, a full path or a web address.")


def run(steps: list[dict], *, type_text: Callable[[str], None], press_keys: Callable[[str], None],
        opener: Callable[[str], None] = open_target, sleep: Callable[[float], None] = time.sleep) -> None:
    for step in steps:
        kind, value = step["do"], step["value"]
        if kind == "text":
            type_text(value)
        elif kind == "keys":
            press_keys(value)
        elif kind == "open":
            opener(value)
        elif kind == "wait":
            sleep(min(float(value), MAX_WAIT))


def describe(steps: list[dict]) -> str:
    """One-line summary for lists."""
    words = {"text": "type", "keys": "press", "open": "open", "wait": "wait"}
    return ", then ".join(f"{words[s['do']]} {s['value']!r}" if s["do"] != "wait" else f"wait {s['value']}s"
                          for s in steps)


# -- where the checking key is kept -------------------------------------------------
class FileKeyStore:
    """Plain file. No protection against someone replacing it: used for tests
    and on systems without the Windows registry."""

    protected = False

    def __init__(self, path: Path):
        self.path = path

    def load(self) -> str | None:
        return self.path.read_text(encoding="utf-8").strip() if self.path.exists() else None

    def save(self, value: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(value, encoding="utf-8")


class RegistryKeyStore:
    """HKEY_LOCAL_MACHINE: anyone can read it, only an administrator can change it."""

    protected = True
    KEY, VALUE = r"SOFTWARE\Dictation", "MacroKey"

    def load(self) -> str | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, self.KEY) as key:
                return winreg.QueryValueEx(key, self.VALUE)[0]
        except FileNotFoundError:
            return None

    def save(self, value: str, timeout: float = 60.0) -> None:
        """Write via an elevated reg.exe, which makes Windows ask for approval."""
        import ctypes

        args = f'add "HKLM\\{self.KEY}" /v {self.VALUE} /t REG_SZ /d {value} /f'
        result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "reg.exe", args, None, 0)
        if result <= 32:
            raise PermissionError("Windows administrator approval is needed to protect macros, and it was not given.")
        deadline = time.monotonic() + timeout
        while self.load() != value:  # reg.exe runs separately; wait for it to finish
            if time.monotonic() > deadline:
                raise PermissionError("The protected macro key could not be saved.")
            time.sleep(0.2)


def default_keystore(folder: Path):
    return RegistryKeyStore() if sys.platform == "win32" else FileKeyStore(folder / "macros.key")


# -- the signed file ------------------------------------------------------------------
def _canonical(macros: list[dict]) -> bytes:
    return json.dumps(macros, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


class MacroStore:
    def __init__(self, path: Path, keystore=None, scrypt_n: int = 2 ** 15):
        self.path = path
        self.keystore = keystore or default_keystore(path.parent)
        self._scrypt_n = scrypt_n  # passphrase-guessing cost; lowered only in tests
        self.status, self.problem = EMPTY, ""

    # keys
    def _private_key(self, passphrase: str, salt: bytes):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        seed = hashlib.scrypt(passphrase.encode("utf-8"), salt=salt, n=self._scrypt_n, r=8, p=1,
                              maxmem=2 ** 27, dklen=32)
        return Ed25519PrivateKey.from_private_bytes(seed)

    def _stored(self) -> tuple[bytes, bytes] | None:
        """(salt, public key) from the protected store."""
        value = self.keystore.load()
        if not value:
            return None
        try:
            salt, public = value.split(":")
            return bytes.fromhex(salt), bytes.fromhex(public)
        except ValueError:
            return None

    def has_passphrase(self) -> bool:
        return self._stored() is not None

    def _unlock(self, passphrase: str):
        stored = self._stored()
        if stored is None:
            raise WrongPassphrase("No macro passphrase has been set yet.")
        from cryptography.hazmat.primitives import serialization

        key = self._private_key(passphrase, stored[0])
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        if public != stored[1]:
            raise WrongPassphrase("That is not the macro passphrase.")
        return key

    def set_passphrase(self, passphrase: str) -> None:
        """First-time setup, or a reset. Existing macros stop verifying, by design."""
        from cryptography.hazmat.primitives import serialization

        salt = os.urandom(16)
        public = self._private_key(passphrase, salt).public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        self.keystore.save(f"{salt.hex()}:{public.hex()}")

    # file
    def load(self) -> list[dict]:
        """Return the macros if the file is untouched; otherwise [] with status TAMPERED."""
        self.status, self.problem = EMPTY, ""
        if not self.path.exists():
            return []
        stored = self._stored()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            macros, signature = data["macros"], bytes.fromhex(data["signature"])
            if stored is None:
                raise ValueError("there is a macro file but no protected key to check it against")
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

            Ed25519PublicKey.from_public_bytes(stored[1]).verify(signature, _canonical(macros))
            validate(macros)
        except Exception as exc:  # bad JSON, bad signature (InvalidSignature has no text), bad contents
            self.status = TAMPERED
            self.problem = str(exc) or "the file does not match its signature"
            return []
        self.status = OK if macros else EMPTY
        return macros

    def save(self, macros: list[dict], passphrase: str) -> None:
        validate(macros)
        key = self._unlock(passphrase)
        data = {"macros": macros, "signature": key.sign(_canonical(macros)).hex()}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        self.status, self.problem = (OK if macros else EMPTY), ""

    def reset(self, new_passphrase: str) -> None:
        """Forgotten passphrase or tampered file: start again with no macros."""
        self.set_passphrase(new_passphrase)
        self.save([], new_passphrase)
