from __future__ import annotations

from lmarena_bridge.models import ArenaCredentials
from lmarena_bridge.utils.crypto import CredentialCrypto, SecretMask


def test_encrypt_decrypt_roundtrip() -> None:
    crypto = CredentialCrypto()
    plaintext = "super-secret-cookie"
    ciphertext = crypto.encrypt(plaintext)
    assert crypto.decrypt(ciphertext) == plaintext
    assert ciphertext != plaintext


def test_cookie_header_masking() -> None:
    header = "arena-auth-prod-v1.0=abc123; cf_clearance=xyz789; other=visible"
    masked = SecretMask.cookie_header(header)
    assert "***" in masked
    assert "abc123" not in masked
    assert "xyz789" not in masked
    assert "visible" in masked


def test_credentials_model_alias() -> None:
    creds = ArenaCredentials(
        **{
            "arena-auth-prod-v1.0": "auth",
            "cf_clearance": "cf",
        }
    )
    assert creds.arena_auth_prod_v1_0 == "auth"
    assert creds.cf_clearance == "cf"
