from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_serializer


class SessionStatus(str, enum.Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    INVALID = "invalid"
    VALIDATING = "validating"


class ArenaCredentials(BaseModel):
    """Plaintext cookie credentials supplied by the user.

    This model is used for input only. Stored credentials are encrypted immediately.
    ``cf_clearance`` is optional because Cloudflare challenges are not always required.
    """

    arena_auth_prod_v1_0: str = Field(alias="arena-auth-prod-v1.0")
    cf_clearance: str | None = None


class StoredCredentials(BaseModel):
    encrypted_arena_auth: str
    encrypted_cf_clearance: str | None = None
    salt: str

    def ciphertext_fingerprint(self) -> str:
        """Return a stable hashable fingerprint without exposing the ciphertext."""
        suffix = self.encrypted_cf_clearance[-16:] if self.encrypted_cf_clearance else "none"
        return f"{self.encrypted_arena_auth[:16]}...{suffix}"


class UserSession(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    user_id: str = "default"
    credentials: StoredCredentials
    status: SessionStatus = SessionStatus.VALIDATING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_success_at: datetime | None = None
    last_error_at: datetime | None = None
    last_error_message: str | None = None
    request_count: int = 0
    failure_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_serializer("created_at", "updated_at", "last_success_at", "last_error_at")
    def serialize_datetime(self, value: datetime | None) -> str | None:
        if value is None:
            return None
        return value.isoformat()

    def record_success(self) -> None:
        self.last_success_at = datetime.now(timezone.utc)
        self.updated_at = datetime.now(timezone.utc)
        self.request_count += 1
        self.last_error_message = None
        self.last_error_at = None

    def record_failure(self, message: str) -> None:
        self.last_error_at = datetime.now(timezone.utc)
        self.updated_at = datetime.now(timezone.utc)
        self.failure_count += 1
        self.last_error_message = message

    def mark_expired(self, reason: str) -> None:
        self.status = SessionStatus.EXPIRED
        self.record_failure(reason)

    def mark_invalid(self, reason: str) -> None:
        self.status = SessionStatus.INVALID
        self.record_failure(reason)


class ConversationStatus(str, enum.Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    FAILED = "failed"
    RECOVERING = "recovering"


class Conversation(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    session_id: str
    upstream_conversation_id: str | None = None
    model: str | None = None
    status: ConversationStatus = ConversationStatus.ACTIVE
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    last_activity_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    message_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_serializer("created_at", "last_activity_at")
    def serialize_datetime(self, value: datetime) -> str:
        return value.isoformat()

    def touch(self) -> None:
        self.last_activity_at = datetime.now(timezone.utc)


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str | list[dict[str, Any]]
    name: str | None = None


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessage]
    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    stream: bool = False
    user: str | None = None
    n: int | None = 1
    stop: str | list[str] | None = None
    presence_penalty: float | None = None
    frequency_penalty: float | None = None
    extra_body: dict[str, Any] | None = None


class ModelInfo(BaseModel):
    id: str
    object: Literal["model"] = "model"
    created: int = 0
    owned_by: str = "lmarena"


class ModelsResponse(BaseModel):
    object: Literal["list"] = "list"
    data: list[ModelInfo]


class Choice(BaseModel):
    index: int = 0
    message: ChatMessage | None = None
    delta: ChatMessage | None = None
    finish_reason: str | None = None
    logprobs: Any | None = None


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[Choice]
    usage: Usage | None = None


class ChatCompletionStreamResponse(BaseModel):
    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int
    model: str
    choices: list[Choice]


class ErrorDetail(BaseModel):
    code: str
    message: str
    type: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class SessionCreateResponse(BaseModel):
    session_id: str
    status: SessionStatus
    created_at: str


class DiagnosticsSnapshot(BaseModel):
    sessions_total: int
    sessions_active: int
    sessions_expired: int
    sessions_invalid: int
    conversations_active: int
    conversations_total: int
    requests_total: int
    requests_success: int
    requests_failed: int
    average_latency_ms: float | None
    last_success_at: str | None
    recent_errors: list[dict[str, Any]]


# ---- Arena-specific models ----


class RecaptchaV3Token(BaseModel):
    """A single reCAPTCHA v3 token from the browser extension."""
    token: str
    action: str = "chat_submit"
    age_ms: int = 0


class RecaptchaV2Token(BaseModel):
    """A single reCAPTCHA v2 token from the browser extension."""
    token: str
    age_ms: int = 0


class ArenaModelCapabilities(BaseModel):
    """Capabilities reported by Arena for a model."""
    input_capabilities: list[str] = Field(default_factory=list, alias="inputCapabilities")
    output_capabilities: list[str] = Field(default_factory=list, alias="outputCapabilities")

    model_config = {"populate_by_name": True}


class ArenaModelInfo(BaseModel):
    """A model entry as reported by the Arena frontend."""
    id: str
    public_name: str = Field(alias="publicName", default="")
    capabilities: ArenaModelCapabilities = Field(default_factory=ArenaModelCapabilities)

    model_config = {"populate_by_name": True}


class TokenPushPayload(BaseModel):
    """Payload received from the browser extension via POST /push."""
    cookies: dict[str, str] = Field(default_factory=dict)
    auth_token: str | None = None
    cf_clearance: str | None = None
    v3_tokens: list[RecaptchaV3Token] = Field(default_factory=list)
    v2_token: RecaptchaV2Token | None = None
    models: list[ArenaModelInfo] = Field(default_factory=list)
    next_actions: dict[str, str] = Field(default_factory=dict)
    debug_mint: dict[str, Any] | None = None
    current_evaluation_id: str | None = None
