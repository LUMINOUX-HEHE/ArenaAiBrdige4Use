from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from lmarena_bridge.config import settings
from lmarena_bridge.core.auth_manager import AuthManager
from lmarena_bridge.core.auth_manager import auth_manager as _auth_manager
from lmarena_bridge.core.conversation_manager import (
    ConversationManager,
)
from lmarena_bridge.core.conversation_manager import (
    conversation_manager as _conversation_manager,
)
from lmarena_bridge.core.request_router import RequestRouter
from lmarena_bridge.core.session_manager import SessionManager
from lmarena_bridge.core.session_manager import session_manager as _session_manager
from lmarena_bridge.core.token_store import token_store
from lmarena_bridge.models import ArenaCredentials
from lmarena_bridge.utils.crypto import SecretMask
from lmarena_bridge.utils.exceptions import MissingAuthHeaderError

logger = structlog.get_logger("api.dependencies")
security = HTTPBearer(auto_error=False)


def get_admin_token() -> str | None:
    if settings.admin_token is None:
        return None
    return settings.admin_token.get_secret_value()


def verify_admin(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(security),  # noqa: B008
) -> None:
    """Protect admin endpoints with a bearer token and optional IP allowlist."""
    token = get_admin_token()
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="Admin access is disabled because no LMA_ADMIN_TOKEN is configured",
        )

    if settings.admin_ip_allowlist:
        client_ip = request.client.host if request.client else None
        if client_ip not in settings.admin_ip_allowlist:
            logger.warning("admin_ip_denied", client_ip=client_ip)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="IP not allowed")

    if credentials is None or credentials.credentials != token:
        logger.warning("admin_auth_failed")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid admin token")


async def resolve_session_credentials(
    request: Request,
    arena_auth: Annotated[str | None, Header(
        alias="X-Arena-Auth-Prod-V1-0", include_in_schema=False
    )] = None,
    cf_clearance: Annotated[str | None, Header(
        alias="X-Cf-Clearance", include_in_schema=False
    )] = None,
    session_id: Annotated[str | None, Header(
        alias="X-Session-Id", include_in_schema=False
    )] = None,
) -> tuple[ArenaCredentials | None, str | None]:
    """Extract credentials or session id from request headers.

    Falls back to token store cookies if no explicit auth is provided.
    Credentials are preferred over session id. Values are never logged in plaintext.
    """
    cookie_header = request.headers.get("cookie")
    if cookie_header and not (arena_auth and cf_clearance):
        parsed = _parse_cookie_header(cookie_header)
        arena_auth = arena_auth or parsed.get("arena-auth-prod-v1.0")
        cf_clearance = cf_clearance or parsed.get("cf_clearance")

    masked = SecretMask.dict_values(
        {"arena_auth": arena_auth, "cf_clearance": cf_clearance, "session_id": session_id},
        {"arena_auth", "cf_clearance"},
    )
    logger.debug("resolving_credentials", headers=masked)

    if arena_auth and cf_clearance:
        return ArenaCredentials(**{
            "arena-auth-prod-v1.0": arena_auth,
            "cf_clearance": cf_clearance,
        }), None

    if session_id:
        return None, session_id

    # Fall back to token store
    if token_store.active:
        return None, None

    raise MissingAuthHeaderError(
        "Provide X-Arena-Auth-Prod-V1-0 and X-Cf-Clearance headers, "
        "a Cookie header, or X-Session-Id"
    )


def _parse_cookie_header(header: str) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for part in header.split(";"):
        part = part.strip()
        if "=" in part:
            name, value = part.split("=", 1)
            cookies[name.strip()] = value.strip()
    return cookies


def get_session_manager() -> SessionManager:
    return _session_manager


def get_auth_manager() -> AuthManager:
    return _auth_manager


def get_conversation_manager() -> ConversationManager:
    return _conversation_manager


_request_router: RequestRouter | None = None


def get_request_router() -> RequestRouter:
    global _request_router
    if _request_router is None:
        _request_router = RequestRouter()
    return _request_router
