#!/usr/bin/env python3
"""LM Arena cookie-only feasibility test.

This is a standalone proof-of-concept. It uses only `httpx` and `asyncio`
to determine whether user-supplied LM Arena session cookies are sufficient to:

    1. Authenticate to LM Arena.
    2. Discover models / user / session resources.
    3. Create a conversation.
    4. Send a prompt and receive a response.
    5. Stream responses.

No Playwright, no Camoufox, no Selenium, no browser automation, no
reCAPTCHA solving, no userscript proxies.

Cookies are read from the environment:

    LMA_ARENA_AUTH_PROD_V1_0
    LMA_CF_CLEARANCE

Example:

    LMA_ARENA_AUTH_PROD_V1_0="..." LMA_CF_CLEARANCE="..." \
        python scripts/cookie_only_feasibility_test.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

BASE_URL = os.environ.get("LMA_ARENA_BASE_URL", "https://lmarena.ai")
API_PREFIX = os.environ.get("LMA_ARENA_API_PREFIX", "/api")
TIMEOUT = float(os.environ.get("LMA_FEASIBILITY_TIMEOUT", "60"))

VERDICT_VIABLE = "A. Cookie-only architecture is viable."
VERDICT_VIABLE_SHAPE = (
    "A. Cookie-only architecture is viable "
    "(conversation created, response shape needs tuning)."
)
VERDICT_NOT_VIABLE_CORE = (
    "B. Cookie-only architecture is not viable and browser-assisted transport is still required "
    "(authentication accepted, but core actions fail)."
)
VERDICT_NOT_VIABLE_REJECTED = (
    "B. Cookie-only architecture is not viable and browser-assisted transport is still required "
    "(cookies rejected or Cloudflare challenge encountered)."
)
VERDICT_NOT_VIABLE_MISSING = (
    "B. Cookie-only architecture is not viable and browser-assisted transport is still required "
    "(required cookies missing)."
)

# Keep-consistent browser-like headers.
DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "DNT": "1",
    "Sec-Ch-Ua": '"Not_A Brand";v="8", "Chromium";v="120", "Google Chrome";v="120"',
    "Sec-Ch-Ua-Mobile": "?0",
    "Sec-Ch-Ua-Platform": '"Windows"',
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "none",
    "Sec-Fetch-User": "?1",
    "Connection": "keep-alive",
}


@dataclass
class EndpointResult:
    method: str
    url: str
    status: int | None = None
    redirect_history: list[str] = field(default_factory=list)
    response_headers: dict[str, str] = field(default_factory=dict)
    body_preview: str = ""
    body_full: str = ""
    error: str | None = None
    failure_category: str | None = None
    elapsed_ms: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "url": self.url,
            "status": self.status,
            "redirect_history": self.redirect_history,
            "response_headers": self.response_headers,
            "body_preview": self.body_preview,
            "body_full": self.body_full,
            "error": self.error,
            "failure_category": self.failure_category,
            "elapsed_ms": round(self.elapsed_ms, 2),
        }


@dataclass
class FeasibilityReport:
    base_url: str
    timestamp: str
    cookies_present: dict[str, bool]
    results: list[EndpointResult] = field(default_factory=list)
    conversation_id: str | None = None
    streaming_observed: bool = False
    final_verdict: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "base_url": self.base_url,
            "timestamp": self.timestamp,
            "cookies_present": self.cookies_present,
            "results": [r.to_dict() for r in self.results],
            "conversation_id": self.conversation_id,
            "streaming_observed": self.streaming_observed,
            "final_verdict": self.final_verdict,
        }


def mask_cookie(cookie: str | None) -> str:
    if not cookie:
        return "<missing>"
    if len(cookie) <= 8:
        return "***"
    return cookie[:4] + "..." + cookie[-4:]


def is_cloudflare_challenge(text: str, headers: dict[str, str]) -> bool:
    lower = text.lower()
    challenge_markers = [
        "cf-challenge",
        "captcha",
        "recaptcha",
        "turnstile",
        "checking your browser",
        "enable javascript",
        "just a moment",
        "attention required",
        "please wait",
    ]
    body_has_challenge = any(marker in lower for marker in challenge_markers)
    header_has_cf = any(k.lower().startswith("cf-") for k in headers)
    server_is_cf = "cloudflare" in headers.get("server", "").lower()

    if body_has_challenge and (header_has_cf or server_is_cf):
        return True
    if "cf-challenge" in lower or "turnstile" in lower or "recaptcha" in lower:
        return True
    return False


def classify_failure(status: int | None, text: str, headers: dict[str, str]) -> str:
    if status is None:
        return "NETWORK_OR_TRANSPORT_ERROR"
    # Successful HTTP statuses are treated as success; challenge detection is for failures.
    if 200 <= status < 300:
        return "SUCCESS"
    if is_cloudflare_challenge(text, headers):
        return "CLOUDFLARE_CHALLENGE"
    if status == 401:
        return "AUTHENTICATION_REQUIRED_OR_EXPIRED"
    if status == 403:
        return "FORBIDDEN_OR_BLOCKED"
    if status == 429:
        return "RATE_LIMITED"
    if status in (500, 502, 503, 504):
        return "UPSTREAM_SERVER_ERROR"
    if 400 <= status < 500:
        return "CLIENT_ERROR"
    return "UNKNOWN"


def body_preview(text: str, limit: int = 1200) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [{len(text) - limit} more chars]"


async def do_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    data_body: str | None = None,
    stream: bool = False,
) -> EndpointResult:
    result = EndpointResult(method=method, url=url)
    merged_headers = dict(DEFAULT_HEADERS)
    if headers:
        merged_headers.update(headers)
    if json_body is not None and "Content-Type" not in merged_headers:
        merged_headers["Content-Type"] = "application/json"
    if data_body is not None and "Content-Type" not in merged_headers:
        merged_headers["Content-Type"] = "text/plain"

    start = time.monotonic()
    try:
        if stream:
            # For streaming, read the first few chunks and record structure.
            async with client.stream(
                method,
                url,
                headers=merged_headers,
                json=json_body,
                data=data_body,
                follow_redirects=True,
            ) as response:
                result.status = response.status_code
                result.response_headers = dict(response.headers)
                result.redirect_history = [str(r.url) for r in response.history]
                chunks: list[str] = []
                async for chunk in response.aiter_text():
                    chunks.append(chunk)
                    if len("".join(chunks)) > 4000:
                        break
                result.body_full = "".join(chunks)
                result.body_preview = body_preview(result.body_full)
        else:
            response = await client.request(
                method,
                url,
                headers=merged_headers,
                json=json_body,
                data=data_body,
                follow_redirects=True,
            )
            result.status = response.status_code
            result.response_headers = dict(response.headers)
            result.redirect_history = [str(r.url) for r in response.history]
            result.body_full = response.text
            result.body_preview = body_preview(result.body_full)
    except httpx.HTTPStatusError as exc:
        result.status = exc.response.status_code if exc.response else None
        result.error = f"HTTPStatusError: {exc}"
    except httpx.RequestError as exc:
        result.error = f"RequestError: {exc}"
    except Exception as exc:
        result.error = f"Unexpected: {exc}"
    finally:
        result.elapsed_ms = (time.monotonic() - start) * 1000

    if result.error and result.status is None:
        result.failure_category = "NETWORK_OR_TRANSPORT_ERROR"
    elif result.body_full or result.status is not None:
        result.failure_category = classify_failure(
            result.status, result.body_full, result.response_headers
        )

    return result


async def phase_1_cookie_validation(client: httpx.AsyncClient) -> list[EndpointResult]:
    """Phase 1: Cookie validation. Probe authenticated-looking endpoints."""
    results: list[EndpointResult] = []
    candidates = [
        ("GET", f"{BASE_URL}/"),
        ("GET", f"{BASE_URL}/api/v2/models"),
        ("GET", f"{BASE_URL}{API_PREFIX}/v1/models"),
        ("GET", f"{BASE_URL}{API_PREFIX}/models"),
        ("GET", f"{BASE_URL}/api/auth/session"),
        ("GET", f"{BASE_URL}/api/user"),
    ]
    for method, url in candidates:
        results.append(
            await do_request(client, method, url, headers={"Accept": "application/json"})
        )
    return results


async def phase_2_model_discovery(client: httpx.AsyncClient) -> list[EndpointResult]:
    """Phase 2: Model discovery and user/session resources."""
    results: list[EndpointResult] = []
    candidates = [
        ("GET", f"{BASE_URL}/api/v2/models"),
        ("GET", f"{BASE_URL}{API_PREFIX}/v1/models"),
        ("GET", f"{BASE_URL}{API_PREFIX}/models"),
        ("GET", f"{BASE_URL}/api/v1/models"),
        ("GET", f"{BASE_URL}/api/models"),
        ("GET", f"{BASE_URL}/api/v2/auth/session"),
        ("GET", f"{BASE_URL}/api/auth/session"),
        ("GET", f"{BASE_URL}/api/v2/user"),
        ("GET", f"{BASE_URL}/api/user"),
        ("GET", f"{BASE_URL}/api/v2/conversations"),
        ("GET", f"{BASE_URL}/api/v1/conversations"),
    ]
    for method, url in candidates:
        results.append(
            await do_request(client, method, url, headers={"Accept": "application/json"})
        )
    return results


async def phase_3_conversation_creation(
    client: httpx.AsyncClient, report: FeasibilityReport
) -> list[EndpointResult]:
    """Phase 3: Try to create a conversation and send a prompt."""
    results: list[EndpointResult] = []

    # Try creating a conversation via a few candidate endpoints.
    conversation_endpoints = [
        f"{BASE_URL}/api/v2/conversation",
        f"{BASE_URL}{API_PREFIX}/conversation",
        f"{BASE_URL}/api/v1/conversation",
        f"{BASE_URL}/api/conversation",
    ]
    conversation_id: str | None = None
    for url in conversation_endpoints:
        result = await do_request(
            client,
            "POST",
            url,
            headers={"Accept": "application/json"},
            json_body={"model": "auto"},
        )
        results.append(result)
        if result.status == 200:
            try:
                data = json.loads(result.body_full)
                conversation_id = data.get("conversation_id") or data.get("id")
            except json.JSONDecodeError:
                pass
        if conversation_id:
            break

    if not conversation_id:
        # Try inferring from an error body that still returned an ID.
        for r in results:
            if r.status in (200, 201, 202):
                try:
                    data = json.loads(r.body_full)
                    conversation_id = data.get("conversation_id") or data.get("id")
                except json.JSONDecodeError:
                    pass
            if conversation_id:
                break

    report.conversation_id = conversation_id

    if not conversation_id:
        return results

    # Try to send a simple prompt.
    chat_endpoints = [
        f"{BASE_URL}/api/v2/chat/completions",
        f"{BASE_URL}{API_PREFIX}/chat/completions",
        f"{BASE_URL}/api/v1/chat/completions",
        f"{BASE_URL}/api/chat/completions",
    ]
    payload = {
        "model": "auto",
        "conversation_id": conversation_id,
        "messages": [{"role": "user", "content": "Hello. Reply with the word TEST."}],
        "stream": False,
    }
    for url in chat_endpoints:
        result = await do_request(
            client,
            "POST",
            url,
            headers={"Accept": "application/json"},
            json_body=payload,
        )
        results.append(result)
        if result.status == 200:
            break

    return results


async def phase_4_streaming(
    client: httpx.AsyncClient, report: FeasibilityReport
) -> list[EndpointResult]:
    """Phase 4: Try streaming SSE/chunked response."""
    results: list[EndpointResult] = []
    if not report.conversation_id:
        return results

    chat_endpoints = [
        f"{BASE_URL}/api/v2/chat/completions",
        f"{BASE_URL}{API_PREFIX}/chat/completions",
        f"{BASE_URL}/api/v1/chat/completions",
        f"{BASE_URL}/api/chat/completions",
    ]
    payload = {
        "model": "auto",
        "conversation_id": report.conversation_id,
        "messages": [{"role": "user", "content": "Hello. Reply with the word TEST."}],
        "stream": True,
    }
    for url in chat_endpoints:
        result = await do_request(
            client,
            "POST",
            url,
            headers={"Accept": "text/event-stream"},
            json_body=payload,
            stream=True,
        )
        results.append(result)
        if result.status == 200:
            report.streaming_observed = True
            break

    return results


def determine_verdict(report: FeasibilityReport) -> str:
    """Determine final verdict based on observed results."""
    # Check for any success (2xx) from authenticated endpoints that are not just the home page.
    authenticated_success = False
    conversation_created = report.conversation_id is not None
    prompt_sent_success = False

    for r in report.results:
        if r.status is None:
            continue
        if 200 <= r.status < 300:
            if "/api" in r.url and r.url != f"{BASE_URL}/":
                authenticated_success = True
            if "/chat/completions" in r.url and r.status == 200:
                prompt_sent_success = True

    if authenticated_success and conversation_created and prompt_sent_success:
        return VERDICT_VIABLE
    if authenticated_success and conversation_created:
        return VERDICT_VIABLE_SHAPE
    if authenticated_success:
        return VERDICT_NOT_VIABLE_CORE
    return VERDICT_NOT_VIABLE_REJECTED


async def main() -> int:
    arena_auth = os.environ.get("LMA_ARENA_AUTH_PROD_V1_0")
    cf_clearance = os.environ.get("LMA_CF_CLEARANCE")

    report = FeasibilityReport(
        base_url=BASE_URL,
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        cookies_present={
            "arena-auth-prod-v1.0": bool(arena_auth),
            "cf_clearance": bool(cf_clearance),
        },
    )

    if not arena_auth or not cf_clearance:
        print("ERROR: Required cookies are not set in the environment.", file=sys.stderr)
        print("Set LMA_ARENA_AUTH_PROD_V1_0 and LMA_CF_CLEARANCE, then run again.", file=sys.stderr)
        print("Masked values for sanity check:", file=sys.stderr)
        print(f"  arena-auth-prod-v1.0: {mask_cookie(arena_auth)}", file=sys.stderr)
        print(f"  cf_clearance:         {mask_cookie(cf_clearance)}", file=sys.stderr)
        report.final_verdict = VERDICT_NOT_VIABLE_MISSING
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
        return 1

    cookie_header = f"arena-auth-prod-v1.0={arena_auth}; cf_clearance={cf_clearance}"
    client_headers = dict(DEFAULT_HEADERS)
    client_headers["Cookie"] = cookie_header
    client_headers["Referer"] = BASE_URL + "/"
    client_headers["Origin"] = BASE_URL

    limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
    timeout = httpx.Timeout(TIMEOUT, connect=10.0)

    async with httpx.AsyncClient(
        headers=client_headers,
        timeout=timeout,
        limits=limits,
        http2=True,
        follow_redirects=True,
    ) as client:
        print("=== LM Arena Cookie-Only Feasibility Test ===")
        print(f"Base URL: {BASE_URL}")
        print(f"arena-auth-prod-v1.0: {mask_cookie(arena_auth)}")
        print(f"cf_clearance:         {mask_cookie(cf_clearance)}")
        print()

        print("Phase 1: Cookie validation")
        report.results.extend(await phase_1_cookie_validation(client))
        non_home_count = len([r for r in report.results if r.url != f"{BASE_URL}/"])
        print(f"  Probed {non_home_count} API endpoints")

        print("Phase 2: Model discovery")
        report.results.extend(await phase_2_model_discovery(client))

        print("Phase 3: Conversation creation + prompt")
        report.results.extend(await phase_3_conversation_creation(client, report))

        print("Phase 4: Streaming")
        report.results.extend(await phase_4_streaming(client, report))

    report.final_verdict = determine_verdict(report)

    print("\n=== Detailed Results ===")
    for r in report.results:
        print(f"\n{r.method} {r.url}")
        print(f"  Status: {r.status}")
        print(f"  Elapsed: {r.elapsed_ms:.1f} ms")
        if r.redirect_history:
            print(f"  Redirects: {r.redirect_history}")
        if r.error:
            print(f"  Error: {r.error}")
        print(f"  Failure category: {r.failure_category}")
        print(f"  Body preview:\n{r.body_preview[:600]}")

    print("\n=== Final Verdict ===")
    print(report.final_verdict)

    output_path = "cookie_feasibility_report.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, indent=2, ensure_ascii=False)
    print(f"\nFull report written to {output_path}")

    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        sys.exit(asyncio.run(main()))
    except KeyboardInterrupt:
        print("\nAborted.", file=sys.stderr)
        sys.exit(130)
