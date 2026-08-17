from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest

from lmarena_bridge.core.arena_client import ArenaClient
from lmarena_bridge.core.token_store import TokenStore
from lmarena_bridge.utils.retry import RetryExhaustedError

pytestmark = pytest.mark.asyncio


class MockStreamResponse:
    """Minimal mock of an httpx streaming response."""

    def __init__(self, status_code: int = 200, lines: list[str] | None = None) -> None:
        self.status_code = status_code
        self.headers: dict[str, str] = {}
        self._lines = lines or []

    async def aclose(self) -> None:
        pass

    async def aread(self) -> bytes:
        return "".join(f"{line}\n" for line in self._lines).encode() if self._lines else b""

    async def aiter_lines(self) -> AsyncGenerator[str, None]:
        for line in self._lines:
            yield line


@pytest.fixture
def client() -> ArenaClient:
    store = TokenStore()
    store.cookies["arena-user-id"] = "test-user"
    store.cookies["arena-auth-prod-v1.0"] = "test-auth"
    return ArenaClient(store=store)


def _make_msg(text: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": text}]


async def _drain(gen: AsyncGenerator[str, None]) -> None:
    async for _ in gen:
        pass


async def test_session_reuse_across_requests(client: ArenaClient) -> None:
    """Same model across 3 requests: each creates a fresh eval."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        eval_id_1, gen1 = await client.create_evaluation("model-a", _make_msg("first"))
        await _drain(gen1)
        assert client._do_create_evaluation_stream.call_count == 1  # type: ignore[attr-defined]
        assert client._do_post_to_evaluation_stream.call_count == 0  # type: ignore[attr-defined]

        eval_id_2, gen2 = await client.create_evaluation("model-a", _make_msg("second"))
        await _drain(gen2)
        assert client._do_create_evaluation_stream.call_count == 2  # type: ignore[attr-defined]
        assert client._do_post_to_evaluation_stream.call_count == 0  # type: ignore[attr-defined]

        eval_id_3, gen3 = await client.create_evaluation("model-a", _make_msg("third"))
        await _drain(gen3)
        assert client._do_create_evaluation_stream.call_count == 3  # type: ignore[attr-defined]
        assert client._do_post_to_evaluation_stream.call_count == 0  # type: ignore[attr-defined]

        assert eval_id_1 != eval_id_2 != eval_id_3


async def test_session_reset_on_model_change(client: ArenaClient) -> None:
    """Model change forces a new evaluation."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        eval_id_1, gen1 = await client.create_evaluation("model-a", _make_msg("hello"))
        await _drain(gen1)

        eval_id_2, gen2 = await client.create_evaluation("model-b", _make_msg("world"))
        await _drain(gen2)

        assert client._do_create_evaluation_stream.call_count == 2  # type: ignore[attr-defined]
        assert eval_id_1 != eval_id_2


async def test_session_reset_after_max_messages(client: ArenaClient) -> None:
    """Every request creates a fresh evaluation (no reuse)."""
    client._eval_max_messages = 2
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        eval_id_1, gen1 = await client.create_evaluation("model-a", _make_msg("msg1"))
        await _drain(gen1)

        eval_id_2, gen2 = await client.create_evaluation("model-a", _make_msg("msg2"))
        await _drain(gen2)
        assert eval_id_1 != eval_id_2
        assert client._do_create_evaluation_stream.call_count == 2  # type: ignore[attr-defined]

        eval_id_3, gen3 = await client.create_evaluation("model-a", _make_msg("msg3"))
        await _drain(gen3)
        assert client._do_create_evaluation_stream.call_count == 3  # type: ignore[attr-defined]
        assert eval_id_1 != eval_id_3


async def test_retry_exhausted_raises_when_no_old_session(client: ArenaClient) -> None:
    """RetryExhaustedError propagates when there is no existing session to fall back to."""
    with patch.object(
        client,
        "_do_create_evaluation_stream",
        AsyncMock(side_effect=RetryExhaustedError("exhausted")),
    ):
        with pytest.raises(RetryExhaustedError):
            await client.create_evaluation("model-a", _make_msg("first"))

        assert client._active_eval_id is None
        assert client._eval_message_count == 0


async def test_rate_limit_on_new_eval_raises(client: ArenaClient) -> None:
    """RetryExhaustedError on create_evaluation propagates (no fallback)."""
    with patch.object(
        client,
        "_do_create_evaluation_stream",
        AsyncMock(side_effect=RetryExhaustedError("rate limited")),
    ):
        with pytest.raises(RetryExhaustedError):
            await client.create_evaluation("model-a", _make_msg("test"))


async def test_eval_message_count_tracking(client: ArenaClient) -> None:
    """Message count is 1 for each request (fresh eval every time)."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        _, gen1 = await client.create_evaluation("model-a", _make_msg("msg1"))
        await _drain(gen1)
        assert client._eval_message_count == 1

        _, gen2 = await client.create_evaluation("model-a", _make_msg("msg2"))
        await _drain(gen2)
        assert client._eval_message_count == 1

        _, gen3 = await client.create_evaluation("model-a", _make_msg("msg3"))
        await _drain(gen3)
        assert client._eval_message_count == 1


async def test_post_to_evaluation_500_falls_back_to_create(client: ArenaClient) -> None:
    """No post-to-evaluation — every request creates a fresh eval."""
    mock_200 = MockStreamResponse(status_code=200, lines=["a0:\"ok\""])

    with patch.object(
        client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_200)
    ):
        eval_id, gen = await client.create_evaluation("model-a", _make_msg("test"))
        await _drain(gen)

        assert client._do_create_evaluation_stream.call_count == 1  # type: ignore[attr-defined]


async def test_post_to_evaluation_400_falls_back_to_create(client: ArenaClient) -> None:
    """No post-to-evaluation — every request creates a fresh eval."""
    mock_200 = MockStreamResponse(status_code=200, lines=["a0:\"ok\""])

    with patch.object(
        client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_200)
    ):
        eval_id, gen = await client.create_evaluation("model-a", _make_msg("test"))
        await _drain(gen)

        assert client._do_create_evaluation_stream.call_count == 1  # type: ignore[attr-defined]


async def test_reuses_eval_within_time_window(client: ArenaClient) -> None:
    """No reuse — every request creates a fresh eval."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        eval_id, gen = await client.create_evaluation("model-a", _make_msg("test"))
        await _drain(gen)

        assert client._do_create_evaluation_stream.call_count == 1  # type: ignore[attr-defined]


async def test_creates_new_eval_after_window_expires(client: ArenaClient) -> None:
    """Every request creates a fresh eval regardless of time."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])

    with (
        patch.object(client, "_do_create_evaluation_stream", AsyncMock(return_value=mock_resp)),
        patch.object(client, "_do_post_to_evaluation_stream", AsyncMock(return_value=mock_resp)),
    ):
        eval_id_1, gen1 = await client.create_evaluation("model-a", _make_msg("test1"))
        await _drain(gen1)
        assert client._do_create_evaluation_stream.call_count == 1  # type: ignore[attr-defined]
        assert client._eval_message_count == 1

        eval_id_2, gen2 = await client.create_evaluation("model-a", _make_msg("test2"))
        await _drain(gen2)
        assert client._do_create_evaluation_stream.call_count == 2  # type: ignore[attr-defined]
        assert client._eval_message_count == 1
        assert eval_id_1 != eval_id_2


async def test_multi_turn_conversation_creates_fresh_eval(client: ArenaClient) -> None:
    """Each turn creates a fresh evaluation (no reuse)."""
    mock_resp = MockStreamResponse(lines=["a0:\"ok\""])
    mock_create = AsyncMock(return_value=mock_resp)
    mock_post = AsyncMock(return_value=mock_resp)

    with (
        patch.object(client, "_do_create_evaluation_stream", mock_create),
        patch.object(client, "_do_post_to_evaluation_stream", mock_post),
    ):
        turn1_msgs = [{"role": "user", "content": "Hello, write code for X"}]
        eval_id_1, gen1 = await client.create_evaluation("model-a", turn1_msgs)
        await _drain(gen1)

        assert mock_create.call_count == 1
        assert mock_post.call_count == 0
        assert client._eval_message_count == 1

        turn2_msgs = [
            {"role": "user", "content": "Hello, write code for X"},
            {"role": "assistant", "content": "Here is the code..."},
            {"role": "user", "content": "Now add error handling"},
        ]
        eval_id_2, gen2 = await client.create_evaluation("model-a", turn2_msgs)
        await _drain(gen2)

        assert mock_create.call_count == 2
        assert mock_post.call_count == 0
        assert eval_id_2 != eval_id_1
        assert client._eval_message_count == 1


async def test_reset_session_method(client: ArenaClient) -> None:
    """reset_session clears all session state."""
    client._active_eval_id = "test-eval"
    client._active_eval_model_id = "model-a"
    client._eval_message_count = 5

    client.reset_session()

    assert client._active_eval_id is None
    assert client._active_eval_model_id is None
    assert client._eval_message_count == 0
