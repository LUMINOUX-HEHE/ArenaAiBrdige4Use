from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from lmarena_bridge.api.dependencies import get_auth_manager, get_session_manager, verify_admin
from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.session_manager import SessionManager
from lmarena_bridge.models import ArenaCredentials, SessionCreateResponse, SessionStatus

admin_router = APIRouter(prefix="/admin", tags=["admin"])


@admin_router.post(
    "/sessions", dependencies=[Depends(verify_admin)], response_model=SessionCreateResponse
)
async def create_session(
    credentials: ArenaCredentials,
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
) -> SessionCreateResponse:
    """Create a new encrypted session from user-provided cookies."""
    session = await session_manager.create_session(credentials, validate=True)
    return SessionCreateResponse(
        session_id=session.id,
        status=session.status,
        created_at=session.created_at.isoformat(),
    )


@admin_router.post("/sessions/{session_id}/replace", dependencies=[Depends(verify_admin)])
async def replace_session_credentials(
    session_id: str,
    credentials: ArenaCredentials,
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
) -> dict[str, Any]:
    """Replace the credentials for an existing session without restarting the service."""
    session = await session_manager.replace_credentials(session_id, credentials, validate=True)
    return {
        "session_id": session.id,
        "status": session.status.value,
        "updated_at": session.updated_at.isoformat(),
    }


@admin_router.get("/sessions", dependencies=[Depends(verify_admin)])
async def list_sessions(
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
) -> list[dict[str, Any]]:
    """List all sessions with credential values masked."""
    sessions = await session_manager.list_sessions()
    result = []
    for s in sessions:
        data = s.model_dump(mode="json")
        data["credentials"] = {
            "fingerprint": s.credentials.ciphertext_fingerprint(),
            "salt": s.credentials.salt,
        }
        result.append(data)
    return result


@admin_router.get("/sessions/{session_id}", dependencies=[Depends(verify_admin)])
async def get_session(
    session_id: str,
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
) -> dict[str, Any]:
    """Get a single session (credentials masked)."""
    session = await session_manager.get_session(session_id)
    data = session.model_dump(mode="json")
    data["credentials"] = {
        "fingerprint": session.credentials.ciphertext_fingerprint(),
        "salt": session.credentials.salt,
    }
    return data


@admin_router.delete("/sessions/{session_id}", dependencies=[Depends(verify_admin)])
async def delete_session(
    session_id: str,
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
) -> dict[str, bool]:
    """Delete a session permanently."""
    removed = await session_manager.delete_session(session_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return {"deleted": True}


@admin_router.post("/sessions/{session_id}/validate", dependencies=[Depends(verify_admin)])
async def validate_session(
    session_id: str,
    session_manager: Annotated[SessionManager, Depends(get_session_manager)],
    auth_manager: Annotated[AuthManager, Depends(get_auth_manager)],
) -> dict[str, Any]:
    """Force validation of a session against the upstream service."""
    session = await session_manager.get_session(session_id)
    # get_session raises for expired sessions; temporarily allow revalidation.
    if session.status.value in ("expired", "invalid"):
        session.status = SessionStatus.VALIDATING
    status_result = await auth_manager.validate(session)
    await session_manager._persist()  # type: ignore[attr-defined]
    return {"session_id": session_id, "status": status_result.value}
