from __future__ import annotations

import asyncio
from typing import Any

import structlog

from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.metrics import MetricsCollector
from lmarena_bridge.core.session_manager import SessionManager

logger = structlog.get_logger("health_monitor")


class HealthMonitor:
    """Periodically validates sessions and emits health metrics.

    The goal is to detect expired or invalid cookies before a user sends a
    prompt, so the bridge can proactively mark sessions and surface the issue
    in the diagnostics dashboard.
    """

    def __init__(
        self,
        session_manager: SessionManager,
        auth_manager: AuthManager,
        metrics: MetricsCollector | None = None,
        interval_seconds: float | None = None,
    ) -> None:
        self.session_manager = session_manager
        self.auth_manager = auth_manager
        self.metrics = metrics
        self.interval_seconds = interval_seconds or 60.0
        self._task: asyncio.Task[Any] | None = None
        self._stop_event = asyncio.Event()

    async def start(self) -> None:
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop())
        logger.info("health_monitor_started", interval_seconds=self.interval_seconds)

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stop_event.set()
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None
        logger.info("health_monitor_stopped")

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.interval_seconds)
            except asyncio.TimeoutError:
                await self.validate_all_sessions()

    async def validate_all_sessions(self) -> None:
        sessions = await self.session_manager.list_sessions()
        active = [s for s in sessions if s.status.value == "active"]
        logger.info("health_monitor_validating_sessions", count=len(active))
        for session in active:
            try:
                status = await self.auth_manager.validate(session)
                if status.value != "active":
                    await self.session_manager._persist()  # type: ignore[attr-defined]
                    if self.metrics:
                        self.metrics.inc("health_monitor_invalidations")
                if self.metrics:
                    self.metrics.inc(f"health_monitor_status_{status.value}")
            except Exception as exc:
                logger.warning(
                    "health_monitor_validation_error",
                    session_id=session.id,
                    error=str(exc),
                )
                await self.session_manager.record_session_failure(session.id, str(exc))
                if self.metrics:
                    self.metrics.inc("health_monitor_errors")
