from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import wraps
from typing import Any, TypeVar

import structlog

from lmarena_bridge.config import settings

logger = structlog.get_logger("retry")

T = TypeVar("T")


class RetryExhaustedError(Exception):
    pass


@dataclass
class RetryPolicy:
    max_attempts: int = 5
    base_delay: float = 20.0
    max_delay: float = 120.0
    backoff_factor: float = 2.0
    jitter: bool = True

    @classmethod
    def from_settings(cls) -> RetryPolicy:
        return cls(
            max_attempts=settings.retry_max_attempts,
            base_delay=settings.retry_base_delay,
            max_delay=settings.retry_max_delay,
            backoff_factor=settings.retry_backoff_factor,
            jitter=settings.retry_jitter,
        )

    def delay_for(self, attempt: int) -> float:
        delay = self.base_delay * (self.backoff_factor**attempt)
        delay = min(delay, self.max_delay)
        if self.jitter:
            delay = delay + random.uniform(0, delay * 0.5)
        return delay


def with_retry(
    retryable: Callable[[Exception], bool] | None = None,
    policy: RetryPolicy | None = None,
) -> Callable[[Callable[..., Awaitable[T]]], Callable[..., Awaitable[T]]]:
    """Decorator for async functions that should be retried on transient failures.

    Args:
        retryable: Callable that returns True if the exception should be retried.
        policy: Optional retry policy. Defaults to settings.
    """
    if policy is None:
        policy = RetryPolicy.from_settings()

    def decorator(fn: Callable[..., Awaitable[T]]) -> Callable[..., Awaitable[T]]:
        @wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> T:
            last_exc: Exception | None = None
            for attempt in range(policy.max_attempts):
                try:
                    return await fn(*args, **kwargs)
                except Exception as exc:
                    last_exc = exc
                    if retryable is not None and not retryable(exc):
                        raise
                    if attempt == policy.max_attempts - 1:
                        break
                    delay = policy.delay_for(attempt)
                    logger.warning(
                        "retrying_after_error",
                        function=fn.__name__,
                        attempt=attempt + 1,
                        max_attempts=policy.max_attempts,
                        delay=delay,
                        error_type=type(exc).__name__,
                        error=str(exc),
                    )
                    await asyncio.sleep(delay)
            raise RetryExhaustedError(f"Failed after {policy.max_attempts} attempts: {last_exc}")

        return wrapper

    return decorator

