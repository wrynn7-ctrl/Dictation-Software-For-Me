"""The server's own certificate. Devices remember its fingerprint when they
first sign in, so the connection is encrypted and cannot be impersonated,
without needing a domain name or a certificate authority."""
from __future__ import annotations

import datetime
import hashlib
import os
import ssl
from pathlib import Path


def ensure_certificate(folder: Path) -> tuple[Path, Path]:
    """Create the certificate and key on first run; returns their paths."""
    cert_path, key_path = folder / "cert.pem", folder / "key.pem"
    if cert_path.exists() and key_path.exists():
        return cert_path, key_path
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Dictation server")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650)).sign(key, hashes.SHA256()))
    folder.mkdir(parents=True, exist_ok=True)
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    if os.name != "nt":
        os.chmod(key_path, 0o600)
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_path, key_path


def fingerprint(cert_path: Path) -> str:
    """SHA-256 of the certificate, as hex. This is what devices pin."""
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert_path.read_text())).hexdigest()


def security_code(fingerprint_hex: str) -> str:
    """A short form of the fingerprint for a person to compare by eye."""
    return "-".join(fingerprint_hex[i:i + 4] for i in range(0, 16, 4)).upper()
