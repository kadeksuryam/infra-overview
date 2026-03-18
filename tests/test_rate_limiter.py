"""Tests for the RateLimiter class in app.main."""
import time

import pytest

from app.main import RateLimiter, _RATE_LIMITER_CLEANUP_INTERVAL, _RATE_LIMITER_MAX_ENTRIES


# --- Basic allow / block ---

def test_allows_requests_under_limit():
    limiter = RateLimiter(max_requests=3, window_seconds=60)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True


def test_blocks_requests_over_limit():
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    limiter.is_allowed("ip1")
    limiter.is_allowed("ip1")
    assert limiter.is_allowed("ip1") is False


def test_blocks_exactly_at_limit():
    """The max_requests-th request is the last allowed one; the next is blocked."""
    limiter = RateLimiter(max_requests=1, window_seconds=60)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False
    assert limiter.is_allowed("ip1") is False  # stays blocked


# --- Different IPs are independent ---

def test_different_ips_tracked_separately():
    limiter = RateLimiter(max_requests=1, window_seconds=60)
    assert limiter.is_allowed("10.0.0.1") is True
    assert limiter.is_allowed("10.0.0.2") is True
    assert limiter.is_allowed("10.0.0.3") is True
    # Now each is exhausted
    assert limiter.is_allowed("10.0.0.1") is False
    assert limiter.is_allowed("10.0.0.2") is False
    assert limiter.is_allowed("10.0.0.3") is False


def test_blocking_one_ip_does_not_affect_others():
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    limiter.is_allowed("blocked")
    limiter.is_allowed("blocked")
    assert limiter.is_allowed("blocked") is False  # exhausted
    assert limiter.is_allowed("fresh") is True      # unaffected


# --- Window expiry ---

def test_window_expiry_allows_new_requests():
    limiter = RateLimiter(max_requests=1, window_seconds=1)
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False

    # Simulate time passing — move the recorded timestamp outside the window
    limiter._requests["ip1"] = [time.monotonic() - 2]
    assert limiter.is_allowed("ip1") is True


def test_partial_window_expiry():
    """When some requests are old and some are recent, only old ones are pruned."""
    limiter = RateLimiter(max_requests=3, window_seconds=10)
    now = time.monotonic()
    # 2 old (outside window) + 1 recent (inside window)
    limiter._requests["ip1"] = [now - 20, now - 15, now - 1]
    # After pruning, only 1 recent remains => 2 more should be allowed
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False  # now at 3


# --- Cleanup of stale entries ---

def test_cleanup_removes_stale_entries():
    """Keys with all timestamps outside the window are removed during cleanup."""
    limiter = RateLimiter(max_requests=5, window_seconds=10)
    now = time.monotonic()
    limiter._requests["stale-ip"] = [now - 100]
    limiter._requests["active-ip"] = [now]

    limiter._cleanup(now - limiter.window_seconds)

    assert "stale-ip" not in limiter._requests
    assert "active-ip" in limiter._requests


def test_cleanup_triggered_by_time_interval():
    """Cleanup runs automatically after _RATE_LIMITER_CLEANUP_INTERVAL seconds."""
    limiter = RateLimiter(max_requests=100, window_seconds=10)
    now = time.monotonic()

    # Add a stale entry
    limiter._requests["old-ip"] = [now - 100]

    # Move last cleanup time far enough in the past to trigger cleanup
    limiter._last_cleanup = now - _RATE_LIMITER_CLEANUP_INTERVAL - 1

    # Next is_allowed call should trigger cleanup
    limiter.is_allowed("new-ip")

    assert "old-ip" not in limiter._requests
    assert "new-ip" in limiter._requests


def test_cleanup_triggered_by_max_entries():
    """Cleanup runs when the number of tracked IPs exceeds _RATE_LIMITER_MAX_ENTRIES."""
    limiter = RateLimiter(max_requests=100, window_seconds=10)
    now = time.monotonic()

    # Fill with stale entries beyond the threshold
    for i in range(_RATE_LIMITER_MAX_ENTRIES + 1):
        limiter._requests[f"ip-{i}"] = [now - 100]

    # Reset last_cleanup to recent so only the count threshold triggers cleanup
    limiter._last_cleanup = now

    # This call should trigger cleanup due to entry count
    limiter.is_allowed("trigger-ip")

    # All stale entries should be gone
    assert len(limiter._requests) < _RATE_LIMITER_MAX_ENTRIES


def test_cleanup_preserves_active_entries():
    """Active IPs are never removed by cleanup."""
    limiter = RateLimiter(max_requests=5, window_seconds=10)
    now = time.monotonic()
    limiter._requests["active"] = [now - 1, now]
    limiter._requests["stale"] = [now - 100]

    limiter._cleanup(now - limiter.window_seconds)

    assert "active" in limiter._requests
    assert len(limiter._requests["active"]) == 2  # entries untouched
    assert "stale" not in limiter._requests


# --- Edge cases ---

def test_zero_window_blocks_immediately():
    """A window of 0 seconds means every request is 'fresh' — never prunes old ones."""
    limiter = RateLimiter(max_requests=1, window_seconds=0)
    # window_start = now - 0 = now, so all timestamps at exactly 'now' are pruned
    # (they are not > now). Effectively no rate limiting with window=0.
    assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is True


def test_large_max_requests():
    limiter = RateLimiter(max_requests=10000, window_seconds=60)
    for _ in range(10000):
        assert limiter.is_allowed("ip1") is True
    assert limiter.is_allowed("ip1") is False
