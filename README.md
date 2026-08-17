# LM Arena Bridge

An OpenAI-compatible API bridge that uses user-provided LM Arena session cookies (`arena-auth-prod-v1.0` and `cf_clearance`) instead of performing automated login.

## Features

- OpenAI-compatible endpoints: `/v1/models` and `/v1/chat/completions`.
- Encrypted at-rest storage of session cookies.
- Per-user session management with health validation.
- Conversation reuse and recovery.
- Streaming and non-streaming response support.
- Retry logic with exponential backoff.
- Diagnostics dashboard and structured logging.
- Admin endpoints for credential replacement without restart.

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
export LMA_ADMIN_TOKEN="your-admin-token"
export LMA_ENCRYPTION_KEY="$(python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")"
python -m lmarena_bridge.main
```

## Configuration

Copy `.env.example` to `.env` and set the required values:

| Variable | Description |
|----------|-------------|
| `LMA_ADMIN_TOKEN` | Bearer token for admin endpoints. |
| `LMA_ENCRYPTION_KEY` | Fernet key for cookie encryption. |
| `LMA_ARENA_BASE_URL` | Upstream LM Arena base URL. |
| `LMA_UPSTREAM_TIMEOUT` | Timeout for upstream requests. |
| `LMA_RETRY_MAX_ATTEMPTS` | Number of retries per upstream request. |

## API Usage

### Create a session (admin)

```bash
curl -X POST http://localhost:8000/admin/sessions \
  -H "Authorization: Bearer $LMA_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "arena-auth-prod-v1.0": "...",
    "cf_clearance": "..."
  }'
```

### Chat completion

```bash
curl -X POST http://localhost:8000/v1/chat/completions \
  -H "X-Session-Id: <session-id>" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "auto",
    "messages": [{"role": "user", "content": "Hello"}]
  }'
```

## Architecture

See `docs/ARCHITECTURE.md` for the complete design, data models, and deployment recommendations.

## License

MIT
