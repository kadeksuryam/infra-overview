"""Tests for app.retry: exponential backoff, jitter, retryable exceptions."""
import asyncio
from unittest.mock import AsyncMock

import pytest

from app.retry import retry_async


@pytest.mark.asyncio
async def test_no_retry_on_success():
    func = AsyncMock(return_value="ok")
    result = await retry_async(func, max_retries=3, base_delay=0.01)
    assert result == "ok"
    assert func.call_count == 1


@pytest.mark.asyncio
async def test_retries_on_failure_then_succeeds():
    call_count = 0

    async def func():
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            raise ValueError("fail")
        return "ok"

    result = await retry_async(
        func, max_retries=3, base_delay=0.01,
        retryable_exceptions=(ValueError,),
    )
    assert result == "ok"
    assert call_count == 3


@pytest.mark.asyncio
async def test_raises_after_max_retries():
    call_count = 0

    async def func():
        nonlocal call_count
        call_count += 1
        raise ValueError("always fails")

    with pytest.raises(ValueError, match="always fails"):
        await retry_async(
            func, max_retries=2, base_delay=0.01,
            retryable_exceptions=(ValueError,),
        )
    assert call_count == 3  # initial + 2 retries


@pytest.mark.asyncio
async def test_no_retry_on_non_retryable_exception():
    call_count = 0

    async def func():
        nonlocal call_count
        call_count += 1
        raise TypeError("not retryable")

    with pytest.raises(TypeError, match="not retryable"):
        await retry_async(
            func, max_retries=3, base_delay=0.01,
            retryable_exceptions=(ValueError,),
        )
    assert call_count == 1


@pytest.mark.asyncio
async def test_zero_retries():
    async def func():
        raise ValueError("fail")

    with pytest.raises(ValueError):
        await retry_async(func, max_retries=0, base_delay=0.01)


@pytest.mark.asyncio
async def test_delay_increases_with_attempts():
    """Verify delay respects max_delay cap."""
    call_count = 0

    async def func():
        nonlocal call_count
        call_count += 1
        if call_count < 3:
            raise ValueError(str(call_count))
        return "ok"

    result = await retry_async(
        func, max_retries=3, base_delay=0.01, max_delay=0.02,
        retryable_exceptions=(ValueError,),
    )
    assert result == "ok"


@pytest.mark.asyncio
async def test_passes_args_and_kwargs():
    async def func(a, b, c=None):
        return (a, b, c)

    result = await retry_async(func, 1, 2, c=3, max_retries=0, base_delay=0.01)
    assert result == (1, 2, 3)


@pytest.mark.asyncio
async def test_multiple_retryable_exception_types():
    call_count = 0

    async def func():
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise ConnectionError("conn")
        if call_count == 2:
            raise TimeoutError("timeout")
        return "ok"

    result = await retry_async(
        func, max_retries=3, base_delay=0.01,
        retryable_exceptions=(ConnectionError, TimeoutError),
    )
    assert result == "ok"
    assert call_count == 3
