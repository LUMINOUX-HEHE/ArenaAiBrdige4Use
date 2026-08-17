from __future__ import annotations

import asyncio

import structlog

from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.metrics import MetricsCollector
from lmarena_bridge.core.storage import JsonStorage, Storage
from lmarena_bridge.models import ArenaCredentials, SessionStatus, UserSession
from lmarena_bridge.utils.exceptions import ExpiredSessionError, InvalidCredentialsError

logger = structlog.get_logger("session_manager")


class SessionManager:
    """Persistent, async-safe manager of user sessions backed by pluggable storage."""

    def __init__(
        self,
        auth_manager: AuthManager | None = None,
        storage: Storage | None = None,
        metrics: MetricsCollector | None = None,
    ) -> None:
        self.auth_manager = auth_manager or AuthManager()
        self.storage = storage or JsonStorage()
        self.metrics = metrics
        self._lock = asyncio.Lock()
        self._sessions: dict[str, UserSession] = {}

    async def _load(self) -> None:
        self._sessions = await self.storage.load_sessions()
        logger.info("sessions_loaded", count=len(self._sessions))

    async def _persist(self) -> None:
        await self.storage.save_sessions(self._sessions)

    async def initialize(self) -> None:
        await self._load()

    async def create_session(
        self, credentials: ArenaCredentials, user_id: str = "default", validate: bool = True
    ) -> UserSession:
        stored = self.auth_manager.store_credentials(credentials)
        session = UserSession(
            user_id=user_id,
            credentials=stored,
            status=SessionStatus.VALIDATING,
        )
        async with self._lock:
            self._sessions[session.id] = session
            await self._persist()

        if validate:
            try:
                await self.auth_manager.validate(session)
            except Exception as exc:
                logger.warning(
                    "session_validation_failed_on_create", session_id=session.id, error=str(exc)
                )
            async with self._lock:
                await self._persist()
        else:
            session.status = SessionStatus.ACTIVE
            async with self._lock:
                await self._persist()

        if self.metrics:
            self.metrics.inc("sessions_created")
        return session

    async def replace_credentials(
        self, session_id: str, credentials: ArenaCredentials, validate: bool = True
    ) -> UserSession:
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                raise InvalidCredentialsError(f"Session {session_id} not found")
            session.credentials = self.auth_manager.store_credentials(credentials)
            session.status = SessionStatus.VALIDATING
            session.last_error_message = None

        if validate:
            try:
                await self.auth_manager.validate(session)
            except Exception as exc:
                logger.warning(
                    "credential_replacement_validation_failed",
                    session_id=session.id,
                    error=str(exc),
                )
            async with self._lock:
                await self._persist()
        else:
            session.status = SessionStatus.ACTIVE
            async with self._lock:
                await self._persist()

        if self.metrics:
            self.metrics.inc("sessions_replaced")
        return session

    async def get_session(self, session_id: str) -> UserSession:
        async with self._lock:
            session = self._sessions.get(session_id)
        if not session:
            raise InvalidCredentialsError(f"Session {session_id} not found")
        if session.status in (SessionStatus.EXPIRED, SessionStatus.INVALID):
            raise ExpiredSessionError(
                f"Session {session_id} is {session.status.value}: {session.last_error_message}"
            )
        return session

    async def get_or_create_session(
        self, credentials: ArenaCredentials | None, session_id: str | None
    ) -> UserSession:
        if credentials is not None:
            return await self.create_session(credentials)
        if session_id:
            return await self.get_session(session_id)
        raise InvalidCredentialsError("Provide either session credentials or a session id")

    async def list_sessions(self) -> list[UserSession]:
        async with self._lock:
            return list(self._sessions.values())

    async def delete_session(self, session_id: str) -> bool:
        async with self._lock:
            removed = session_id in self._sessions
            if removed:
                del self._sessions[session_id]
                await self._persist()
        return removed

    async def mark_session_expired(self, session_id: str, reason: str) -> None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.mark_expired(reason)
                await self._persist()
                logger.warning("session_marked_expired", session_id=session_id, reason=reason)
        if self.metrics:
            self.metrics.inc("sessions_expired")

    async def mark_session_invalid(self, session_id: str, reason: str) -> None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.mark_invalid(reason)
                await self._persist()
                logger.warning("session_marked_invalid", session_id=session_id, reason=reason)
        if self.metrics:
            self.metrics.inc("sessions_invalidated")

    async def record_session_success(self, session_id: str) -> None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.record_success()
                await self._persist()

    async def record_session_failure(self, session_id: str, message: str) -> None:
        async with self._lock:
            session = self._sessions.get(session_id)
            if session:
                session.record_failure(message)
                await self._persist()

    async def cleanup(self) -> int:
        """Remove dead sessions and return the number removed."""
        removed = 0
        async with self._lock:
            for sid in list(self._sessions.keys()):
                session = self._sessions[sid]
                if session.status in (SessionStatus.EXPIRED, SessionStatus.INVALID):
                    del self._sessions[sid]
                    removed += 1
            if removed:
                await self._persist()
        logger.info("session_cleanup_complete", removed=removed)
        return removed


# Global singleton. Call ``await session_manager.initialize()`` at startup.
session_manager = SessionManager()
