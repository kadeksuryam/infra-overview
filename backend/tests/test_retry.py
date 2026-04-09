"""Sync port of legacy tests/test_retry.py — verifies retry_sync semantics."""
import pytest

from core.retry import retry_sync


def test_no_retry_on_success():
    calls = {"n": 0}

    def func():
        calls["n"] += 1
        return "ok"

    assert retry_sync(func, max_retries=3, base_delay=0.01) == "ok"
    assert calls["n"] == 1


def test_retries_on_failure_then_succeeds():
    calls = {"n": 0}

    def func():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ValueError("fail")
        return "ok"

    result = retry_sync(
        func, max_retries=3, base_delay=0.01, retryable_exceptions=(ValueError,)
    )
    assert result == "ok"
    assert calls["n"] == 3


def test_raises_after_max_retries():
    calls = {"n": 0}

    def func():
        calls["n"] += 1
        raise ValueError("always fails")

    with pytest.raises(ValueError, match="always fails"):
        retry_sync(
            func, max_retries=2, base_delay=0.01, retryable_exceptions=(ValueError,)
        )
    assert calls["n"] == 3  # initial + 2 retries


def test_no_retry_on_non_retryable_exception():
    calls = {"n": 0}

    def func():
        calls["n"] += 1
        raise TypeError("not retryable")

    with pytest.raises(TypeError):
        retry_sync(
            func, max_retries=3, base_delay=0.01, retryable_exceptions=(ValueError,)
        )
    assert calls["n"] == 1


def test_zero_retries():
    def func():
        raise ValueError("fail")

    with pytest.raises(ValueError):
        retry_sync(func, max_retries=0, base_delay=0.01)


def test_passes_args_and_kwargs():
    def func(a, b, c=None):
        return (a, b, c)

    assert retry_sync(func, 1, 2, c=3, max_retries=0, base_delay=0.01) == (1, 2, 3)


def test_multiple_retryable_exception_types():
    calls = {"n": 0}

    def func():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("conn")
        if calls["n"] == 2:
            raise TimeoutError("timeout")
        return "ok"

    assert (
        retry_sync(
            func,
            max_retries=3,
            base_delay=0.01,
            retryable_exceptions=(ConnectionError, TimeoutError),
        )
        == "ok"
    )
    assert calls["n"] == 3
