# LMArena Bridge Fix — Task Tracker

## Phase 1: Fix Import Bugs
- [ ] Fix `import json` at bottom of `upstream_discovery.py`
- [ ] Fix `import asyncio` at bottom of `transport.py`
- [ ] Fix `import asyncio` at bottom of `retry.py`

## Phase 2: Update Models & Config
- [ ] Make `cf_clearance` optional in `ArenaCredentials`
- [ ] Add `TokenPushPayload` and `ArenaModel` models
- [ ] Update `config.py` with real Arena endpoints

## Phase 3: New Core Modules
- [ ] Create `core/token_store.py`
- [ ] Create `core/arena_client.py`

## Phase 4: Rewrite Request/Response Flow
- [ ] Rewrite `core/request_router.py`
- [ ] Rewrite `core/response_parser.py`

## Phase 5: Update API Layer
- [ ] Create `api/push.py`
- [ ] Update `api/routes.py`
- [ ] Update `api/dependencies.py`
- [ ] Update `core/auth_manager.py`
- [ ] Update `main.py`

## Phase 6: Tests & Verification
- [ ] Update tests
- [ ] Run tests
- [ ] Run lint
- [ ] Verify server starts
