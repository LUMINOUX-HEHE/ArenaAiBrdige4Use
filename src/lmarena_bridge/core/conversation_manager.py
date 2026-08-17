from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.core.metrics import MetricsCollector
from lmarena_bridge.core.storage import JsonStorage, Storage
from lmarena_bridge.models import Conversation, ConversationStatus

logger = structlog.get_logger("conversation_manager")


class ConversationManager:
    """Manages per-session conversation state with pluggable persistence."""

    def __init__(
        self, storage: Storage | None = None, metrics: MetricsCollector | None = None
    ) -> None:
        self.storage = storage or JsonStorage()
        self.metrics = metrics
        self._lock = asyncio.Lock()
        self._conversations: dict[str, Conversation] = {}

    async def initialize(self) -> None:
        self._conversations = await self.storage.load_conversations()
        logger.info("conversations_loaded", count=len(self._conversations))

    async def _persist(self) -> None:
        await self.storage.save_conversations(self._conversations)

    async def create_conversation(
        self, session_id: str, upstream_conversation_id: str | None = None, model: str | None = None
    ) -> Conversation:
        conversation = Conversation(
            session_id=session_id,
            upstream_conversation_id=upstream_conversation_id,
            model=model,
            status=ConversationStatus.ACTIVE,
        )
        async with self._lock:
            self._conversations[conversation.id] = conversation
            await self._persist()
        logger.info(
            "conversation_created",
            conversation_id=conversation.id,
            session_id=session_id,
            upstream_id=upstream_conversation_id,
        )
        if self.metrics:
            self.metrics.inc("conversations_created")
        return conversation

    async def get_conversation(self, conversation_id: str) -> Conversation | None:
        async with self._lock:
            return self._conversations.get(conversation_id)

    async def reuse_or_create(
        self,
        session_id: str,
        requested_conversation_id: str | None,
        model: str | None,
        upstream_conversation_id: str | None = None,
    ) -> Conversation:
        if requested_conversation_id:
            conversation = await self.get_conversation(requested_conversation_id)
            if conversation and conversation.session_id == session_id:
                conversation.touch()
                async with self._lock:
                    await self._persist()
                return conversation
        return await self.create_conversation(
            session_id=session_id,
            upstream_conversation_id=upstream_conversation_id,
            model=model,
        )

    async def mark_failed(self, conversation_id: str, reason: str) -> None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation:
                conversation.status = ConversationStatus.FAILED
                conversation.touch()
                await self._persist()
        logger.warning("conversation_marked_failed", conversation_id=conversation_id, reason=reason)
        if self.metrics:
            self.metrics.inc("conversations_failed")

    async def mark_recovered(self, conversation_id: str, upstream_id: str | None = None) -> None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation:
                conversation.status = ConversationStatus.ACTIVE
                if upstream_id:
                    conversation.upstream_conversation_id = upstream_id
                conversation.touch()
                await self._persist()
        if self.metrics:
            self.metrics.inc("conversations_recovered")

    async def close_conversation(self, conversation_id: str) -> None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation:
                conversation.status = ConversationStatus.CLOSED
                conversation.touch()
                await self._persist()

    async def record_message(self, conversation_id: str) -> None:
        async with self._lock:
            conversation = self._conversations.get(conversation_id)
            if conversation:
                conversation.message_count += 1
                conversation.touch()
                await self._persist()

    async def list_active(self, session_id: str | None = None) -> list[Conversation]:
        async with self._lock:
            conversations = list(self._conversations.values())
        if session_id:
            conversations = [c for c in conversations if c.session_id == session_id]
        return conversations

    async def cleanup(self) -> int:
        """Remove closed conversations and stale non-active conversations beyond TTL."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.conversation_ttl_seconds)
        removed = 0
        async with self._lock:
            for cid in list(self._conversations.keys()):
                conversation = self._conversations[cid]
                should_remove = conversation.status == ConversationStatus.CLOSED
                should_remove = should_remove or (
                    conversation.last_activity_at < cutoff
                    and conversation.status != ConversationStatus.ACTIVE
                )
                if should_remove:
                    del self._conversations[cid]
                    removed += 1
            if removed:
                await self._persist()
        logger.info("conversation_cleanup_complete", removed=removed)
        return removed

    async def to_snapshot(self, session_id: str | None = None) -> list[dict[str, Any]]:
        conversations = await self.list_active(session_id)
        return [c.model_dump(mode="json") for c in conversations]


# Global singleton. Call ``await conversation_manager.initialize()`` at startup.
conversation_manager = ConversationManager()
