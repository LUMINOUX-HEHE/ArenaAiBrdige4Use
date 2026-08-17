from __future__ import annotations

import pytest

from lmarena_bridge.models import SessionStatus
from lmarena_bridge.utils.exceptions import ExpiredSessionError

pytestmark = pytest.mark.asyncio


async def test_create_session(session_manager, sample_credentials) -> None:
    session = await session_manager.create_session(
        sample_credentials, validate=False
    )
    assert session.status == SessionStatus.ACTIVE
    assert session.user_id == "default"


async def test_session_persistence(session_manager, sample_credentials) -> None:
    session = await session_manager.create_session(sample_credentials, validate=False)
    sid = session.id

    # Simulate a fresh manager loading from the same store
    from lmarena_bridge.core.session_manager import SessionManager

    fresh = SessionManager(auth_manager=session_manager.auth_manager)
    await fresh.initialize()
    loaded = await fresh.get_session(sid)
    assert loaded.id == sid
    assert loaded.status == SessionStatus.ACTIVE


async def test_mark_expired(session_manager, sample_credentials) -> None:
    session = await session_manager.create_session(sample_credentials, validate=False)
    await session_manager.mark_session_expired(session.id, "test expiry")
    with pytest.raises(ExpiredSessionError):
        await session_manager.get_session(session.id)


async def test_replace_credentials(session_manager, sample_credentials) -> None:
    session = await session_manager.create_session(sample_credentials, validate=False)
    new_creds = sample_credentials.model_copy()
    new_creds.arena_auth_prod_v1_0 = "replaced"
    updated = await session_manager.replace_credentials(session.id, new_creds, validate=False)
    decrypted = session_manager.auth_manager.decrypt_credentials(updated.credentials)
    assert decrypted.arena_auth_prod_v1_0 == "replaced"
