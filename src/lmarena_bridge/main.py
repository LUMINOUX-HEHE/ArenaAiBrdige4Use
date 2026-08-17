from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import structlog
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from lmarena_bridge.api.admin import admin_router
from lmarena_bridge.api.dependencies import get_request_router
from lmarena_bridge.api.diagnostics import diagnostics_collector, diagnostics_router
from lmarena_bridge.api.push import push_router
from lmarena_bridge.api.routes import router
from lmarena_bridge.config import settings
from lmarena_bridge.core.conversation_manager import conversation_manager
from lmarena_bridge.core.session_manager import session_manager
from lmarena_bridge.models import ErrorDetail, ErrorResponse
from lmarena_bridge.utils.exceptions import BridgeError, RateLimitError
from lmarena_bridge.utils.logger import configure_logging

configure_logging()
logger = structlog.get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings.generate_encryption_key_if_missing()
    settings.session_store_file.parent.mkdir(parents=True, exist_ok=True)

    # Load persisted sessions and conversations so restart does not orphan
    # admin sessions stuck in VALIDATING or lose conversation history.
    for name, manager in (("session", session_manager), ("conversation", conversation_manager)):
        try:
            await manager.initialize()
        except Exception:
            logger.exception(f"{name}_manager_initialize_failed")

    # Eagerly initialise the request router so its eval session cleanup
    # background task is started (the task loop sleeps 5 min between runs).
    request_router = get_request_router()
    cleanup_task = asyncio.create_task(request_router._cleanup_stale_sessions())

    logger.info(
        "service_starting",
        host=settings.host,
        port=settings.port,
        upstream=settings.arena_base_url,
    )
    yield
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass
    logger.info("service_stopping")


app = FastAPI(
    title="LM Arena Bridge",
    description="OpenAI-compatible bridge using user-provided LM Arena session cookies.",
    version=settings.app_name,
    lifespan=lifespan,
)

app.include_router(router)
app.include_router(admin_router)
app.include_router(diagnostics_router)
app.include_router(push_router)


@app.exception_handler(BridgeError)
async def bridge_error_handler(request: Request, exc: BridgeError) -> JSONResponse:
    logger.warning(
        "bridge_error",
        path=request.url.path,
        code=exc.code,
        status=exc.status_code,
        message=exc.message,
    )
    headers = {}
    if isinstance(exc, RateLimitError) and exc.retry_after:
        headers["Retry-After"] = exc.retry_after
    response = JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=ErrorDetail(code=exc.code, message=exc.message, type=exc.__class__.__name__)
        ).model_dump(),
        headers=headers or None,
    )
    # Picked up by request_metrics_middleware so failed requests carry an error code.
    response._bridge_error_code = exc.code  # type: ignore[attr-defined]
    return response


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled_error", path=request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(
            error=ErrorDetail(
                code="internal_error",
                message="An unexpected error occurred",
                type=type(exc).__name__,
            )
        ).model_dump(),
    )


@app.middleware("http")
async def request_metrics_middleware(request: Request, call_next: Any) -> Any:
    start = time.perf_counter()
    response = await call_next(request)
    latency_ms = (time.perf_counter() - start) * 1000
    success = response.status_code < 400
    error_code = None
    if not success:
        error_code = getattr(response, "_bridge_error_code", None)
    diagnostics_collector.record_request(
        success=success,
        latency_ms=latency_ms,
        session_id=request.headers.get("X-Session-Id"),
        error_code=error_code,
    )
    return response


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


def main() -> None:
    import uvicorn

    uvicorn.run(
        "lmarena_bridge.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.debug,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
