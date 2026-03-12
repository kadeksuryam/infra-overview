from __future__ import annotations

import asyncio
import logging
import random

logger = logging.getLogger(__name__)

# Retryable HTTP status codes
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


async def retry_async(
    func,
    *args,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    retryable_exceptions: tuple = (Exception,),
    **kwargs,
):
    """Execute an async function with exponential backoff retry.

    Args:
        func: Async callable to retry.
        max_retries: Maximum number of retry attempts (0 = no retry).
        base_delay: Initial delay in seconds.
        max_delay: Maximum delay between retries.
        retryable_exceptions: Tuple of exception types to retry on.
    """
    last_exception = None
    for attempt in range(max_retries + 1):
        try:
            return await func(*args, **kwargs)
        except retryable_exceptions as e:
            last_exception = e
            if attempt >= max_retries:
                raise
            # Exponential backoff with proportional jitter
            backoff = base_delay * (2 ** attempt)
            delay = min(backoff + random.uniform(0, backoff), max_delay)
            logger.warning(
                "Retry %d/%d for %s after %.1fs: %s",
                attempt + 1, max_retries, func.__qualname__, delay, e,
            )
            await asyncio.sleep(delay)
    raise last_exception  # Should never reach here, but for type safety
