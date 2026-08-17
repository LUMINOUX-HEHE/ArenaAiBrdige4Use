from __future__ import annotations

import pytest

from lmarena_bridge.core.conversation_manager import ConversationManager

pytestmark = pytest.mark.asyncio


async def test_create_and_reuse_conversation() -> None:
    mgr = ConversationManager()
    c1 = await mgr.create_conversation("session-1", upstream_conversation_id="up-1", model="gpt-4")
    c2 = await mgr.reuse_or_create("session-1", c1.id, model="gpt-4")
    assert c1.id == c2.id
    c3 = await mgr.reuse_or_create("session-1", "missing", model="gpt-4")
    assert c3.id != c1.id


async def test_cleanup_old_conversations() -> None:
    from datetime import datetime, timedelta, timezone

    mgr = ConversationManager()
    c = await mgr.create_conversation("session-1", upstream_conversation_id="up-1")
    # Pretend the conversation is closed and very old
    c.status = "closed"
    c.last_activity_at = datetime.now(timezone.utc) - timedelta(seconds=7200)
    removed = await mgr.cleanup()
    assert removed == 1
    assert await mgr.get_conversation(c.id) is None
