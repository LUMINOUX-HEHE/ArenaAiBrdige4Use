Agent context for LM Arena Bridge

## Build & run

- Install: `pip install -e ".[dev]"`
- Run tests: `python -m pytest tests -v`
- Run server: `python -m lmarena_bridge.main`
- Lint: `ruff check src tests` and `mypy src`

## Important notes

- The service requires `LMA_ENCRYPTION_KEY` and `LMA_ADMIN_TOKEN` to be set in production.
- Cookie values are encrypted at rest and masked in logs.
- Upstream endpoints are configurable via `LMA_ARENA_BASE_URL` and related settings.
