from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import cast

import pytest

from lmarena_bridge.config import settings
from lmarena_bridge.core.arena_client import ArenaClient
from lmarena_bridge.core.request_router import RequestRouter
from lmarena_bridge.core.token_store import TokenStore
from lmarena_bridge.models import ChatCompletionRequest, ChatMessage
from lmarena_bridge.utils.exceptions import (
    RateLimitError,
    RecaptchaUnavailableError,
    UpstreamError,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def no_jitter(monkeypatch: pytest.MonkeyPatch) -> None:
    """Zero the per-conversation post jitter so tests don't sleep."""
    monkeypatch.setattr(settings, "post_jitter_min_seconds", 0.0)
    monkeypatch.setattr(settings, "post_jitter_max_seconds", 0.0)


class FakeArenaClient:
    """Minimal arena client double that can inject post failures."""

    def __init__(self) -> None:
        self.post_errors: list[Exception] = []
        self.create_calls = 0

    @staticmethod
    async def _empty_gen() -> AsyncGenerator[str, None]:
        if False:
            yield ""

    async def post_to_evaluation(
        self, eval_id: str, messages: list[dict[str, object]], model_id: str | None = None
    ) -> AsyncGenerator[str, None]:
        if self.post_errors:
            raise self.post_errors.pop(0)
        return self._empty_gen()

    async def create_evaluation(
        self, model_id: str, messages: list[dict[str, object]]
    ) -> tuple[str, AsyncGenerator[str, None]]:
        self.create_calls += 1
        return f"eval-{self.create_calls}", self._empty_gen()


def _router() -> tuple[RequestRouter, FakeArenaClient]:
    fake = FakeArenaClient()
    router = RequestRouter(arena_client=cast(ArenaClient, fake), store=TokenStore())
    return router, fake


def _request(text: str = "hello") -> ChatCompletionRequest:
    return ChatCompletionRequest(
        model="gpt-4o",
        messages=[ChatMessage(role="user", content=text)],
    )


async def test_post_rate_limit_preserves_eval() -> None:
    """A 429 on post must NOT evict/recreate the eval — creation is the quota."""
    router, fake = _router()
    await router.chat_completion(_request())
    conv_key = next(iter(router._eval_sessions))
    eval_id = router._eval_sessions[conv_key]["eval_id"]

    fake.post_errors = [RateLimitError(retry_after="5", body="too many")]
    with pytest.raises(RateLimitError):
        await router.chat_completion(_request())

    assert conv_key in router._eval_sessions
    assert router._eval_sessions[conv_key]["eval_id"] == eval_id
    assert fake.create_calls == 1


async def test_transient_post_failure_preserves_eval() -> None:
    """A single transient post failure keeps the eval (no quota churn)."""
    router, fake = _router()
    await router.chat_completion(_request())
    conv_key = next(iter(router._eval_sessions))
    eval_id = router._eval_sessions[conv_key]["eval_id"]

    fake.post_errors = [UpstreamError("transient", status_code=502)]
    with pytest.raises(UpstreamError):
        await router.chat_completion(_request())

    assert router._eval_sessions[conv_key]["eval_id"] == eval_id
    assert router._eval_sessions[conv_key]["failure_count"] == 1
    assert fake.create_calls == 1


async def test_repeated_failures_recreate_eval() -> None:
    """Only after repeated consecutive failures is a fresh eval created (and the
    request recovers — recreate succeeds instead of propagating)."""
    router, fake = _router()
    await router.chat_completion(_request())
    conv_key = next(iter(router._eval_sessions))

    fake.post_errors = [UpstreamError("e1", status_code=502), UpstreamError("e2", status_code=502)]
    with pytest.raises(UpstreamError):
        await router.chat_completion(_request())

    await router.chat_completion(_request())

    assert fake.create_calls == 2
    assert router._eval_sessions[conv_key]["eval_id"] == "eval-2"
    assert router._eval_sessions[conv_key]["failure_count"] == 0


async def test_post_recaptcha_unavailable_keeps_eval() -> None:
    """No fresh reCAPTCHA token is not an eval problem: 503 surfaces, no
    failure counted, no eviction (recreation would need a token too)."""
    router, fake = _router()
    await router.chat_completion(_request())
    conv_key = next(iter(router._eval_sessions))
    eval_id = router._eval_sessions[conv_key]["eval_id"]

    fake.post_errors = [RecaptchaUnavailableError()]
    with pytest.raises(RecaptchaUnavailableError):
        await router.chat_completion(_request())

    assert router._eval_sessions[conv_key]["eval_id"] == eval_id
    assert router._eval_sessions[conv_key]["failure_count"] == 0
    assert fake.create_calls == 1


async def test_success_resets_failure_counter() -> None:
    """A success between failures resets the recreate counter."""
    router, fake = _router()
    await router.chat_completion(_request())
    conv_key = next(iter(router._eval_sessions))

    fake.post_errors = [UpstreamError("e1", status_code=502)]
    with pytest.raises(UpstreamError):
        await router.chat_completion(_request())

    await router.chat_completion(_request())
    assert router._eval_sessions[conv_key]["failure_count"] == 0

    fake.post_errors = [UpstreamError("e2", status_code=502)]
    with pytest.raises(UpstreamError):
        await router.chat_completion(_request())

    assert router._eval_sessions[conv_key]["eval_id"] == "eval-1"
    assert fake.create_calls == 1
