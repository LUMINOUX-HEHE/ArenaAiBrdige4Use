from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import structlog
from fastapi import APIRouter, Depends

from lmarena_bridge.api.dependencies import verify_admin
from lmarena_bridge.config import settings
from lmarena_bridge.core.arena_client import arena_client
from lmarena_bridge.core.conversation_manager import conversation_manager
from lmarena_bridge.core.session_manager import session_manager
from lmarena_bridge.models import DiagnosticsSnapshot, SessionStatus

logger = structlog.get_logger("diagnostics")


@dataclass
class RequestMetric:
    timestamp: float
    success: bool
    latency_ms: float
    session_id: str | None
    error_code: str | None = None


class DiagnosticsCollector:
    """In-memory collector for operational metrics and error logs."""

    def __init__(self, max_recent_errors: int = 100) -> None:
        self._metrics: deque[RequestMetric] = deque()
        self._recent_errors: deque[dict[str, Any]] = deque(maxlen=max_recent_errors)

    def record_request(
        self,
        success: bool,
        latency_ms: float,
        session_id: str | None = None,
        error_code: str | None = None,
    ) -> None:
        metric = RequestMetric(
            timestamp=time.time(),
            success=success,
            latency_ms=latency_ms,
            session_id=session_id,
            error_code=error_code,
        )
        self._metrics.append(metric)
        if not success:
            self._recent_errors.append(
                {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "session_id": session_id,
                    "error_code": error_code,
                }
            )

    def snapshot(self) -> DiagnosticsSnapshot:
        sessions = session_manager._sessions
        total = len(sessions)
        active = sum(1 for s in sessions.values() if s.status == SessionStatus.ACTIVE)
        expired = sum(1 for s in sessions.values() if s.status == SessionStatus.EXPIRED)
        invalid = sum(1 for s in sessions.values() if s.status == SessionStatus.INVALID)

        conversations = conversation_manager._conversations
        conversations_active = sum(
            1 for c in conversations.values() if c.status.value == "active"
        )
        conversations_total = len(conversations)

        total_req = len(self._metrics)
        success_req = sum(1 for m in self._metrics if m.success)
        failed_req = total_req - success_req
        if self._metrics:
            avg_latency = sum(m.latency_ms for m in self._metrics) / len(self._metrics)
        else:
            avg_latency = None

        last_success = None
        for s in sessions.values():
            if s.last_success_at and (
                last_success is None or s.last_success_at > last_success
            ):
                last_success = s.last_success_at

        return DiagnosticsSnapshot(
            sessions_total=total,
            sessions_active=active,
            sessions_expired=expired,
            sessions_invalid=invalid,
            conversations_active=conversations_active,
            conversations_total=conversations_total,
            requests_total=total_req,
            requests_success=success_req,
            requests_failed=failed_req,
            average_latency_ms=avg_latency,
            last_success_at=last_success.isoformat() if last_success else None,
            recent_errors=list(self._recent_errors),
        )

    async def full_state(self) -> dict[str, Any]:
        sessions = await session_manager.list_sessions()
        session_data = []
        for s in sessions:
            d = s.model_dump(mode="json")
            d["credentials"] = {
                "fingerprint": s.credentials.ciphertext_fingerprint(),
                "salt": s.credentials.salt,
            }
            session_data.append(d)
        conversations = await conversation_manager.to_snapshot()
        return {
            "snapshot": self.snapshot().model_dump(),
            "sessions": session_data,
            "conversations": conversations,
        }


diagnostics_collector = DiagnosticsCollector()

diagnostics_router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


@diagnostics_router.get("/", dependencies=[Depends(verify_admin)])
async def diagnostics_dashboard() -> dict[str, Any]:
    """Return a full diagnostics snapshot including sessions and conversations."""
    return await diagnostics_collector.full_state()


@diagnostics_router.get("/snapshot", dependencies=[Depends(verify_admin)])
async def diagnostics_snapshot() -> DiagnosticsSnapshot:
    """Return a compact operational snapshot."""
    return diagnostics_collector.snapshot()


@diagnostics_router.get("/raw-upstream", dependencies=[Depends(verify_admin)])
async def raw_upstream(
    target: str = "create", eval_id: str = "", model_id: str = ""
) -> dict[str, Any]:
    """Fire one raw create/post at upstream and return status/headers/body.

    - target=create: create-evaluation with a minimal payload
    - target=post&eval_id=...: post-to-evaluation into the given eval
    - model_id=...: override the modelAId used in the payload
    """
    from lmarena_bridge.core.arena_client import _uuid7
    from lmarena_bridge.core.token_store import TokenStore

    store = arena_client.store or TokenStore()
    headers = arena_client._build_headers({
        "Content-Type": "text/plain;charset=UTF-8",
    })
    user_msg_id = _uuid7()
    model_a_msg_id = _uuid7()
    model_a = model_id or "019ebf6a-94d4-7649-b704-1dbbd5eb0942"
    if target == "post" and eval_id:
        url = f"https://arena.ai/nextjs-api/stream/post-to-evaluation/{eval_id}"
        payload: dict[str, Any] = {
            "id": eval_id,
            "mode": "direct-battle",
            "modality": "chat",
            "userMessageId": user_msg_id,
            "modelAMessageId": model_a_msg_id,
            "userMessage": {
                "content": "ping",
                "experimental_attachments": [],
                "metadata": {},
            },
        }
        if model_id != "omit":
            payload["modelAId"] = model_a
        v3 = store.pop_v3_token(settings.recaptcha_token_max_age_seconds)
        if v3:
            payload["recaptchaV3Token"] = v3
    else:
        url = "https://arena.ai/nextjs-api/stream/create-evaluation"
        payload = {
            "id": _uuid7(),
            "mode": "direct-battle",
            "modality": "chat",
            "modelAId": model_a,
            "modelAMessageId": model_a_msg_id,
            "recaptchaV3Token": store.pop_v3_token() or "",
            "userMessage": {"content": "ping", "experimental_attachments": [], "metadata": {}},
            "userMessageId": user_msg_id,
        }
    client = await arena_client._get_client()
    response = await client.post(
        url,
        headers=headers,
        json=payload,
    )
    body = await response.aread()
    return {
        "status": response.status_code,
        "headers": {k: v for k, v in response.headers.items()},
        "body": body.decode("utf-8", errors="replace")[:2000],
    }
