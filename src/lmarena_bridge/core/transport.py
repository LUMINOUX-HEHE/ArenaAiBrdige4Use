from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import aiohttp
import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.utils.exceptions import (
    NetworkFailureError,
    RateLimitError,
    TimeoutError,
    UpstreamError,
)
from lmarena_bridge.utils.retry import RetryPolicy, with_retry

logger = structlog.get_logger("transport")


@dataclass
class TransportResponse:
    """Normalized upstream response."""

    status: int
    headers: dict[str, str]
    text: str
    body: bytes
    stream: AsyncIterator[bytes] | None = None
    _session_ctx: Any | None = None
    _response_ctx: Any | None = None

    async def close(self) -> None:
        if self._response_ctx is not None and hasattr(self._response_ctx, "release"):
            await self._response_ctx.release()
        if self._session_ctx is not None and hasattr(self._session_ctx, "close"):
            await self._session_ctx.close()

    async def iter_text(self) -> AsyncIterator[str]:
        if self.stream is None:
            return
        async for chunk in self.stream:
            yield chunk.decode("utf-8", errors="replace")

    def is_cloudflare_challenge(self) -> bool:
        if "cf-ray" in self.headers or "cloudflare" in self.headers.get("server", "").lower():
            return True
        if "cloudflare" in self.text[:1000].lower() or "cf-challenge" in self.text[:1000].lower():
            return True
        return False

    def raise_for_status(self, fallback_message: str = "Upstream request failed") -> None:
        if self.status == 429:
            raise RateLimitError()
        if self.status in (401, 403):
            raise UpstreamError(
                f"Upstream rejected credentials (HTTP {self.status})", status_code=self.status
            )
        if self.status >= 500:
            raise UpstreamError(
                f"Upstream server error (HTTP {self.status})", status_code=self.status
            )
        if self.status >= 400:
            raise UpstreamError(
                f"{fallback_message} (HTTP {self.status}): {self.text[:500]}",
                status_code=self.status,
            )


class Transport(ABC):
    """Abstract transport for communicating with the upstream service."""

    @abstractmethod
    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        data: str | bytes | None = None,
        timeout: float | None = None,
        stream: bool = False,
        allow_redirects: bool = True,
    ) -> TransportResponse:
        """Execute an upstream request and return a normalized response."""

    @abstractmethod
    async def close(self) -> None:
        """Release any resources held by the transport."""

    def _is_retryable(self, exc: Exception) -> bool:
        if isinstance(exc, (NetworkFailureError, TimeoutError)):
            return True
        if isinstance(exc, RateLimitError):
            return True
        if (
            isinstance(exc, UpstreamError)
            and exc.status_code is not None
            and exc.status_code >= 500
        ):
            return True
        if isinstance(exc, aiohttp.ClientError) and not isinstance(
            exc, aiohttp.ClientResponseError
        ):
            return True
        return False

    def with_retry(
        self, fn: Callable[..., Awaitable[Any]], policy: RetryPolicy | None = None
    ) -> Callable[..., Awaitable[Any]]:
        return with_retry(retryable=self._is_retryable, policy=policy)(fn)


class HttpTransport(Transport):
    """HTTP-only transport using aiohttp with connection pooling and retries."""

    def __init__(self) -> None:
        self._timeout = aiohttp.ClientTimeout(
            total=settings.upstream_timeout,
            connect=settings.upstream_connect_timeout,
        )
        self._session: aiohttp.ClientSession | None = None
        self._retry_policy = RetryPolicy.from_settings()

    @property
    def session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=self._timeout)
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
            self._session = None

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        data: str | bytes | None = None,
        timeout: float | None = None,
        stream: bool = False,
        allow_redirects: bool = True,
    ) -> TransportResponse:
        @self.with_retry
        async def _do_request() -> TransportResponse:
            request_timeout = aiohttp.ClientTimeout(total=timeout) if timeout else self._timeout
            session = (
                aiohttp.ClientSession(timeout=request_timeout)
                if timeout
                else self.session
            )
            try:
                if stream:
                    response = await session.request(
                        method,
                        url,
                        headers=headers,
                        json=json,
                        data=data,
                        allow_redirects=allow_redirects,
                    )
                    return TransportResponse(
                        status=response.status,
                        headers=dict(response.headers),
                        text="",
                        body=b"",
                        stream=response.content.iter_any(),
                        _session_ctx=session,
                        _response_ctx=response,
                    )
                async with session.request(
                    method,
                    url,
                    headers=headers,
                    json=json,
                    data=data,
                    allow_redirects=allow_redirects,
                ) as response:
                    body = await response.read()
                    text = body.decode("utf-8", errors="replace")
                    return TransportResponse(
                        status=response.status,
                        headers=dict(response.headers),
                        text=text,
                        body=body,
                        _session_ctx=session if timeout else None,
                        _response_ctx=response,
                    )
            except aiohttp.ClientConnectorError as exc:
                raise NetworkFailureError(str(exc)) from exc
            except asyncio.TimeoutError as exc:
                raise TimeoutError() from exc
            except aiohttp.ClientError as exc:
                if isinstance(exc, aiohttp.ClientResponseError):
                    raise UpstreamError(str(exc), status_code=exc.status) from exc
                raise NetworkFailureError(str(exc)) from exc
            finally:
                if timeout and not stream and session is not None:
                    await session.close()

        return await _do_request()


class BrowserTransport(Transport):
    """Placeholder for browser-based transport (Playwright/Selenium).

    Use this when LM Arena requires browser fingerprinting, JavaScript execution,
    or advanced Cloudflare interaction. The interface is identical to HttpTransport,
    so callers do not need to change.
    """

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        data: str | bytes | None = None,
        timeout: float | None = None,
        stream: bool = False,
    ) -> TransportResponse:
        raise NotImplementedError(
            "BrowserTransport is not implemented in this build. "
            "It is reserved as a future extension point for browser fingerprinting."
        )

    async def close(self) -> None:
        pass

