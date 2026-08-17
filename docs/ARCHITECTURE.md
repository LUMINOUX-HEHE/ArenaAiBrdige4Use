# LM Arena Bridge - Architecture & Design

## 1. Project Overview

LM Arena Bridge is a lightweight, OpenAI-compatible API gateway that operates on **user-provided LM Arena session cookies** (`arena-auth-prod-v1.0` and `cf_clearance`). The service does not perform automated login, password management, or account registration. Its only responsibility is to safely store, validate, and use those cookies to expose `/v1/models` and `/v1/chat/completions` to downstream clients.

## 2. Folder Structure

```
lmarena-bridge/
├── .env.example                 # Example environment variables
├── README.md                    # Quick start and usage
├── pyproject.toml               # Packaging, dependencies, and tool config
├── kilo.json                    # Kilo project metadata
├── src/lmarena_bridge/
│   ├── config.py                # Pydantic settings and environment config
│   ├── main.py                  # FastAPI application and global middleware
│   ├── models.py                # Pydantic data models and schemas
│   ├── core/
│   │   ├── auth_manager.py      # Encryption, decryption, cookie validation
│   │   ├── session_manager.py   # Persistent session lifecycle
│   │   ├── conversation_manager.py # Conversation reuse and cleanup
│   │   ├── request_router.py    # Upstream forwarding and retry logic
│   │   └── response_parser.py   # OpenAI response normalization
│   ├── api/
│   │   ├── dependencies.py      # Credential resolution and dependency factories
│   │   ├── routes.py            # OpenAI-compatible public endpoints
│   │   ├── admin.py             # Admin session management endpoints
│   │   └── diagnostics.py       # Metrics and diagnostics dashboard
│   └── utils/
│       ├── crypto.py            # Fernet encryption and secret masking
│       ├── logger.py            # Structured logging setup
│       ├── retry.py             # Exponential backoff decorator
│       └── exceptions.py        # Bridge error hierarchy
├── tests/                       # Pytest suite
│   ├── conftest.py
│   ├── test_crypto.py
│   ├── test_session_manager.py
│   ├── test_conversation_manager.py
│   └── test_api.py
└── docs/
    └── ARCHITECTURE.md          # This document
```

## 3. Architecture Modules

### 3.1 Authentication Manager (`core/auth_manager.py`)

- **Responsibilities**
  - Encrypt and decrypt cookie values using Fernet.
  - Build request headers from a decrypted session.
  - Validate a session by probing the upstream service.
  - Detect Cloudflare challenge pages, credential rejection, and network failures.
- **Key behaviors**
  - Plaintext cookies are never persisted; only encrypted ciphertext is stored.
  - Validation performs an HTTP GET to a health probe URL (default: upstream `/v1/models`).
  - Returns a clear `SessionStatus` enum (`active`, `expired`, `invalid`, `validating`).

### 3.2 Session Manager (`core/session_manager.py`)

- **Responsibilities**
  - Create, read, update, and delete sessions.
  - Persist sessions atomically to JSON with an async lock.
  - Mark sessions as expired/invalid after upstream failures.
  - Enforce session health before expensive operations.
- **Storage**
  - File path configured by `LMA_SESSION_STORE_FILE`.
  - Writes are atomic: data is written to a `.tmp` file and then renamed.
- **Lifecycle**
  1. `validating` while the upstream probe runs.
  2. `active` if the probe succeeds.
  3. `expired` or `invalid` if the probe fails or credentials are rejected.
  4. Cleanup task removes dead sessions.

### 3.3 Conversation Manager (`core/conversation_manager.py`)

- **Responsibilities**
  - Track per-session conversation IDs.
  - Reuse existing conversations when a client provides a conversation ID.
  - Create new conversations on the upstream service when needed.
  - Mark conversations as failed/recovered and clean up stale ones.
- **TTL**
  - Conversations are eligible for cleanup after `LMA_CONVERSATION_TTL_SECONDS`.

### 3.4 Request Router (`core/request_router.py`)

- **Responsibilities**
  - Convert OpenAI `ChatCompletionRequest` into the upstream payload format.
  - Attach the correct `Cookie` header from the decrypted session.
  - Create upstream conversations if needed.
  - Retry transient failures with exponential backoff.
  - Forward both streaming and non-streaming requests.

### 3.5 Response Parser (`core/response_parser.py`)

- **Responsibilities**
  - Parse upstream JSON responses into `ChatCompletionResponse`.
  - Convert SSE stream chunks into OpenAI-style `chat.completion.chunk` events.
  - Provide sensible fallbacks for non-standard upstream shapes (`output`, `response`, `text`).

### 3.6 API Layer (`api/`)

- **Public routes** (`routes.py`)
  - `GET /v1/models`
  - `POST /v1/chat/completions`
- **Admin routes** (`admin.py`)
  - `POST /admin/sessions`
  - `POST /admin/sessions/{id}/replace`
  - `GET /admin/sessions`
  - `GET /admin/sessions/{id}`
  - `DELETE /admin/sessions/{id}`
  - `POST /admin/sessions/{id}/validate`
- **Diagnostics routes** (`diagnostics.py`)
  - `GET /diagnostics/`
  - `GET /diagnostics/snapshot`
- **Dependencies** (`dependencies.py`)
  - `resolve_session_credentials`: reads cookies/session ID from headers.
  - `verify_admin`: bearer-token and optional IP allowlist protection.
  - Factory dependencies for all core managers to enable testing.

### 3.7 Diagnostics Module (`api/diagnostics.py`)

- **Responsibilities**
  - Collect request success/failure counts, latency, and recent errors.
  - Expose a snapshot of sessions and conversations.
  - All diagnostics endpoints require admin authentication.

### 3.8 Configuration Manager (`config.py`)

- **Responsibilities**
  - Load settings from environment variables and `.env` files.
  - Resolve upstream endpoint URLs.
  - Generate a development-only encryption key if none is configured.

## 4. API Specifications

### 4.1 `GET /v1/models`

Returns an OpenAI-compatible model list. The route tries to fetch the list from the upstream service using the active session; if that fails it returns a default list.

**Headers**
- `X-Session-Id: <session-id>` (optional if cookie headers are provided)
- `X-Arena-Auth-Prod-V1-0: <cookie>` + `X-Cf-Clearance: <cookie>` (alternative)
- `Cookie: arena-auth-prod-v1.0=...; cf_clearance=...` (alternative)

**Response**
```json
{
  "object": "list",
  "data": [
    {"id": "auto", "object": "model", "created": 0, "owned_by": "lmarena"}
  ]
}
```

### 4.2 `POST /v1/chat/completions`

OpenAI-compatible chat completion endpoint.

**Request body**
```json
{
  "model": "auto",
  "messages": [{"role": "user", "content": "Hello"}],
  "stream": false
}
```

**Non-streaming response**
```json
{
  "id": "<conversation-id>",
  "object": "chat.completion",
  "created": 1710000000,
  "model": "auto",
  "choices": [
    {
      "index": 0,
      "message": {"role": "assistant", "content": "..."},
      "finish_reason": "stop"
    }
  ],
  "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
}
```

**Streaming response**
Returns `text/event-stream` chunks in OpenAI format ending with `data: [DONE]\n\n`.

### 4.3 Admin endpoints

All admin endpoints require the `Authorization: Bearer <LMA_ADMIN_TOKEN>` header.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/admin/sessions` | Store new encrypted cookies and validate them. |
| POST | `/admin/sessions/{id}/replace` | Replace credentials for an existing session. |
| GET | `/admin/sessions` | List all sessions with credentials masked. |
| GET | `/admin/sessions/{id}` | Get a single session. |
| DELETE | `/admin/sessions/{id}` | Delete a session. |
| POST | `/admin/sessions/{id}/validate` | Force re-validation. |

### 4.4 Diagnostics endpoints

Require admin authentication.

| Method | Path | Description |
|--------|------|-------------|
| GET | `/diagnostics/` | Full dashboard with sessions and conversations. |
| GET | `/diagnostics/snapshot` | Compact operational snapshot. |

## 5. Data Models

### 5.1 `ArenaCredentials`

Input model for plaintext cookies.

| Field | Alias | Description |
|-------|-------|-------------|
| `arena_auth_prod_v1_0` | `arena-auth-prod-v1.0` | LM Arena auth cookie. |
| `cf_clearance` | `cf_clearance` | Cloudflare clearance cookie. |

### 5.2 `StoredCredentials`

Encrypted at-rest form.

| Field | Description |
|-------|-------------|
| `encrypted_arena_auth` | Fernet ciphertext. |
| `encrypted_cf_clearance` | Fernet ciphertext. |
| `salt` | Random salt for key derivation. |

### 5.3 `UserSession`

| Field | Description |
|-------|-------------|
| `id` | UUID. |
| `user_id` | Logical user identifier. |
| `credentials` | `StoredCredentials`. |
| `status` | `active`, `expired`, `invalid`, or `validating`. |
| `created_at`, `updated_at` | UTC timestamps. |
| `last_success_at`, `last_error_at` | Health tracking. |
| `request_count`, `failure_count` | Usage counters. |
| `metadata` | Extra user-provided data. |

### 5.4 `Conversation`

| Field | Description |
|-------|-------------|
| `id` | Bridge-generated UUID. |
| `session_id` | Owning session. |
| `upstream_conversation_id` | Upstream service conversation ID. |
| `model` | Model name. |
| `status` | `active`, `closed`, `failed`, `recovering`. |
| `created_at`, `last_activity_at` | UTC timestamps. |
| `message_count` | Number of exchanged messages. |

## 6. Error Handling Strategy

All errors are normalized to an OpenAI-style error envelope:

```json
{
  "error": {
    "code": "<machine-code>",
    "message": "<human-readable>",
    "type": "<ExceptionClassName>"
  }
}
```

### 6.1 Error mapping

| Scenario | HTTP Status | Error Code | Behavior |
|----------|-------------|------------|----------|
| Invalid or missing credentials | 401 | `invalid_credentials` | Returned when headers are wrong or session not found. |
| Expired session | 401 | `session_expired` | Session exists but status is `expired` or `invalid`. |
| Missing auth header | 401 | `missing_auth_header` | No cookies and no session ID provided. |
| Cloudflare challenge | 403 | `cloudflare_challenge` | Detected by `cf-ray` header or `cloudflare` in body. |
| Rate limit | 429 | `rate_limit` | Upstream returned 429. |
| Network failure | 502 | `network_failure` | TCP/DNS error contacting upstream. |
| Timeout | 504 | `timeout` | Request exceeded `LMA_UPSTREAM_TIMEOUT`. |
| Upstream error | 502/503 | `upstream_error` | Any non-2xx upstream response. |
| Conversation creation failure | 502 | `conversation_creation_failed` | Upstream did not return a conversation ID. |

### 6.2 Retry policy

- Transient errors (`NetworkFailureError`, `TimeoutError`, `UpstreamError`, `RateLimitError`, generic `aiohttp.ClientError`) are retried up to `LMA_RETRY_MAX_ATTEMPTS`.
- Delay is exponential with optional jitter: `base_delay * backoff^attempt`, capped at `LMA_RETRY_MAX_DELAY`.
- Credential rejection and Cloudflare challenges are **not** retried because they cannot self-resolve.

## 7. Session Lifecycle Design

```
[User provides cookies]
        |
        v
[Create session] --(encrypt)--> [StoredCredentials]
        |
        v
[VALIDATING] --probe upstream--> success --> [ACTIVE]
                           |           |
                           |           +-- record success, last_success_at
                           |
                           +-- failure --> [EXPIRED] / [INVALID]
                                        |
                                        +-- record failure, last_error_at
```

- **Active sessions** are reused until they are marked expired or invalid.
- **Expired sessions** can be recovered by calling `/admin/sessions/{id}/replace` with fresh cookies.
- **Validation** is performed on creation, on credential replacement, and before every expensive request via `get_session` checks.
- **Cleanup** removes dead sessions from the store on demand or via a scheduled task.

## 8. Security Considerations

### 8.1 Credential storage
- Cookies are encrypted with Fernet before being written to disk.
- The encryption key (`LMA_ENCRYPTION_KEY`) must be a 32-byte base64-encoded Fernet key in production.
- A fallback PBKDF2 derivation is used only when the key is not a valid Fernet key; this is intended for development convenience.

### 8.2 Logging
- Cookie values are never logged in plaintext.
- `SecretMask.cookie_header()` replaces `arena-auth-prod-v1.0` and `cf_clearance` values with `***`.
- Diagnostics endpoints expose only ciphertext fingerprints, never keys or plaintext.

### 8.3 Administrative access
- Admin endpoints require `LMA_ADMIN_TOKEN` as a bearer token.
- Optional `LMA_ADMIN_IP_ALLOWLIST` restricts access by client IP.
- Admin token is read via a `SecretStr` and never exposed in logs or config dumps.

### 8.4 Session isolation
- Sessions are keyed by UUID; there is no cross-user sharing unless a session ID is intentionally shared.
- Each request resolves its own session; no global shared authenticated state is used for request processing.

### 8.5 Input sanitization
- All request bodies are validated by Pydantic models.
- Cookie headers are parsed and only the expected names are used.
- Extra body fields are passed through but only after JSON decoding/encoding.

## 9. Logging Strategy

- **Framework**: `structlog` with standard library logging integration.
- **Format**: JSON when `LMA_JSON_LOGS=true`, otherwise colored console output.
- **Context**: Every log event includes a timestamp, log level, and structured key/value pairs.
- **Sensitive data**: Cookie values and admin tokens are masked before logging.
- **Levels**:
  - `INFO`: service start, session create/validate/delete, request success.
  - `WARNING`: retry events, session validation failures, expired sessions, Cloudflare challenges.
  - `ERROR`: upstream errors, conversation creation failures, unhandled exceptions.
- **Request metrics**: Global middleware records latency, success/failure, and recent errors for the diagnostics dashboard.

## 10. Testing Plan

### 10.1 Unit tests
- `test_crypto.py`: encryption round-trip, cookie masking, credential model aliases.
- `test_session_manager.py`: session creation, persistence, expiry, credential replacement.
- `test_conversation_manager.py`: conversation creation, reuse, cleanup.

### 10.2 API tests
- `test_api.py`: health endpoint, missing auth headers, admin session lifecycle, model listing, chat completions (with mocked upstream).

### 10.3 Running tests
```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
python -m pytest tests -v
```

### 10.4 Linting and type checking
```bash
ruff check src tests
mypy src
```

### 10.5 Future test additions
- Mock upstream streaming responses and verify SSE chunk format.
- Test retry behavior with a fake upstream that fails a fixed number of times.
- Test Cloudflare challenge detection and session invalidation.
- Test IP allowlist enforcement on admin endpoints.

## 11. Production Deployment Recommendations

### 11.1 Environment
- Use Python 3.10+.
- Set `LMA_ENCRYPTION_KEY` to a strong Fernet key generated by `Fernet.generate_key()`.
- Set `LMA_ADMIN_TOKEN` to a long random value.
- Run behind a reverse proxy (nginx, Caddy, Traefik) with TLS termination.
- Bind to `127.0.0.1` or a private interface if the reverse proxy is on the same host.

### 11.2 Secrets management
- Do not commit `.env` or `data/sessions.json`.
- Load `LMA_ENCRYPTION_KEY` and `LMA_ADMIN_TOKEN` from a secret manager (e.g., HashiCorp Vault, AWS Secrets Manager, Kubernetes secrets).
- Rotate the admin token periodically.

### 11.3 High availability
- Run multiple bridge instances behind a load balancer.
- Share the session store (currently a local JSON file) via a network-backed store such as Redis or PostgreSQL for multi-instance deployments.
- Use a persistent volume for the `data/` directory if the JSON store is sufficient.

### 11.4 Monitoring
- Enable JSON logs (`LMA_JSON_LOGS=true`) and ship them to a log aggregator.
- Poll `/health` for liveness/readiness.
- Poll `/diagnostics/snapshot` for operational metrics (requires admin token).
- Set up alerts for `requests_failed` spikes and `sessions_expired` increases.

### 11.5 Rate limiting and abuse prevention
- Configure the reverse proxy to rate limit public endpoints.
- Limit `LMA_RETRY_MAX_ATTEMPTS` to avoid hammering the upstream service.
- Use `LMA_ADMIN_IP_ALLOWLIST` to restrict administrative access.

### 11.6 Backup and recovery
- Back up the `data/` directory or the shared session store regularly.
- Document the procedure for credential replacement: users can provide fresh cookies via `/admin/sessions/{id}/replace` without restarting the service.

### 11.7 Docker example
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install -e "."
EXPOSE 8000
CMD ["python", "-m", "lmarena_bridge.main"]
```

```yaml
# docker-compose.yml
version: "3.8"
services:
  bridge:
    build: .
    ports:
      - "8000:8000"
    environment:
      LMA_ADMIN_TOKEN: ${LMA_ADMIN_TOKEN}
      LMA_ENCRYPTION_KEY: ${LMA_ENCRYPTION_KEY}
      LMA_LOG_LEVEL: INFO
      LMA_JSON_LOGS: "true"
    volumes:
      - ./data:/app/data
```
