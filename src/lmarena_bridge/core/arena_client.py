from __future__ import annotations

import asyncio
import email.utils
import json
import secrets
import time
from collections.abc import AsyncGenerator
from datetime import datetime, timezone
from typing import Any

import httpx
import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.core.metrics import metrics_collector
from lmarena_bridge.core.token_store import TokenStore
from lmarena_bridge.core.token_store import token_store as _default_store
from lmarena_bridge.utils.exceptions import (
    CloudflareChallengeError,
    EvalNotFoundError,
    NetworkFailureError,
    RateLimitError,
    RecaptchaUnavailableError,
    TimeoutError,
    UpstreamError,
)
from lmarena_bridge.utils.retry import RetryPolicy

logger = structlog.get_logger("arena_client")

_SENSITIVE_HEADERS = {"cookie", "authorization", "set-cookie", "x-api-key"}

# Enter a hard cooldown after this many consecutive upstream 429s.
_RATE_LIMIT_COOLDOWN_THRESHOLD = 3
_RATE_LIMIT_COOLDOWN_SECONDS = 60.0


def _parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header (delta-seconds or HTTP-date) into seconds."""
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        dt = email.utils.parsedate_to_datetime(value)
        return max(0.0, (dt - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None

logger = structlog.get_logger("arena_client")

_SENSITIVE_HEADERS = {"cookie", "authorization", "set-cookie", "x-api-key"}


def _sanitize_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        k: ("[REDACTED]" if k.lower() in _SENSITIVE_HEADERS else v)
        for k, v in headers.items()
    }


_USER_AGENTS = [
    "Mozilla/5.0 (Linux; Android 15; Pixel 9) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/148.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Linux; Android 15; Samsung Galaxy S25) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Mobile Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/148.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/149.0.0.0 Safari/537.36",
]

_DEFAULT_HEADERS = {
    "User-Agent": _USER_AGENTS[0],
    "Accept": "*/*",
    "Accept-Language": "en-GB,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Priority": "u=1, i",
    "Sec-Ch-Ua": '"Google Chrome";v="149", "Chromium";v="149", "Not)A;Brand";v="24"',
    "Sec-Ch-Ua-Arch": '""',
    "Sec-Ch-Ua-Bitness": '"64"',
    "Sec-Ch-Ua-Full-Version": '"149.0.7827.114"',
    "Sec-Ch-Ua-Mobile": "?1",
    "Sec-Ch-Ua-Model": '"Pixel 9"',
    "Sec-Ch-Ua-Platform": '"Android"',
    "Sec-Ch-Ua-Platform-Version": '"15"',
    "Sec-Fetch-Dest": "empty",
    "Sec-Fetch-Mode": "cors",
    "Sec-Fetch-Site": "same-origin",
    "Connection": "keep-alive",
}


def _uuid7() -> str:
    """Generate a UUIDv7-like string (timestamp-based, Arena-compatible)."""
    ts = int(time.time() * 1000)
    ra = secrets.randbits(12)
    rb = secrets.randbits(62)
    u = ts << 80 | (0x7000 | ra) << 64 | (0x8000000000000000 | rb)
    h = f"{u:032x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


class ArenaClient:
    """Handles communication with Arena.ai's real Next.js API."""

    def __init__(self, store: TokenStore | None = None) -> None:
        self.store = store or _default_store
        self._client: httpx.AsyncClient | None = None
        self._active_eval_id: str | None = None
        self._active_eval_model_id: str | None = None
        self._eval_message_count: int = 0
        self._eval_max_messages: int = settings.eval_session_max_messages
        self._last_eval_time: float = 0.0
        self._eval_lock: asyncio.Lock = asyncio.Lock()
        self._request_count: int = 0
        self._cf_blocked: bool = False
        self._cf_blocked_at: float = 0.0
        self._rate_limit_lock: asyncio.Lock = asyncio.Lock()
        self._last_request_time: float = 0.0
        self._consecutive_429: int = 0
        self._rate_limit_cooldown_until: float = 0.0

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(
                    settings.upstream_timeout,
                    connect=settings.upstream_connect_timeout,
                ),
                http2=True,
                follow_redirects=True,
                proxy=settings.upstream_proxy,
            )
        return self._client

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
            self._client = None

    def reset_session(self) -> None:
        """Reset the active evaluation session state."""
        self._active_eval_id = None
        self._active_eval_model_id = None
        self._eval_message_count = 0
        self._last_eval_time = 0.0
        logger.info("eval_session_reset")

    def _rotate_user_agent(self) -> None:
        """Rotate User-Agent every 10 requests to avoid CF profiling."""
        self._request_count += 1
        if self._request_count % 10 == 0:
            idx = (self._request_count // 10) % len(_USER_AGENTS)
            _DEFAULT_HEADERS["User-Agent"] = _USER_AGENTS[idx]
            logger.debug("user_agent_rotated", ua=_USER_AGENTS[idx][:60])

    @property
    def is_cf_blocked(self) -> bool:
        """True if a CF challenge was detected and not yet cleared."""
        if not self._cf_blocked:
            return False
        # Auto-clear after 5 minutes if no fresh signal
        if time.monotonic() - self._cf_blocked_at > 300:
            self._cf_blocked = False
        return self._cf_blocked

    def mark_cf_blocked(self) -> None:
        """Mark the session as CF-blocked."""
        self._cf_blocked = True
        self._cf_blocked_at = time.monotonic()
        logger.warning("cf_blocked_marked")

    def clear_cf_blocked(self) -> None:
        """Clear the CF-blocked flag (extension re-pushed fresh cookies)."""
        self._cf_blocked = False
        self._cf_blocked_at = 0.0
        logger.info("cf_blocked_cleared")

    def _build_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        """Build request headers including cookies from the token store."""
        self._rotate_user_agent()
        headers = dict(_DEFAULT_HEADERS)
        headers["Origin"] = settings.arena_base_url
        headers["Referer"] = settings.arena_base_url + "/?mode=direct-battle"
        cookie = self.store.build_cookie_header()
        if cookie:
            headers["Cookie"] = cookie
        if extra:
            headers.update(extra)
        return headers

    async def _acquire_slot(self) -> None:
        """Pace upstream requests with a global min-interval limiter."""
        interval = 60.0 / max(1, settings.rate_limit_requests_per_minute)
        async with self._rate_limit_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_time
            if elapsed < interval:
                wait = interval - elapsed
                self._last_request_time = now + wait
            else:
                wait = 0.0
                self._last_request_time = now
        if wait > 0:
            await asyncio.sleep(wait)

    def _cooldown_remaining(self) -> float:
        return max(0.0, self._rate_limit_cooldown_until - time.monotonic())

    @property
    def in_rate_limit_cooldown(self) -> bool:
        return time.monotonic() < self._rate_limit_cooldown_until

    def _record_rate_limit_hit(self, retry_after: float | None) -> None:
        """Track consecutive 429s; enter a hard cooldown after a threshold."""
        self._consecutive_429 += 1
        if self._consecutive_429 >= _RATE_LIMIT_COOLDOWN_THRESHOLD:
            cooldown = max(
                retry_after or _RATE_LIMIT_COOLDOWN_SECONDS,
                _RATE_LIMIT_COOLDOWN_SECONDS,
            )
            self._rate_limit_cooldown_until = time.monotonic() + cooldown
            self._consecutive_429 = 0
            logger.warning("rate_limit_cooldown_entered", seconds=round(cooldown, 1))

    async def _wait_for_recaptcha_token(self, allow_v2: bool = False) -> None:
        """Wait (bounded) for a fresh reCAPTCHA token from the extension.

        Rapid prompts from agents exhaust the token queue and firing without a
        token makes arena show a captcha on every message. Only wait when the
        extension is known to push tokens; if it never has, there is nothing
        coming and we fire immediately. When the wait expires a clean 503 is
        raised instead of firing tokenless (the client retries and the
        extension gets time to mint fresh tokens).
        """
        max_wait = settings.recaptcha_token_wait_seconds
        if max_wait <= 0 or not self.store.last_token_push:
            return
        max_age = settings.recaptcha_token_max_age_seconds
        if self._has_fresh_token(allow_v2, max_age):
            return
        deadline = time.monotonic() + max_wait
        while time.monotonic() < deadline:
            await asyncio.sleep(0.25)
            if self._has_fresh_token(allow_v2, max_age):
                return
        logger.warning(
            "recaptcha_token_wait_expired",
            seconds=max_wait,
            max_age=max_age,
        )
        raise RecaptchaUnavailableError(
            "No fresh reCAPTCHA token after "
            f"{max_wait}s (max token age {max_age}s)"
        )

    def _has_fresh_token(self, allow_v2: bool, max_age: float) -> bool:
        """True when a token fresh enough for arena is buffered."""
        if allow_v2:
            return self.store.has_v3_token(max_age) or self.store.has_v2_token(max_age)
        return self.store.has_v3_token(max_age)

    @staticmethod
    def _classify_stream_error(err: Any) -> None:
        """Log arena stream error lines, flagging captcha/rate-limit signals."""
        text = err.lower() if isinstance(err, str) else json.dumps(err).lower()
        if any(k in text for k in ("recaptcha", "turnstile", "captcha", "verification")):
            logger.warning("arena_captcha_triggered", error=err)
        elif any(k in text for k in ("rate", "limit", "throttl")):
            logger.warning("arena_stream_rate_limit", error=err)
        else:
            logger.error("arena_stream_error", error=err)

    def _check_cloudflare(self, text: str, headers: dict[str, str]) -> None:
        """Raise if the response looks like a Cloudflare challenge."""
        lower = text.lower()
        server = headers.get("server", "").lower()
        has_cf = any(k.lower().startswith("cf-") for k in headers)
        if ("cloudflare" in server or has_cf) and any(
            m in lower
            for m in ("cf-challenge", "turnstile", "just a moment", "checking your browser")
        ):
            raise CloudflareChallengeError()

    @staticmethod
    def _extract_text(content: Any) -> str:
        if isinstance(content, list):
            return "\n".join(
                p.get("text", "") for p in content if p.get("type") == "text"
            )
        return str(content) if content is not None else ""

    def _build_prompt(self, messages: list[dict[str, Any]]) -> str:
        """Concatenate messages into a single prompt string (arena2api-compatible)."""
        if not messages:
            return ""
        system_parts = [
            self._extract_text(m["content"])
            for m in messages
            if m.get("role") == "system"
        ]
        rest = [m for m in messages if m.get("role") != "system"]

        if len(rest) <= 1:
            prompt = self._extract_text(rest[0]["content"]) if rest else ""
            if system_parts:
                prompt = system_parts[0] + "\n\n" + prompt
            return prompt

        parts = []
        if system_parts:
            parts.append(f"<|system|>\n{system_parts[0]}")
        for m in rest:
            role = m.get("role", "user")
            content = self._extract_text(m.get("content", ""))
            parts.append(f"<|{role}|>\n{content}")
        return "\n".join(parts)

    async def _do_upstream_post(
        self,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any],
        paced: bool = True,
    ) -> httpx.Response:
        """POST to upstream with rate limiting, backoff retries, and Retry-After support.

        Retries transient failures (429, 5xx, network/timeout) with exponential
        backoff. A 429 with a Retry-After header is honoured by waiting that long
        before the next attempt. Repeated 429s put the client into a hard cooldown.

        ``paced`` applies the global creation limiter. Arena's rate limits are
        driven by eval creation, not chat posts, so posts skip the global pace
        (they are already paced per-conversation by the router's jitter).
        """
        policy = RetryPolicy.from_settings()
        last_exc: Exception = UpstreamError("upstream request failed")

        for attempt in range(policy.max_attempts):
            if self.in_rate_limit_cooldown:
                metrics_collector.record_upstream_status(429)
                raise RateLimitError(
                    retry_after=str(int(self._cooldown_remaining())),
                    body="Bridge cooldown after repeated upstream rate limits",
                )

            if paced:
                await self._acquire_slot()
            client = await self._get_client()
            req = httpx.Request("POST", url, headers=headers, json=payload)

            try:
                response = await client.send(req, stream=True)
            except httpx.ConnectError as exc:
                logger.warning("upstream_connect_error", url=url, error=str(exc))
                last_exc = NetworkFailureError(str(exc))
            except httpx.TimeoutException as exc:
                logger.warning("upstream_timeout", url=url, error=str(exc))
                last_exc = TimeoutError(str(exc))
            except httpx.HTTPError as exc:
                logger.warning("upstream_http_error", url=url, error=str(exc))
                last_exc = UpstreamError(str(exc))
            else:
                status = response.status_code

                if status == 429:
                    body = await response.aread()
                    body_text = body.decode("utf-8", errors="replace")
                    retry_after = _parse_retry_after(response.headers.get("retry-after"))
                    await response.aclose()
                    metrics_collector.record_upstream_status(429)
                    self._record_rate_limit_hit(retry_after)
                    last_exc = RateLimitError(
                        retry_after=str(int(retry_after)) if retry_after else None,
                        body=body_text,
                    )
                    if attempt == policy.max_attempts - 1:
                        break
                    delay = max(retry_after or 0.0, policy.delay_for(attempt))
                    logger.warning(
                        "upstream_429_retrying",
                        url=url,
                        attempt=attempt + 1,
                        max_attempts=policy.max_attempts,
                        delay=round(delay, 1),
                        retry_after=retry_after,
                    )
                    await asyncio.sleep(delay)
                    continue

                if status == 403:
                    body = await response.aread()
                    body_text = body.decode("utf-8", errors="replace")
                    metrics_collector.record_upstream_status(403)
                    # Cloudflare bot challenge detection
                    if any(
                        m in body_text
                        for m in ("cf_chl_opt", "Just a moment", "challenge-platform")
                    ):
                        logger.warning(
                            "cf_challenge_detected",
                            url=url,
                            body_preview=body_text[:300],
                        )
                        self.mark_cf_blocked()
                        await response.aclose()
                        raise CloudflareChallengeError(
                            f"Cloudflare bot challenge triggered on {url}"
                        )
                    # Regular 403 (not CF)
                    logger.warning(
                        "upstream_403",
                        url=url,
                        body=body_text[:500],
                    )
                    await response.aclose()
                    raise UpstreamError(
                        f"Arena returned HTTP 403: {body_text[:200]}",
                        status_code=403,
                    )

                if status >= 500:
                    body = await response.aread()
                    body_text = body.decode("utf-8", errors="replace")
                    await response.aclose()
                    metrics_collector.record_upstream_status(status)
                    last_exc = UpstreamError(
                        f"Arena returned HTTP {status}: {body_text[:200]}",
                        status_code=status,
                    )
                    if attempt == policy.max_attempts - 1:
                        break
                    delay = policy.delay_for(attempt)
                    logger.warning(
                        "upstream_5xx_retrying",
                        url=url,
                        status=status,
                        attempt=attempt + 1,
                        max_attempts=policy.max_attempts,
                        delay=round(delay, 1),
                        body_preview=body_text[:500],
                    )
                    await asyncio.sleep(delay)
                    continue

                self._consecutive_429 = 0
                return response

            # Transient network/timeout error — retry with backoff
            if attempt == policy.max_attempts - 1:
                break
            delay = policy.delay_for(attempt)
            logger.warning(
                "upstream_transient_retrying",
                url=url,
                attempt=attempt + 1,
                max_attempts=policy.max_attempts,
                delay=round(delay, 1),
                error=type(last_exc).__name__,
            )
            await asyncio.sleep(delay)

        raise last_exc

    async def _do_create_evaluation_stream(
        self, url: str, headers: dict[str, str], payload: dict[str, Any]
    ) -> httpx.Response:
        return await self._do_upstream_post(url, headers, payload)

    async def _do_post_to_evaluation_stream(
        self, url: str, headers: dict[str, str], payload: dict[str, Any]
    ) -> httpx.Response:
        return await self._do_upstream_post(url, headers, payload, paced=False)

    async def create_evaluation(
        self, model_id: str, messages: list[dict[str, Any]]
    ) -> tuple[str, AsyncGenerator[str, None]]:
        """Create a fresh evaluation session on Arena and stream the response.

        Eval creation is the operation that triggers arena's rate limits and
        reCAPTCHA, so this should be called as rarely as possible. The router
        reuses one eval per conversation via ``post_to_evaluation`` and only
        calls this when no eval exists (first message, rotation at the message
        cap, or after the eval was lost upstream).

        Waits for a fresh reCAPTCHA v3 token from the extension before firing.
        Returns ``(evaluation_id, text_generator)``.
        """
        await self._wait_for_recaptcha_token()
        v3_token = self.store.pop_v3_token(
            settings.recaptcha_token_max_age_seconds
        ) or ""

        eval_id = _uuid7()
        user_msg_id = _uuid7()
        model_a_msg_id = _uuid7()
        prompt = self._build_prompt(messages)

        url = settings.create_evaluation_url
        payload: dict[str, Any] = {
            "id": eval_id,
            "mode": "direct-battle",
            "modality": "chat",
            "modelAId": model_id,
            "modelAMessageId": model_a_msg_id,
            "recaptchaV3Token": v3_token,
            "userMessage": {
                "content": prompt,
                "experimental_attachments": [],
                "metadata": {},
            },
            "userMessageId": user_msg_id,
        }

        headers = self._build_headers({
            "Content-Type": "text/plain;charset=UTF-8",
        })

        async with self._eval_lock:
            logger.info(
                "create_evaluation",
                model_id=model_id,
                eval_id=eval_id,
                url=url,
                headers=_sanitize_headers(dict(headers)),
            )

            response = await self._do_create_evaluation_stream(url, headers, payload)

            # Check status eagerly — do NOT store eval_id on non-200
            if response.status_code >= 400:
                body = await response.aread()
                body_text = body.decode("utf-8", errors="replace")
                logger.error(
                    "create_evaluation_failed",
                    eval_id=eval_id,
                    status=response.status_code,
                    body=body_text[:2000],
                    headers=_sanitize_headers(dict(response.headers)),
                )
                await response.aclose()
                raise UpstreamError(
                    f"create_evaluation failed (HTTP {response.status_code}): "
                    f"{body_text[:500]}",
                    status_code=response.status_code,
                )

            self._active_eval_id = eval_id
            self._active_eval_model_id = model_id
            self._eval_message_count = 1
            self._last_eval_time = time.monotonic()

        async def _stream() -> AsyncGenerator[str, None]:
            response_ref = response
            try:
                async for line in response_ref.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("a0:"):
                        try:
                            text = json.loads(line[3:])
                            if isinstance(text, str) and text != "hasArenaError":
                                yield text
                        except json.JSONDecodeError:
                            pass
                    elif line.startswith("ag:"):
                        pass
                    elif line.startswith("ad:"):
                        pass
                    elif line.startswith("a3:"):
                        try:
                            err = json.loads(line[3:])
                            self._classify_stream_error(err)
                        except json.JSONDecodeError:
                            logger.error("arena_stream_error", raw=line[3:])

            except httpx.ConnectError as exc:
                raise NetworkFailureError(str(exc)) from exc
            except httpx.TimeoutException as exc:
                raise TimeoutError(str(exc)) from exc
            finally:
                if response_ref is not None:
                    await response_ref.aclose()

        logger.info("evaluation_created", evaluation_id=eval_id)
        return eval_id, _stream()

    async def _post_to_evaluation_with_status(
        self, eval_id: str, messages: list[dict[str, Any]], model_id: str | None = None
    ) -> tuple[int, AsyncGenerator[str, None]]:
        """Like post_to_evaluation but returns (status_code, generator).

        Makes the HTTP call eagerly so the caller can inspect the status code
        before committing to consume the stream. The generator yields the same
        text chunks as post_to_evaluation. Non-404 error statuses raise an
        UpstreamError instead of returning an empty stream.
        """
        await self._wait_for_recaptcha_token(allow_v2=True)
        v3_token = self.store.pop_v3_token(settings.recaptcha_token_max_age_seconds)

        user_msg_id = _uuid7()
        model_a_msg_id = _uuid7()
        # Only send the latest user message — the eval already has full context
        last_content = ""
        for msg in reversed(messages):
            if msg.get("role") == "user":
                last_content = self._extract_text(msg["content"])
                break
        prompt = last_content

        url = settings.post_evaluation_url + "/" + eval_id
        resolved_model = model_id or self._active_eval_model_id or ""
        payload: dict[str, Any] = {
            "id": eval_id,
            "mode": "direct-battle",
            "modelAId": resolved_model,
            "modality": "chat",
            "userMessageId": user_msg_id,
            "modelAMessageId": model_a_msg_id,
            "userMessage": {
                "content": prompt,
                "experimental_attachments": [],
                "metadata": {},
            },
        }

        if v3_token:
            payload["recaptchaV3Token"] = v3_token
        else:
            v2_token = self.store.pop_v2_token(settings.recaptcha_token_max_age_seconds)
            if v2_token:
                payload["recaptchaV2Token"] = v2_token

        user_id = self.store.cookies.get("arena-user-id", "")
        if user_id:
            payload["userId"] = user_id

        headers = self._build_headers({
            "Content-Type": "text/plain;charset=UTF-8",
        })

        logger.info(
            "post_to_evaluation",
            eval_id=eval_id,
            url=url,
            headers=_sanitize_headers(dict(headers)),
        )

        response = await self._do_post_to_evaluation_stream(url, headers, payload)
        status = response.status_code

        if status >= 400:
            body = await response.aread()
            body_text = body.decode("utf-8", errors="replace")
            logger.warning(
                "post_to_evaluation_error_body",
                eval_id=eval_id,
                status=status,
                body=body_text,
            )
            await response.aclose()

            # Eval ID is gone/invalid — raise so request_router can evict and retry
            if status == 404:
                raise EvalNotFoundError(eval_id)

            # Other client errors (400/401/422) — surface them, don't fake an empty stream
            raise UpstreamError(
                f"post_to_evaluation failed (HTTP {status}): {body_text[:500]}",
                status_code=status,
            )

        async def _stream() -> AsyncGenerator[str, None]:
            response_ref = response
            try:
                if response_ref.status_code in (401, 403):
                    body_bytes = await response_ref.aread()
                    self._check_cloudflare(
                        body_bytes.decode("utf-8", errors="replace"),
                        dict(response_ref.headers),
                    )
                    raise UpstreamError(
                        f"Arena rejected credentials (HTTP {response_ref.status_code})",
                        status_code=response_ref.status_code,
                    )
                if response_ref.status_code >= 400:
                    body = await response_ref.aread()
                    body_text = body.decode("utf-8", errors="replace")
                    logger.error(
                        "post_to_evaluation_5xx",
                        eval_id=eval_id,
                        status=response_ref.status_code,
                        body=body_text[:2000],
                        headers=_sanitize_headers(dict(response_ref.headers)),
                    )
                    raise UpstreamError(
                        f"post_to_evaluation failed (HTTP {response_ref.status_code}): "
                        f"{body_text[:500]}",
                        status_code=response_ref.status_code,
                    )

                async for line in response_ref.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    if line.startswith("a0:"):
                        try:
                            text = json.loads(line[3:])
                            if isinstance(text, str) and text != "hasArenaError":
                                yield text
                        except json.JSONDecodeError:
                            pass
                    elif line.startswith("ag:"):
                        pass
                    elif line.startswith("ad:"):
                        pass
                    elif line.startswith("a3:"):
                        try:
                            err = json.loads(line[3:])
                            self._classify_stream_error(err)
                        except json.JSONDecodeError:
                            logger.error("arena_stream_error", raw=line[3:])

            except httpx.ConnectError as exc:
                raise NetworkFailureError(str(exc)) from exc
            except httpx.TimeoutException as exc:
                raise TimeoutError(str(exc)) from exc
            finally:
                if response_ref is not None:
                    await response_ref.aclose()

        self._eval_message_count += 1
        return status, _stream()

    async def post_to_evaluation(
        self, eval_id: str, messages: list[dict[str, Any]], model_id: str | None = None
    ) -> AsyncGenerator[str, None]:
        """Post a follow-up message to an existing evaluation.

        Maps to ``POST /nextjs-api/stream/post-to-evaluation/{eval_id}``.
        """
        _, stream_gen = await self._post_to_evaluation_with_status(
            eval_id, messages, model_id=model_id
        )
        return stream_gen


# Global singleton
arena_client = ArenaClient()
