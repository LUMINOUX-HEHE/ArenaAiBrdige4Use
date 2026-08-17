from __future__ import annotations

from typing import Any

import structlog
from fastapi import APIRouter

from lmarena_bridge.core.token_store import token_store
from lmarena_bridge.models import TokenPushPayload

push_router = APIRouter(tags=["extension"])
logger = structlog.get_logger("api.push")


@push_router.post("/push")
async def push_tokens(payload: TokenPushPayload) -> dict[str, Any]:
    """Receive cookies, reCAPTCHA tokens, and model list from the browser extension.

    The browser extension calls this endpoint periodically to keep the bridge
    supplied with fresh authentication data and reCAPTCHA tokens.
    """
    data = payload.model_dump(mode="python")

    logger.info(
        "push_debug",
        cookie_keys=list(payload.cookies.keys()),
        auth_token_present=bool(payload.auth_token),
        auth_token_len=len(payload.auth_token or ""),
    )

    # Convert ArenaModelInfo objects back to dicts for the store
    if payload.models:
        data["models"] = [m.model_dump(mode="python", by_alias=True) for m in payload.models]

    if payload.v3_tokens:
        data["v3_tokens"] = [t.model_dump(mode="python") for t in payload.v3_tokens]

    if payload.v2_token:
        data["v2_token"] = payload.v2_token.model_dump(mode="python")

    token_store.push(data)

    logger.info(
        "push_received",
        cookies=len(payload.cookies),
        v3_tokens=len(payload.v3_tokens),
        has_v2=payload.v2_token is not None,
        models=len(payload.models),
    )

    return {"status": "ok", "store": token_store.status()}


@push_router.get("/status")
async def get_status() -> dict[str, Any]:
    """Return the current state of the token store.

    Useful for debugging whether the browser extension is connected
    and supplying fresh tokens.
    """
    return token_store.status()
