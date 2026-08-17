from __future__ import annotations

import time

import pytest

from lmarena_bridge.config import settings
from lmarena_bridge.core.arena_client import ArenaClient
from lmarena_bridge.core.token_store import TokenStore
from lmarena_bridge.utils.exceptions import RecaptchaUnavailableError

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def fast_recaptcha_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bound the token wait so tests don't sleep 10s."""
    monkeypatch.setattr(settings, "recaptcha_token_wait_seconds", 0.4)
    monkeypatch.setattr(settings, "recaptcha_token_max_age_seconds", 20.0)


async def test_wait_returns_immediately_when_never_pushed() -> None:
    """No token push ever => nothing is coming, fire without a token."""
    client = ArenaClient(store=TokenStore())
    await client._wait_for_recaptcha_token()
    await client._wait_for_recaptcha_token(allow_v2=True)


async def test_wait_returns_when_fresh_token_buffered() -> None:
    store = TokenStore()
    store.last_token_push = time.time()
    store.v3_tokens.append({"token": "fresh", "action": "chat_submit", "ts": time.time()})
    client = ArenaClient(store=store)

    await client._wait_for_recaptcha_token()
    assert store.has_v3_token()


async def test_wait_raises_when_token_queue_exhausted() -> None:
    """Extension pushes tokens but rapid prompts drained the queue."""
    store = TokenStore()
    store.last_token_push = time.time()
    client = ArenaClient(store=store)

    with pytest.raises(RecaptchaUnavailableError) as exc:
        await client._wait_for_recaptcha_token()
    assert exc.value.status_code == 503
    assert exc.value.code == "recaptcha_unavailable"


async def test_wait_ignores_stale_tokens() -> None:
    """Tokens older than recaptcha_token_max_age_seconds are not usable."""
    store = TokenStore()
    store.last_token_push = time.time()
    store.v3_tokens.append({"token": "stale", "action": "chat_submit", "ts": time.time() - 30})
    client = ArenaClient(store=store)

    with pytest.raises(RecaptchaUnavailableError):
        await client._wait_for_recaptcha_token()


async def test_wait_allow_v2_accepts_fresh_v2() -> None:
    store = TokenStore()
    store.last_token_push = time.time()
    store.v2_token = {"token": "v2", "ts": time.time()}
    client = ArenaClient(store=store)

    await client._wait_for_recaptcha_token(allow_v2=True)
