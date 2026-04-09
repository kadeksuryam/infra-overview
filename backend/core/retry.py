"""Synchronous retry helper — port of `app/retry.py`.

The legacy `retry_async` becomes `retry_sync`. Same exponential-backoff
math, same retryable status codes, same logging — but `time.sleep` instead
of `asyncio.sleep` so it's safe to call from sync contexts (DRF views,
Django management commands, ThreadPoolExecutor workers).
"""
from __future__ import annotations

import logging
import random
import time
from typing import Callable, TypeVar

logger = logging.getLogger(__name__)

# Retryable HTTP status codes (mirrors legacy)
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

T = TypeVar("T")


def retry_sync(
    func: Callable[..., T],
    *args,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retryable_exceptions: tuple = (Exception,),
    **kwargs,
) -> T:
    """Run `func(*args, **kwargs)` with exponential-backoff retry.

    Args mirror the legacy `retry_async`. Returns the function's result, or
    re-raises the final exception after `max_retries + 1` attempts.
    """
    last_exception: BaseException | None = None
    for attempt in range(max_retries + 1):
        try:
            return func(*args, **kwargs)
        except retryable_exceptions as exc:
            last_exception = exc
            if attempt >= max_retries:
                raise
            backoff = base_delay * (2 ** attempt)
            delay = min(backoff + random.uniform(0, backoff), max_delay)
            logger.warning(
                "Retry %d/%d for %s after %.1fs: %s",
                attempt + 1,
                max_retries,
                getattr(func, "__qualname__", repr(func)),
                delay,
                exc,
            )
            time.sleep(delay)
    # Unreachable, but keeps the type checker happy.
    assert last_exception is not None
    raise last_exception
