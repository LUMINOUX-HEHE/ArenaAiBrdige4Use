from __future__ import annotations

import time

import pytest

from lmarena_bridge.core.token_store import TokenStore

pytestmark = pytest.mark.asyncio


async def test_has_v3_token_prunes_stale() -> None:
    store = TokenStore()
    assert store.has_v3_token() is False

    store.v3_tokens.append({"token": "stale", "action": "chat_submit", "ts": time.time() - 130})
    assert store.has_v3_token() is False

    store.v3_tokens.append({"token": "fresh", "action": "chat_submit", "ts": time.time()})
    assert store.has_v3_token() is True


async def test_has_v2_token_expiry() -> None:
    store = TokenStore()
    store.v2_token = {"token": "x", "ts": time.time() - 130}
    assert store.has_v2_token() is False

    store.v2_token = {"token": "x", "ts": time.time()}
    assert store.has_v2_token() is True


async def test_last_token_push_tracked_on_push() -> None:
    store = TokenStore()
    assert store.last_token_push == 0.0

    store.push({"v3_tokens": [{"token": "a" * 24, "action": "chat_submit", "age_ms": 0}]})
    assert store.last_token_push > 0


async def test_max_age_filters_v3_tokens() -> None:
    stale = TokenStore()
    stale.v3_tokens.append({"token": "t", "action": "chat_submit", "ts": time.time() - 30})
    assert stale.has_v3_token(max_age=10.0) is False
    assert stale.pop_v3_token(max_age=10.0) is None

    fresh = TokenStore()
    fresh.v3_tokens.append({"token": "t", "action": "chat_submit", "ts": time.time() - 5})
    assert fresh.has_v3_token(max_age=10.0) is True
    assert fresh.pop_v3_token(max_age=10.0) == "t"

    mixed = TokenStore()
    mixed.v3_tokens.append({"token": "old", "action": "chat_submit", "ts": time.time() - 30})
    mixed.v3_tokens.append({"token": "new", "action": "chat_submit", "ts": time.time() - 5})
    assert mixed.has_v3_token(max_age=10.0) is True
    assert mixed.pop_v3_token(max_age=10.0) == "new"
    assert mixed.has_v3_token() is False


async def test_max_age_filters_v2_token() -> None:
    stale = TokenStore()
    stale.v2_token = {"token": "x", "ts": time.time() - 30}
    assert stale.has_v2_token(max_age=10.0) is False
    assert stale.pop_v2_token(max_age=10.0) is None

    fresh = TokenStore()
    fresh.v2_token = {"token": "y", "ts": time.time() - 30}
    assert fresh.has_v2_token(max_age=60.0) is True
    assert fresh.pop_v2_token(max_age=60.0) == "y"
    assert fresh.v2_token is None
