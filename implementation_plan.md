  # Fix LMArena Bridge — Complete Rewrite to Arena.ai's Real API

  ## Problem Summary

  The bridge is non-functional because it targets fictitious REST endpoints (`/api/chat/completions`, `/api/conversation`) that don't exist on LMArena (arena.ai). The actual platform uses **Next.js Server Actions** with streaming endpoints at:

  - `https://arena.ai/nextjs-api/stream/create-evaluation` — Creates a new chat evaluation (conversation)
  - `https://arena.ai/nextjs-api/stream/post-to-evaluation/{id}` — Sends a message to an evaluation and streams the response

  Additionally, the platform requires **reCAPTCHA Enterprise tokens** for every request, which means a simple cookie-only approach won't work for automated API calls. The reference project `arena2api` solves this via a **browser extension** that captures reCAPTCHA tokens from an active browser session and feeds them to the proxy server.

  ## User Review Required

  > [!IMPORTANT]
  > **reCAPTCHA Token Requirement**: Arena.ai requires reCAPTCHA Enterprise tokens for chat submissions. The bridge needs a mechanism to receive these tokens. This plan implements a **token push endpoint** (`POST /push`) that a browser extension or user script can call to supply fresh tokens. Without this, chat requests will fail.

  > [!WARNING]
  > **Model List**: The model list is not available from a simple API endpoint. It must be either scraped from the page's Next.js data or pushed by the browser extension. This plan implements both approaches.

  > [!CAUTION]
  > **Terms of Service**: Automated access to arena.ai may violate their ToS. This tool is for personal/research use only.

  ## Open Questions

  > [!IMPORTANT]
  > 1. **Do you want me to also build a Chrome extension** for pushing reCAPTCHA tokens and cookies, or should I just build the server-side token receiver and document the expected format?
  > 2. **Credential flow**: Should we keep the current encrypted session store approach, or simplify to an in-memory store that receives fresh cookies from the browser extension on each push?

  ## Proposed Changes

  ### Overview of Architecture Change

  ```
  BEFORE (broken):
    Client → Bridge → /api/chat/completions (doesn't exist) → ❌

  AFTER (working):
    Browser Extension → POST /push (tokens + cookies + models)
    Client → POST /v1/chat/completions → Bridge → arena.ai/nextjs-api/stream/* → ✅ streaming SSE
  ```

  ---

  ### Core: Arena Client (NEW)

  #### [NEW] [arena_client.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/arena_client.py)

  New module that implements the actual Arena.ai API protocol:

  - `create_evaluation(model_id, recaptcha_token, cookies)` — POST to `/nextjs-api/stream/create-evaluation`
  - `post_to_evaluation(eval_id, messages, recaptcha_token, cookies)` — POST to `/nextjs-api/stream/post-to-evaluation/{id}`
  - Handles the streaming NDJSON response format (not SSE — Arena uses chunked JSON)
  - Properly constructs headers: `Cookie`, `Content-Type`, `Origin`, `Referer`, etc.
  - Detects Cloudflare challenges and auth failures

  ---

  ### Core: Token Store (NEW)

  #### [NEW] [token_store.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/token_store.py)

  In-memory store that receives data from the browser extension:

  - Stores cookies, `arena-auth-prod-v1.0` token, `cf_clearance`
  - Manages reCAPTCHA v3 token pool (FIFO, auto-expire after 120s)
  - Manages reCAPTCHA v2 token (single-use, auto-expire)
  - Stores discovered model list (from page data)
  - `pop_v3_token()` / `pop_v2_token()` for consuming tokens
  - `build_cookie_header()` for building the Cookie header
  - `active` property to check if extension is connected

  ---

  ### API: Token Push Endpoint (NEW)

  #### [NEW] [push.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/api/push.py)

  `POST /push` — Receives JSON from browser extension:
  ```json
  {
    "cookies": {"arena-auth-prod-v1.0": "...", "cf_clearance": "..."},
    "auth_token": "...",
    "v3_tokens": [{"token": "...", "action": "chat_submit", "age_ms": 500}],
    "v2_token": {"token": "...", "age_ms": 100},
    "models": [{"id": "...", "publicName": "...", "capabilities": {...}}]
  }
  ```

  `GET /status` — Returns current token/cookie state for debugging.

  ---

  ### Core: Request Router Rewrite

  #### [MODIFY] [request_router.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/request_router.py)

  Complete rewrite:
  - Remove all references to `/api/chat/completions` and `/api/conversation`
  - Use `ArenaClient` to create evaluations and post messages
  - Use `TokenStore` to get reCAPTCHA tokens and cookies
  - Convert OpenAI `ChatCompletionRequest` → Arena evaluation format
  - Convert Arena streaming response → OpenAI SSE chunks (`data: {...}\n\n`)
  - Support both streaming and non-streaming modes
  - Map model names: `publicName` → internal `id`

  ---

  ### Core: Response Parser Update

  #### [MODIFY] [response_parser.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/response_parser.py)

  Rewrite to handle Arena's actual response format:
  - Arena returns NDJSON (newline-delimited JSON) chunks
  - Each chunk contains a `type` field: `data`, `done`, `error`, etc.
  - Extract the text content and convert to OpenAI format

  ---

  ### Models & Config

  #### [MODIFY] [models.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/models.py)

  - Make `cf_clearance` optional on `ArenaCredentials`
  - Add `ArenaModel` pydantic model for discovered models
  - Add `TokenPushPayload` model for the push endpoint

  #### [MODIFY] [config.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/config.py)

  - Update endpoint URLs to the real ones (`/nextjs-api/stream/...`)
  - Remove non-existent endpoint configs
  - Add reCAPTCHA site key config
  - Update `arena_base_url` default to `https://arena.ai`

  ---

  ### API: Routes Update

  #### [MODIFY] [routes.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/api/routes.py)

  - `/v1/models` — Return models from TokenStore (pushed by extension)
  - `/v1/chat/completions` — Use the rewritten RequestRouter with ArenaClient
  - Remove dependency on session credentials for model listing (use token store)
  - Support cookie-only auth via token store (no need for `X-Session-Id` headers when extension is active)

  #### [MODIFY] [dependencies.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/api/dependencies.py)

  - Make auth optional when token store is active
  - Provide `get_token_store()` dependency
  - Remove hard error on missing auth headers

  ---

  ### Core: Remove / Simplify Dead Code

  #### [MODIFY] [upstream_discovery.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/upstream_discovery.py)

  - Fix the `import json` at bottom bug
  - Simplify: remove probing for non-existent endpoints
  - Use model list from TokenStore instead

  #### [MODIFY] [transport.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/transport.py)

  - Fix `import asyncio` at bottom bug  

  #### [MODIFY] [retry.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/utils/retry.py)

  - Fix `import asyncio` at bottom bug

  ---

  ### Main App

  #### [MODIFY] [main.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/main.py)

  - Include the new push router
  - Initialize TokenStore in lifespan

  ---

  ### Auth Manager

  #### [MODIFY] [auth_manager.py](file:///c:/Users/Sahil/Pictures/lmarena/src/lmarena_bridge/core/auth_manager.py)

  - Support optional `cf_clearance`  
  - Build cookie header that works with or without `cf_clearance`

  ---

  ### Tests

  #### [MODIFY] [tests/](file:///c:/Users/Sahil/Pictures/lmarena/tests/)

  - Update tests to work with new architecture
  - Add tests for TokenStore, ArenaClient mock
  - Fix broken conftest and test files

  ---

  ## File Change Summary

  | Action | File | Description |
  |--------|------|-------------|
  | NEW | `core/arena_client.py` | Real Arena.ai API client |
  | NEW | `core/token_store.py` | reCAPTCHA token + cookie store |
  | NEW | `api/push.py` | Token push endpoint for browser extension |
  | MODIFY | `core/request_router.py` | Complete rewrite for Arena API |
  | MODIFY | `core/response_parser.py` | Parse Arena NDJSON responses |
  | MODIFY | `models.py` | Fix credentials, add new models |
  | MODIFY | `config.py` | Update URLs and config |
  | MODIFY | `api/routes.py` | Update API endpoints |
  | MODIFY | `api/dependencies.py` | Make auth flexible |
  | MODIFY | `core/upstream_discovery.py` | Fix import bug, simplify |
  | MODIFY | `core/transport.py` | Fix import bug |
  | MODIFY | `utils/retry.py` | Fix import bug |
  | MODIFY | `main.py` | Wire new components |
  | MODIFY | `core/auth_manager.py` | Support optional cf_clearance |
  | MODIFY | `tests/*` | Update for new architecture |

  ## Verification Plan

  ### Automated Tests
  ```bash
  python -m pytest tests -v
  ```

  ### Manual Verification
  1. Start the server: `python -m lmarena_bridge.main`
  2. Verify `/health` returns `{"status": "ok"}`
  3. Verify `/status` returns token store state
  4. Verify `/v1/models` returns model list (will be empty until extension pushes data)
  5. Verify the server starts without import errors or crashes
  6. Verify lint passes: `ruff check src tests`
