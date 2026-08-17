from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.core.arena_client import ArenaClient
from lmarena_bridge.core.arena_client import arena_client as _default_arena_client
from lmarena_bridge.core.conversation_manager import ConversationManager
from lmarena_bridge.core.session_manager import SessionManager
from lmarena_bridge.core.token_store import TokenStore
from lmarena_bridge.core.token_store import token_store as _default_store
from lmarena_bridge.models import (
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionStreamResponse,
    ChatMessage,
    Choice,
    Usage,
)
from lmarena_bridge.utils.exceptions import (
    CloudflareChallengeError,
    EvalNotFoundError,
    RateLimitError,
    RecaptchaUnavailableError,
)

logger = structlog.get_logger("request_router")


class RequestRouter:
    """Converts OpenAI requests into Arena.ai upstream calls and routes responses.

    Uses the ArenaClient to communicate with Arena's actual Next.js streaming API.

    Eval sessions are persisted in-memory keyed by conversation key so that
    subsequent messages in the same conversation reuse the same eval_id.
    """

    def __init__(
        self,
        session_manager: SessionManager | None = None,
        conversation_manager: ConversationManager | None = None,
        arena_client: ArenaClient | None = None,
        store: TokenStore | None = None,
    ) -> None:
        self.arena_client = arena_client or _default_arena_client
        self.store = store or _default_store

        # eval_id persistence: conversation_key -> {eval_id, model_id, last_used}
        self._eval_sessions: dict[str, dict[str, Any]] = {}
        self._cleanup_lock: asyncio.Lock = asyncio.Lock()

        # Per-conversation locks so CF-block recovery for one conversation
        # never blocks other conversations' traffic.
        self._conv_locks: dict[str, asyncio.Lock] = {}

        # Keep references for session tracking (optional)
        if session_manager is None:
            from lmarena_bridge.core.session_manager import session_manager as sm
            self.session_manager = sm
        else:
            self.session_manager = session_manager

        if conversation_manager is None:
            from lmarena_bridge.core.conversation_manager import conversation_manager as cm
            self.conversation_manager = cm
        else:
            self.conversation_manager = conversation_manager

    @staticmethod
    def _get_conversation_key(
        messages: list[dict[str, Any]], explicit_id: str | None = None
    ) -> str:
        """Derive a stable key from system prompt + first user message.

        If an explicit conversation_id is provided by the client, use that
        directly. Otherwise hash the system prompt and first user message.
        """
        if explicit_id:
            return f"explicit:{explicit_id}"
        system = next(
            (m["content"] for m in messages if m.get("role") == "system"), ""
        )
        system = system if isinstance(system, str) else ""
        first_user = next(
            (m["content"] for m in messages if m.get("role") == "user"), ""
        )
        first_user = first_user if isinstance(first_user, str) else ""
        raw = f"{system}:{first_user}"
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _get_conv_lock(self, conv_key: str) -> asyncio.Lock:
        """Return a per-conversation lock, creating it on first use."""
        lock = self._conv_locks.get(conv_key)
        if lock is None:
            lock = asyncio.Lock()
            self._conv_locks[conv_key] = lock
        return lock

    async def _cleanup_stale_sessions(self) -> None:
        """Remove eval sessions that have been idle past TTL."""
        while True:
            await asyncio.sleep(300)  # every 5 minutes
            now = time.monotonic()
            stale = [
                key for key, sess in self._eval_sessions.items()
                if now - sess["last_used"] > settings.eval_session_ttl_seconds
            ]
            if stale:
                async with self._cleanup_lock:
                    for key in stale:
                        self._eval_sessions.pop(key, None)
                        self._conv_locks.pop(key, None)
                logger.info(
                    "eval_sessions_cleaned",
                    removed=len(stale),
                    remaining=len(self._eval_sessions),
                )

    @staticmethod
    def _sanitize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Strip tool calls, tool results, images, and flatten array content to plain text.

        Arena only accepts plain string ``content``.  OpenAI-format messages often
        include ``tool_use``, ``tool_result``, and ``image_url`` blocks which cause
        a 422 error when forwarded as-is.
        """
        sanitized: list[dict[str, Any]] = []
        for msg in messages:
            role = msg.get("role", "")
            content = msg.get("content", "")

            # Skip tool-related roles entirely — Arena does not support them
            if role in ("tool", "function"):
                continue

            # Flatten array content blocks to a plain string
            if isinstance(content, list):
                text_parts: list[str] = []
                for block in content:
                    if not isinstance(block, dict):
                        if isinstance(block, str):
                            text_parts.append(block)
                        continue
                    block_type = block.get("type", "")
                    if block_type == "text":
                        text_parts.append(block.get("text", ""))
                    elif block_type == "tool_result":
                        inner = block.get("content", "")
                        if isinstance(inner, list):
                            for ib in inner:
                                if isinstance(ib, dict) and ib.get("type") == "text":
                                    text_parts.append(ib.get("text", ""))
                        elif isinstance(inner, str):
                            text_parts.append(inner)
                    # tool_use and image_url blocks are silently dropped
                content = "\n".join(filter(None, text_parts))

            # Skip messages left empty after sanitization
            if not content or not isinstance(content, str) or not content.strip():
                continue

            sanitized.append({"role": role, "content": content})

        return sanitized

    def _prepare_messages(self, request: ChatCompletionRequest) -> list[dict[str, Any]]:
        """Convert OpenAI-format messages to Arena's expected shape."""
        raw = [
            {"role": msg.role, "content": msg.content}
            for msg in request.messages
        ]
        return self._sanitize_messages(raw)

    @staticmethod
    def _latest_user_message(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Extract only the latest user message for a fresh create-evaluation call.

        When rotating eval sessions mid-conversation, Arena rejects the full
        conversation history on create-evaluation. Only the latest user message
        should be sent as the initial content.
        """
        for msg in reversed(messages):
            if msg.get("role") == "user":
                return [msg]
        return messages[-1:] if messages else []

    @staticmethod
    def _cf_clearance_available(store: TokenStore) -> bool:
        """Check whether CF clearance is present in the token store."""
        return bool(store.cf_clearance)

    async def _handle_cf_blocked(self, conv_key: str) -> None:
        """Handle Cloudflare challenge: evict session, wait, check clearance, resume."""
        self._eval_sessions.pop(conv_key, None)
        logger.warning("cf_challenge_detected", conv_key=conv_key[:12])

        # Wait 30 seconds for CF challenge to resolve
        logger.info("cf_waiting_30s_for_clearance")
        await asyncio.sleep(30)

        # Check if extension has re-pushed fresh cookies with CF clearance
        if not self._cf_clearance_available(self.store):
            logger.warning(
                "cf_no_clearance_after_wait",
                hint="Waiting for extension to re-push via POST /push",
            )
            # Poll up to 5 minutes with 15s intervals
            for attempt in range(20):
                await asyncio.sleep(15)
                if self._cf_clearance_available(self.store):
                    logger.info("cf_clearance_obtained", after_seconds=(30 + (attempt + 1) * 15))
                    break
            else:
                logger.error("cf_clearance_not_obtained_after_5min")
        else:
            logger.info("cf_clearance_available")

        self.arena_client.clear_cf_blocked()

    async def chat_completion(
        self,
        request: ChatCompletionRequest,
        conversation_id: str | None = None,
    ) -> ChatCompletionResponse | AsyncGenerator[str, None]:
        """Process an OpenAI-compatible chat completion request through Arena.

        1. Resolve the model name to an Arena model ID
        2. Look up or create an evaluation session for this conversation
        3. Post the messages and collect/stream the response

        If ``conversation_id`` is provided (via X-Converstaion-Id header),
        it is used as the conversation key instead of auto-deriving one
        from the messages.
        """
        model_name = request.model
        model_id = self.store.resolve_model_id(model_name)
        messages = self._prepare_messages(request)

        # Determine conversation key for eval_id lookup
        conv_key = self._get_conversation_key(messages, explicit_id=conversation_id)

        logger.info(
            "chat_completion_start",
            model=model_name,
            model_id=model_id,
            stream=request.stream,
            message_count=len(messages),
            conv_key=conv_key[:12],
            is_new=(conv_key not in self._eval_sessions),
        )

        async with self._get_conv_lock(conv_key):
            # Check for existing eval session for this conversation
            existing = self._eval_sessions.get(conv_key)

            # Proactive rotation: if eval session has reached the message cap, create a new one
            # (never rotate a pinned eval — the user's browser conversation is the anchor)
            if (
                existing
                and not existing.get("pinned")
                and existing.get("message_count", 0) >= settings.eval_session_max_messages
            ):
                logger.info(
                    "rotating_eval_session",
                    old_eval_id=existing["eval_id"],
                    message_count=existing["message_count"],
                    conv_key=conv_key[:12],
                )
                self._eval_sessions.pop(conv_key, None)
                existing = None

            if existing:
                eval_id = existing["eval_id"]
                logger.info(
                    "reusing_evaluation",
                    eval_id=eval_id,
                    conv_key=conv_key[:12],
                )
                # Add jitter before post_to_evaluation to avoid CF profiling
                # and pace rapid agent prompts (per conversation).
                jitter = random.uniform(
                    settings.post_jitter_min_seconds,
                    settings.post_jitter_max_seconds,
                )
                logger.debug("post_eval_jitter", seconds=round(jitter, 1))
                await asyncio.sleep(jitter)

                try:
                    stream_gen = await self.arena_client.post_to_evaluation(
                        eval_id, messages, model_id=model_id
                    )
                except CloudflareChallengeError:
                    await self._handle_cf_blocked(conv_key)
                    # Create a fresh evaluation after CF recovery — only latest user msg
                    try:
                        eval_id, stream_gen = await self.arena_client.create_evaluation(
                            model_id, self._latest_user_message(messages)
                        )
                    except Exception as exc2:
                        logger.error("create_evaluation_failed_after_cf", error=str(exc2))
                        raise
                    self._eval_sessions[conv_key] = {
                        "eval_id": eval_id,
                        "model_id": model_id,
                        "last_used": time.monotonic(),
                        "message_count": 1,
                        "failure_count": 0,
                    }
                except EvalNotFoundError:
                    logger.warning(
                        "eval_not_found_evicting",
                        eval_id=eval_id,
                        conv_key=conv_key[:12],
                    )
                    self._eval_sessions.pop(conv_key, None)
                    try:
                        eval_id, stream_gen = await self.arena_client.create_evaluation(
                            model_id, self._latest_user_message(messages)
                        )
                    except Exception as exc2:
                        logger.error("create_evaluation_failed_after_404", error=str(exc2))
                        raise
                    self._eval_sessions[conv_key] = {
                        "eval_id": eval_id,
                        "model_id": model_id,
                        "last_used": time.monotonic(),
                        "message_count": 1,
                        "failure_count": 0,
                    }
                except RecaptchaUnavailableError:
                    # No fresh token from the extension. Not an eval problem:
                    # do NOT count a failure or evict/recreate (that would burn
                    # creation quota AND need another token). Surface the 503 so
                    # the client retries after the extension mints fresh tokens.
                    logger.warning(
                        "post_recaptcha_unavailable_keeping_eval",
                        eval_id=eval_id,
                        conv_key=conv_key[:12],
                    )
                    existing["last_used"] = time.monotonic()
                    raise
                except RateLimitError:
                    # Arena's rate limits are driven by eval creation, not chat
                    # posts. Evicting and recreating here would burn quota AND a
                    # reCAPTCHA token for nothing — keep the eval and surface
                    # the 429 to the client with its Retry-After.
                    logger.warning(
                        "post_rate_limited_keeping_eval",
                        eval_id=eval_id,
                        conv_key=conv_key[:12],
                    )
                    existing["last_used"] = time.monotonic()
                    raise
                except Exception as exc:
                    # Transient failures do not kill the eval. Only after
                    # repeated consecutive failures is it recreated.
                    existing["failure_count"] = existing.get("failure_count", 0) + 1
                    existing["last_used"] = time.monotonic()
                    if existing["failure_count"] < settings.eval_failure_recreate_threshold:
                        logger.warning(
                            "post_failed_keeping_eval",
                            eval_id=eval_id,
                            failures=existing["failure_count"],
                            conv_key=conv_key[:12],
                            error=str(exc),
                        )
                        raise
                    logger.warning(
                        "post_failed_recreating_eval",
                        eval_id=eval_id,
                        failures=existing["failure_count"],
                        conv_key=conv_key[:12],
                        error=str(exc),
                    )
                    self._eval_sessions.pop(conv_key, None)
                    try:
                        eval_id, stream_gen = await self.arena_client.create_evaluation(
                            model_id, self._latest_user_message(messages)
                        )
                    except CloudflareChallengeError:
                        await self._handle_cf_blocked(conv_key)
                        try:
                            eval_id, stream_gen = await self.arena_client.create_evaluation(
                                model_id, self._latest_user_message(messages)
                            )
                        except Exception as exc2:
                            logger.error("create_evaluation_failed_after_cf", error=str(exc2))
                            raise
                    except Exception as exc2:
                        logger.error("create_evaluation_failed", error=str(exc2))
                        raise
                    self._eval_sessions[conv_key] = {
                        "eval_id": eval_id,
                        "model_id": model_id,
                        "last_used": time.monotonic(),
                        "message_count": 1,
                        "failure_count": 0,
                    }
                else:
                    existing["last_used"] = time.monotonic()
                    existing["message_count"] = existing.get("message_count", 0) + 1
                    existing["failure_count"] = 0
            else:
                pinned = settings.default_eval_id or self.store.get_pinned_evaluation()
                if pinned:
                    logger.info(
                        "using_pinned_evaluation",
                        eval_id=pinned,
                        conv_key=conv_key[:12],
                    )
                    jitter = random.uniform(
                        settings.post_jitter_min_seconds,
                        settings.post_jitter_max_seconds,
                    )
                    logger.debug("post_eval_jitter", seconds=round(jitter, 1))
                    await asyncio.sleep(jitter)
                    try:
                        stream_gen = await self.arena_client.post_to_evaluation(
                            pinned, messages, model_id=model_id
                        )
                    except EvalNotFoundError:
                        logger.warning(
                            "pinned_eval_gone",
                            eval_id=pinned,
                            conv_key=conv_key[:12],
                        )
                        self.store.current_evaluation_id = None
                        pinned = None
                    if pinned:
                        self._eval_sessions[conv_key] = {
                            "eval_id": pinned,
                            "model_id": model_id,
                            "last_used": time.monotonic(),
                            "message_count": 1,
                            "failure_count": 0,
                            "pinned": True,
                        }
                        logger.info(
                            "pinned_evaluation_used",
                            eval_id=pinned,
                            conv_key=conv_key[:12],
                        )
                if not pinned:
                    try:
                        eval_id, stream_gen = await self.arena_client.create_evaluation(
                            model_id, self._latest_user_message(messages)
                        )
                    except CloudflareChallengeError:
                        await self._handle_cf_blocked(conv_key)
                        try:
                            eval_id, stream_gen = await self.arena_client.create_evaluation(
                                model_id, self._latest_user_message(messages)
                            )
                        except Exception as exc2:
                            logger.error("create_evaluation_failed_after_cf", error=str(exc2))
                            raise
                    except Exception as exc:
                        logger.error("create_evaluation_failed", error=str(exc))
                        raise
                    else:
                        self._eval_sessions[conv_key] = {
                        "eval_id": eval_id,
                        "model_id": model_id,
                        "last_used": time.monotonic(),
                        "message_count": 1,
                        "failure_count": 0,
                    }
                    logger.info(
                        "created_evaluation",
                        eval_id=eval_id,
                        conv_key=conv_key[:12],
                    )

        completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
        created = int(time.time())

        if request.stream:
            return self._stream_response(
                stream_gen, model_name, completion_id, created
            )
        else:
            return await self._non_stream_response(
                stream_gen, model_name, completion_id, created
            )

    async def _non_stream_response(
        self,
        stream_gen: AsyncGenerator[str, None],
        model_name: str,
        completion_id: str,
        created: int,
    ) -> ChatCompletionResponse:
        """Collect the full response from Arena and return as a single completion."""
        full_text = ""
        try:
            async for text_chunk in stream_gen:
                full_text += text_chunk
        except Exception as exc:
            logger.error("stream_collection_failed", error=str(exc))
            raise

        return ChatCompletionResponse(
            id=completion_id,
            created=created,
            model=model_name,
            choices=[
                Choice(
                    index=0,
                    message=ChatMessage(role="assistant", content=full_text),
                    finish_reason="stop",
                )
            ],
            usage=Usage(
                prompt_tokens=0,
                completion_tokens=0,
                total_tokens=0,
            ),
        )

    async def _stream_response(
        self,
        stream_gen: AsyncGenerator[str, None],
        model_name: str,
        completion_id: str,
        created: int,
    ) -> AsyncGenerator[str, None]:
        """Stream the Arena response as OpenAI SSE chunks."""
        first_chunk = ChatCompletionStreamResponse(
            id=completion_id,
            created=created,
            model=model_name,
            choices=[
                Choice(
                    index=0,
                    delta=ChatMessage(role="assistant", content=""),
                    finish_reason=None,
                )
            ],
        )
        yield f"data: {first_chunk.model_dump_json()}\n\n"

        try:
            async for text_chunk in stream_gen:
                chunk = ChatCompletionStreamResponse(
                    id=completion_id,
                    created=created,
                    model=model_name,
                    choices=[
                        Choice(
                            index=0,
                            delta=ChatMessage(role="assistant", content=text_chunk),
                            finish_reason=None,
                        )
                    ],
                )
                yield f"data: {chunk.model_dump_json()}\n\n"
        except Exception as exc:
            logger.error("stream_error", error=str(exc))
            err_payload = {
                "error": {
                    "message": str(exc),
                    "type": type(exc).__name__,
                    "code": getattr(exc, "code", "stream_error"),
                }
            }
            yield f"data: {json.dumps(err_payload)}\n\n"
            yield "data: [DONE]\n\n"
            return

        final_chunk = ChatCompletionStreamResponse(
            id=completion_id,
            created=created,
            model=model_name,
            choices=[
                Choice(
                    index=0,
                    delta=ChatMessage(role="assistant", content=""),
                    finish_reason="stop",
                )
            ],
        )
        yield f"data: {final_chunk.model_dump_json()}\n\n"
        yield "data: [DONE]\n\n"
