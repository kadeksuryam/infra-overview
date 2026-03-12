"""Tests for rate limiting in app.main."""
import time
from unittest.mock import patch

import pytest

from app.main import RateLimiter


def test_allows_under_limit():
    limiter = RateLimiter(max_requests=3, window_seconds=60)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True


def test_blocks_over_limit():
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False


def test_separate_keys_independent():
    limiter = RateLimiter(max_requests=1, window_seconds=60)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip2") is True
    assert limiter.is_allowed("ip1") is False
    assert limiter.is_allowed("ip2") is False


def test_window_expiry():
    limiter = RateLimiter(max_requests=1, window_seconds=1)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False

    # Simulate time passing by manipulating internal state
    limiter._requests["ip1"] = [time.monotonic() - 2]
    assert limiter.is_allowed("ip1") is True


def test_prunes_old_entries():
    limiter = RateLimiter(max_requests=5, window_seconds=1)
    # Fill up with old timestamps
    limiter._requests["ip1"] = [time.monotonic() - 10] * 5
    # Should prune and allow
    assert limiter.is_allowed("ip1") is True
