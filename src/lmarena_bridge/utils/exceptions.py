from __future__ import annotations


class BridgeError(Exception):
    """Base class for bridge service errors."""

    def __init__(self, message: str, code: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class InvalidCredentialsError(BridgeError):
    def __init__(self, message: str = "Invalid or missing credentials") -> None:
        super().__init__(message, "invalid_credentials", 401)


class ExpiredSessionError(BridgeError):
    def __init__(self, message: str = "Session expired or invalidated") -> None:
        super().__init__(message, "session_expired", 401)


class MissingAuthHeaderError(BridgeError):
    def __init__(self, message: str = "Missing required authentication header") -> None:
        super().__init__(message, "missing_auth_header", 401)


class CloudflareChallengeError(BridgeError):
    def __init__(self, message: str = "Cloudflare challenge page detected") -> None:
        super().__init__(message, "cloudflare_challenge", 403)


class RateLimitError(BridgeError):
    def __init__(
        self,
        message: str = "Rate limit hit on upstream service",
        retry_after: str | None = None,
        body: str | None = None,
    ) -> None:
        if body:
            message = f"{message}: {body[:1000]}"
        super().__init__(message, "rate_limit", 429)
        self.retry_after = retry_after


class RecaptchaUnavailableError(BridgeError):
    def __init__(self, message: str = "No fresh reCAPTCHA token available") -> None:
        super().__init__(message, "recaptcha_unavailable", 503)


class UpstreamError(BridgeError):
    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message, "upstream_error", status_code)


class ConversationCreationError(BridgeError):
    def __init__(self, message: str = "Failed to create conversation") -> None:
        super().__init__(message, "conversation_creation_failed", 502)


class TimeoutError(BridgeError):
    def __init__(self, message: str = "Upstream request timed out") -> None:
        super().__init__(message, "timeout", 504)


class NetworkFailureError(BridgeError):
    def __init__(self, message: str = "Network failure contacting upstream") -> None:
        super().__init__(message, "network_failure", 502)


class EvalNotFoundError(BridgeError):
    def __init__(self, eval_id: str) -> None:
        super().__init__(
            f"Evaluation {eval_id} not found on upstream",
            "eval_not_found",
            404,
        )
        self.eval_id = eval_id
