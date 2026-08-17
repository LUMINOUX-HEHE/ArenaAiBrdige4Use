from __future__ import annotations

import base64
import hashlib
import os
from typing import Final

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from lmarena_bridge.config import settings


class CredentialCrypto:
    """Encrypt and decrypt cookie values using a Fernet key derived from settings.

    In production, LMA_ENCRYPTION_KEY should be a 32-byte base64-encoded Fernet key.
    For local convenience, a password-based KDF is used if the provided key is not
    a valid Fernet key.
    """

    _INSTANCE: CredentialCrypto | None = None
    _KEY_CACHE: bytes | None = None

    def __new__(cls) -> CredentialCrypto:
        if cls._INSTANCE is None:
            cls._INSTANCE = super().__new__(cls)
        return cls._INSTANCE

    def _derive_key(self, key_material: str) -> bytes:
        if key_material is None or not key_material:
            raise RuntimeError("LMA_ENCRYPTION_KEY is required to store credentials")

        try:
            # If the user provided a valid Fernet key, use it directly.
            Fernet(key_material.encode() if isinstance(key_material, str) else key_material)
            return key_material.encode() if isinstance(key_material, str) else key_material
        except (ValueError, TypeError):
            pass

        # Derive a Fernet key from a password-like string using PBKDF2.
        salt = b"lmarena-bridge-static-salt"
        kdf = PBKDF2HMAC(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt,
            iterations=480_000,
        )
        return base64.urlsafe_b64encode(kdf.derive(key_material.encode()))

    @property
    def fernet(self) -> Fernet:
        if self._KEY_CACHE is None:
            key = settings.encryption_key.get_secret_value() if settings.encryption_key else None
            self._KEY_CACHE = self._derive_key(key)
        return Fernet(self._KEY_CACHE)

    def encrypt(self, plaintext: str) -> str:
        return self.fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")

    def decrypt(self, ciphertext: str) -> str:
        return self.fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")

    def hash_fingerprint(self, plaintext: str) -> str:
        """Return a deterministic, non-reversible fingerprint for diagnostics."""
        return hashlib.sha256(plaintext.encode()).hexdigest()[:16]


class SecretMask:
    """Utilities for masking secrets before they enter logs or diagnostics."""

    MASK: Final[str] = "***"

    @staticmethod
    def cookie_header(header: str | None) -> str | None:
        if not header:
            return header
        parts = header.split(";")
        masked = []
        for part in parts:
            part = part.strip()
            if "=" not in part:
                masked.append(part)
                continue
            name, value = part.split("=", 1)
            name = name.strip()
            if name in {"arena-auth-prod-v1.0", "cf_clearance"}:
                masked.append(f"{name}={SecretMask.MASK}")
            else:
                masked.append(part)
        return "; ".join(masked)

    @staticmethod
    def dict_values(d: dict[str, str], keys: set[str]) -> dict[str, str]:
        out = dict(d)
        for key in keys:
            if key in out:
                out[key] = SecretMask.MASK
        return out


def generate_salt() -> str:
    return base64.urlsafe_b64encode(os.urandom(16)).decode("utf-8")
