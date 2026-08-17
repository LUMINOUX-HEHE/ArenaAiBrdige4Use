from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.core.metrics import MetricsCollector
from lmarena_bridge.core.transport import HttpTransport, Transport
from lmarena_bridge.core.upstream_discovery import UpstreamDiscovery
from lmarena_bridge.models import ArenaCredentials, SessionStatus, StoredCredentials, UserSession
from lmarena_bridge.utils.crypto import CredentialCrypto, generate_salt
from lmarena_bridge.utils.exceptions import NetworkFailureError, TimeoutError, UpstreamError

logger = structlog.get_logger("auth_manager")


class AuthManager:
    """Encrypts, decrypts, and validates user-provided session credentials.

    Uses the shared ``Transport`` abstraction so that HTTP or browser-based
    communication can be swapped without changing callers.
    """

    def __init__(
        self,
        transport: Transport | None = None,
        discovery: UpstreamDiscovery | None = None,
        metrics: MetricsCollector | None = None,
    ) -> None:
        self.transport = transport or HttpTransport()
        self.discovery = discovery or UpstreamDiscovery()
        self.metrics = metrics
        self.crypto = CredentialCrypto()

    async def close(self) -> None:
        await self.transport.close()
        await self.discovery.close()

    def store_credentials(self, credentials: ArenaCredentials) -> StoredCredentials:
        salt = generate_salt()
        return StoredCredentials(
            encrypted_arena_auth=self.crypto.encrypt(credentials.arena_auth_prod_v1_0),
            encrypted_cf_clearance=(
                self.crypto.encrypt(credentials.cf_clearance)
                if credentials.cf_clearance
                else None
            ),
            salt=salt,
        )

    def decrypt_credentials(self, stored: StoredCredentials) -> ArenaCredentials:
        return ArenaCredentials.model_validate(
            {
                "arena-auth-prod-v1.0": self.crypto.decrypt(stored.encrypted_arena_auth),
                "cf_clearance": (
                    self.crypto.decrypt(stored.encrypted_cf_clearance)
                    if stored.encrypted_cf_clearance
                    else None
                ),
            }
        )

    def build_cookie_header(self, credentials: ArenaCredentials) -> str:
        parts = [f"arena-auth-prod-v1.0={credentials.arena_auth_prod_v1_0}"]
        if credentials.cf_clearance:
            parts.append(f"cf_clearance={credentials.cf_clearance}")
        return "; ".join(parts)

    def get_cookie_headers(self, session: UserSession) -> dict[str, str]:
        creds = self.decrypt_credentials(session.credentials)
        return {
            "Cookie": self.build_cookie_header(creds),
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            " (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        }

    def _interpret_response(self, status: int, body: str) -> dict[str, Any]:
        lower = body.lower()
        if "cloudflare" in lower or "cf-challenge" in lower or "ray id" in lower:
            return {
                "valid": False,
                "status": SessionStatus.INVALID,
                "message": "Cloudflare challenge page detected",
            }
        if status in (401, 403):
            return {
                "valid": False,
                "status": SessionStatus.EXPIRED,
                "message": f"Upstream rejected credentials (HTTP {status})",
            }
        if status == 429:
            return {
                "valid": False,
                "status": SessionStatus.ACTIVE,
                "message": "Rate limited by upstream",
            }
        if status >= 500:
            return {
                "valid": False,
                "status": SessionStatus.ACTIVE,
                "message": f"Upstream server error (HTTP {status})",
            }
        if 200 <= status < 300:
            return {
                "valid": True,
                "status": SessionStatus.ACTIVE,
                "message": "Credentials accepted",
            }
        return {
            "valid": False,
            "status": SessionStatus.INVALID,
            "message": f"Unexpected upstream status {status}",
        }

    async def validate(self, session: UserSession) -> SessionStatus:
        """Probe the upstream service to confirm the session is still valid."""
        session.status = SessionStatus.VALIDATING
        session.updated_at = datetime.now(timezone.utc)
        headers = self.get_cookie_headers(session)

        probe_url = settings.health_probe_url or await self.discovery.get_models_endpoint()
        logger.info("validating_session", session_id=session.id, url=probe_url)

        try:
            response = await self.transport.request(
                "GET", probe_url, headers=headers, allow_redirects=False
            )
            diagnostics = self._interpret_response(response.status, response.text)
            if response.status == 429:
                if self.metrics:
                    self.metrics.inc("upstream_429_count")
            if response.status in (401, 403):
                if self.metrics:
                    self.metrics.inc(f"upstream_{response.status}_count")
            if diagnostics["valid"]:
                session.status = SessionStatus.ACTIVE
                session.record_success()
                logger.info("session_validated", session_id=session.id)
                return SessionStatus.ACTIVE
            session.status = diagnostics["status"]
            session.record_failure(diagnostics["message"])
            logger.warning(
                "session_validation_failed",
                session_id=session.id,
                status=response.status,
                reason=diagnostics["message"],
            )
            return session.status
        except NetworkFailureError as exc:
            session.record_failure(f"Network failure: {exc}")
            raise
        except TimeoutError:
            session.record_failure("Validation timed out")
            raise
        except Exception as exc:
            session.record_failure(f"Unexpected validation error: {exc}")
            logger.exception("validation_error", session_id=session.id)
            raise UpstreamError(str(exc)) from exc


# Global singleton. Call ``await auth_manager.close()`` on shutdown.
auth_manager = AuthManager()
