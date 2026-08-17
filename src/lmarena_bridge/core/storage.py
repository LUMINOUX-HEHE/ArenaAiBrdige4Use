from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.models import Conversation, UserSession

logger = structlog.get_logger("storage")


class Storage(ABC):
    """Abstract persistence layer for sessions and conversations."""

    @abstractmethod
    async def load_sessions(self) -> dict[str, UserSession]:
        """Return all persisted sessions keyed by session id."""

    @abstractmethod
    async def save_sessions(self, sessions: dict[str, UserSession]) -> None:
        """Persist the entire session map."""

    @abstractmethod
    async def load_conversations(self) -> dict[str, Conversation]:
        """Return all persisted conversations keyed by conversation id."""

    @abstractmethod
    async def save_conversations(self, conversations: dict[str, Conversation]) -> None:
        """Persist the entire conversation map."""


class JsonStorage(Storage):
    """File-based JSON storage. Uses atomic writes."""

    def __init__(
        self,
        sessions_path: Path | None = None,
        conversations_path: Path | None = None,
    ) -> None:
        self.sessions_path = sessions_path or settings.session_store_file
        self.conversations_path = conversations_path or (
            settings.session_store_file.parent / "conversations.json"
        )
        self.sessions_path.parent.mkdir(parents=True, exist_ok=True)

    def _load_json(self, path: Path) -> list[dict[str, Any]]:
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, list):
                logger.warning("storage_file_not_list", path=str(path))
                return []
            return data
        except json.JSONDecodeError:
            logger.exception("storage_file_invalid_json", path=str(path))
            return []

    def _save_json(self, path: Path, items: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(items, indent=2), encoding="utf-8")
        tmp.replace(path)

    async def load_sessions(self) -> dict[str, UserSession]:
        raw = self._load_json(self.sessions_path)
        sessions: dict[str, UserSession] = {}
        for item in raw:
            try:
                session = UserSession.model_validate(item)
                sessions[session.id] = session
            except Exception:
                logger.exception("session_load_error", item=item)
        logger.debug("sessions_loaded", count=len(sessions), path=str(self.sessions_path))
        return sessions

    async def save_sessions(self, sessions: dict[str, UserSession]) -> None:
        payload = [session.model_dump(mode="json") for session in sessions.values()]
        self._save_json(self.sessions_path, payload)
        logger.debug("sessions_saved", count=len(sessions), path=str(self.sessions_path))

    async def load_conversations(self) -> dict[str, Conversation]:
        raw = self._load_json(self.conversations_path)
        conversations: dict[str, Conversation] = {}
        for item in raw:
            try:
                conversation = Conversation.model_validate(item)
                conversations[conversation.id] = conversation
            except Exception:
                logger.exception("conversation_load_error", item=item)
        logger.debug(
            "conversations_loaded",
            count=len(conversations),
            path=str(self.conversations_path),
        )
        return conversations

    async def save_conversations(self, conversations: dict[str, Conversation]) -> None:
        payload = [conversation.model_dump(mode="json") for conversation in conversations.values()]
        self._save_json(self.conversations_path, payload)
        logger.debug(
            "conversations_saved",
            count=len(conversations),
            path=str(self.conversations_path),
        )


class InMemoryStorage(Storage):
    """Non-persistent storage for tests and ephemeral deployments."""

    def __init__(self) -> None:
        self._sessions: dict[str, UserSession] = {}
        self._conversations: dict[str, Conversation] = {}

    async def load_sessions(self) -> dict[str, UserSession]:
        return dict(self._sessions)

    async def save_sessions(self, sessions: dict[str, UserSession]) -> None:
        self._sessions = dict(sessions)

    async def load_conversations(self) -> dict[str, Conversation]:
        return dict(self._conversations)

    async def save_conversations(self, conversations: dict[str, Conversation]) -> None:
        self._conversations = dict(conversations)
