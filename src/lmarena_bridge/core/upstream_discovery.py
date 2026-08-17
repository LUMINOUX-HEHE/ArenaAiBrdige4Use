from __future__ import annotations

from typing import Any

import structlog

from lmarena_bridge.config import settings
from lmarena_bridge.core.token_store import token_store

logger = structlog.get_logger("upstream_discovery")


class UpstreamDiscovery:
    """Provides model information from the token store.

    The actual endpoints are now well-known (create-evaluation and post-to-evaluation).
    Models come from the browser extension via the token store.
    """

    async def close(self) -> None:
        pass

    def invalidate(self) -> None:
        pass

    async def get_models_endpoint(self) -> str:
        """Return a safe GET probe URL for session validation.

        A bare GET on the arena.ai root returns the app shell without
        consuming quota; this lets session validation complete instead of
        stalling on an empty URL.
        """
        return f"{settings.arena_base_url.rstrip('/')}/"

    async def discover_models(self) -> list[str]:
        model_names = token_store.get_model_names()
        return model_names or ["auto"]

    def _extract_models(self, data: Any) -> list[str]:
        return []

