from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from lmarena_bridge.config import settings
from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.session_manager import SessionManager
from lmarena_bridge.models import ArenaCredentials


def pytest_configure() -> None:
    """Generate a deterministic encryption key for the test suite."""
    if settings.encryption_key is None:
        settings.encryption_key = SecretStr(Fernet.generate_key().decode())


@pytest.fixture
def auth_manager() -> AuthManager:
    return AuthManager()


@pytest.fixture
def sample_credentials() -> ArenaCredentials:
    return ArenaCredentials(
        **{
            "arena-auth-prod-v1.0": "test-auth-token",
            "cf_clearance": "test-cf-clearance",
        }
    )


@pytest.fixture
def session_manager(tmp_path, auth_manager) -> SessionManager:
    settings.session_store_file = tmp_path / "sessions.json"
    return SessionManager(auth_manager=auth_manager)
