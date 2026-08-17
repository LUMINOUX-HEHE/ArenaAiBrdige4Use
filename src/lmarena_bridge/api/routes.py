from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, Header
from fastapi.responses import StreamingResponse

from lmarena_bridge.api.dependencies import get_request_router, verify_admin
from lmarena_bridge.core.arena_client import arena_client
from lmarena_bridge.core.request_router import RequestRouter
from lmarena_bridge.core.token_store import token_store
from lmarena_bridge.models import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ModelInfo,
    ModelsResponse,
)

router = APIRouter()
logger = structlog.get_logger("api.routes")


@router.get("/v1/models", response_model=ModelsResponse)
async def list_models() -> ModelsResponse:
    """List available models from the token store (pushed by browser extension).

    Falls back to a default list if no models have been pushed yet.
    """
    model_names = token_store.get_model_names()

    if model_names:
        return ModelsResponse(
            data=[ModelInfo(id=name, owned_by="arena.ai") for name in model_names]
        )

    # Fallback: return well-known Arena models with current arena.ai IDs
    # (names must match MODEL_ID_MAP so resolve_model_id succeeds).
    # The browser extension's __NEXT_DATA__ parsing overrides these at runtime.
    default_models = [
        # OpenAI
        "gpt-5.5-instant",
        "gpt-5.4",
        "gpt-5.2-high",
        "gpt-5.2",
        "gpt-5.1-high",
        "gpt-5.1",
        "gpt-5.4-mini-high",
        "gpt-4.1-2025-04-14",
        "gpt-4o",
        "gpt-4o-mini",
        # Google Gemini
        "gemini-3-flash",
        "gemini-3.1-pro-preview",
        "gemini-3.1-flash-lite",
        "gemini-2.5-pro",
        "gemini-2.5-flash",
        "gemini-2.0-flash",
        # Anthropic Claude
        "claude-sonnet-4-6",
        "claude-sonnet-4-5-20250929",
        "claude-sonnet-4-5-20250929-thinking-32k",
        "claude-haiku-4-5-20251001",
        "claude-sonnet-4-20250514",
        # xAI Grok
        "grok-4.20-beta-0309-reasoning",
        "grok-4.20-multi-agent-beta-0309",
        "grok-4.5",
        # Alibaba Qwen
        "qwen3.5-397b-a17b",
        "qwen3.6-max-preview",
        "qwen3-max-preview",
        "qwen3.5-122b-a10b",
        "qwen3-vl-235b-a22b-instruct",
        "qwen3-235b-a22b",
        # Zhipu GLM
        "glm-5.1",
        "glm-5v-turbo",
        "glm-5",
        "glm-4.7",
        # MiniMax
        "minimax-m3",
        "minimax-m2.7",
        # Moonshot AI
        "kimi-k2.5-instant",
        "kimi-k2.6",
        # Mistral
        "mistral-large-3",
        # Meta
        "llama-4-maverick",
        # DeepSeek
        "deepseek-v4-flash",
        "deepseek-v4-pro",
        # MIMO
        "mimo-v2.5-pro",
        "mimo-v2.5",
    ]
    return ModelsResponse(
        data=[ModelInfo(id=m, owned_by="arena.ai") for m in default_models]
    )


@router.post("/v1/chat/completions", response_model=None)
async def chat_completions(
    request: ChatCompletionRequest,
    request_router: Annotated[RequestRouter, Depends(get_request_router)],
    conversation_id: Annotated[str | None, Header(alias="X-Converstaion-Id")] = None,
    conversation_id_correct: Annotated[str | None, Header(alias="X-Conversation-Id")] = None,
) -> ChatCompletionResponse | StreamingResponse:
    """OpenAI-compatible chat completion endpoint.

    Routes requests through Arena.ai's actual API using the ArenaClient.
    Requires the browser extension to be connected and supplying tokens.

    Provide ``X-Conversation-Id`` header (or legacy ``X-Converstaion-Id``)
    to pin all messages to the same evaluation session. Without it, the
    session is auto-derived from the system prompt + first user message.
    """
    conversation_id = conversation_id or conversation_id_correct
    if not token_store.active:
        logger.warning(
            "token_store_inactive",
            hint="Browser extension may not be connected. Push cookies/tokens via POST /push",
        )

    result = await request_router.chat_completion(request, conversation_id=conversation_id)

    if request.stream:
        async def sse_stream() -> AsyncGenerator[str, None]:
            async for chunk in result:  # type: ignore[union-attr]
                yield chunk

        return StreamingResponse(sse_stream(), media_type="text/event-stream")

    return result  # type: ignore[return-value]


@router.post("/session/reset", dependencies=[Depends(verify_admin)])
async def reset_eval_session(
    request_router: Annotated[RequestRouter, Depends(get_request_router)],
) -> dict[str, str]:
    """Reset the active evaluation session.

    Clears the cached evaluation ID so the next request creates a fresh evaluation.
    Useful for manual recovery when the upstream rate limit is hit.
    """
    arena_client.reset_session()
    request_router._eval_sessions.clear()
    request_router._conv_locks.clear()
    logger.info("eval_session_reset_via_api")
    return {"status": "ok"}
