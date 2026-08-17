from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LMA_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "lmarena-bridge"
    debug: bool = Field(default=False)
    host: str = "127.0.0.1"
    port: int = 8000

    # Upstream Arena.ai
    arena_base_url: str = "https://arena.ai"
    arena_create_evaluation_path: str = "/nextjs-api/stream/create-evaluation"
    arena_post_evaluation_path: str = "/nextjs-api/stream/post-to-evaluation"
    upstream_timeout: float = 120.0
    upstream_connect_timeout: float = 15.0
    upstream_proxy: str | None = None

    # reCAPTCHA
    recaptcha_v3_sitekey: str = "6Led_uYrAAAAAKjxDIF58fgFtX3t8loNAK85bW9I"
    # Max time to wait for a fresh reCAPTCHA token from the extension before
    # raising a clean 503 (never fire tokenless — rapid prompts otherwise
    # trigger captcha on every message). Must exceed the extension's mint
    # cadence (20s) so a drained buffer can be refilled mid-burst.
    recaptcha_token_wait_seconds: float = 40.0
    # Tokens older than this are stale (arena.ai's widget rejects token
    # requests after ~15s) and must not be reused.
    recaptcha_token_max_age_seconds: float = 45.0

    # Retry / reliability
    retry_max_attempts: int = 5
    retry_base_delay: float = 20.0
    retry_max_delay: float = 120.0
    retry_backoff_factor: float = 2.0
    retry_jitter: bool = True

    # Rate limiting
    rate_limit_requests_per_minute: int = 5

    # Per-conversation jitter before post-to-evaluation (anti CF-profiling /
    # chat pacing). Chat posts are not subject to the global creation limiter.
    post_jitter_min_seconds: float = 3.0
    post_jitter_max_seconds: float = 8.0

    # Evaluation session reuse
    eval_session_max_messages: int = 25
    eval_session_ttl_seconds: int = 1800  # 30 min inactivity before eval session evicted
    # Optional hard-pin: always post into this eval id instead of creating new
    # ones (creation is what arena rate-limits). Empty = auto (browser-tab pin
    # via the extension, otherwise create).
    default_eval_id: str = ""
    # Consecutive post-to-evaluation failures before the eval is considered
    # dead and a fresh one is created. Eval creation is what triggers arena's
    # rate limits, so transient failures must not churn new evals.
    eval_failure_recreate_threshold: int = 2

    # Security
    encryption_key: SecretStr | None = None
    admin_token: SecretStr | None = None
    admin_ip_allowlist: list[str] = Field(default_factory=list)

    # Storage
    data_dir: Path = Path("./data")
    session_store_file: Path = Path("./data/sessions.json")
    max_conversations_per_session: int = 50
    conversation_ttl_seconds: int = 3600
    session_validate_on_startup: bool = True
    health_probe_url: str | None = None

    # Logging
    log_level: str = "INFO"
    json_logs: bool = False

    @field_validator("data_dir", "session_store_file", mode="before")
    @classmethod
    def _resolve_paths(cls, value: Any) -> Any:
        if isinstance(value, str):
            value = Path(value)
        if isinstance(value, Path):
            value = value.expanduser()
            if not value.is_absolute():
                value = Path.cwd() / value
        return value

    @property
    def create_evaluation_url(self) -> str:
        return f"{self.arena_base_url.rstrip('/')}{self.arena_create_evaluation_path}"

    @property
    def post_evaluation_url(self) -> str:
        """Base URL for posting to an evaluation. Append /{evaluation_id}."""
        return f"{self.arena_base_url.rstrip('/')}{self.arena_post_evaluation_path}"

    def generate_encryption_key_if_missing(self) -> None:
        """Create a random Fernet key and write it to the environment if not provided.

        This is a convenience for local development. In production, set LMA_ENCRYPTION_KEY.
        """
        if self.encryption_key is None:
            from cryptography.fernet import Fernet

            key = Fernet.generate_key().decode()
            os.environ["LMA_ENCRYPTION_KEY"] = key
            self.encryption_key = SecretStr(key)


settings = Settings()
