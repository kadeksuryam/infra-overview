"""Verify per-scope rate limiting matches the legacy ADMIN_RATE_LIMIT,
LOGIN_RATE_LIMIT, and API_RATE_LIMIT envs.

The throttles use Django's local-memory cache, so each test must clear it
to avoid leakage between cases.
"""
import json

import pytest
from django.core.cache import cache

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def auth_password(monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "test-pw")
    yield


# ---------------------------------------------------------------------------
# Login throttle
# ---------------------------------------------------------------------------


def test_login_throttle_after_5_failures(client):
    """LoginRateThrottle defaults to 5/min. The 6th attempt is rate-limited."""
    body = json.dumps({"password": "wrong"})

    for _ in range(5):
        resp = client.post("/login", data=body, content_type="application/json")
        assert resp.status_code == 401  # rejected, not throttled

    resp = client.post("/login", data=body, content_type="application/json")
    assert resp.status_code == 429


def test_login_throttle_separate_clients(client, settings):
    """Different REMOTE_ADDRs should have independent buckets."""
    body = json.dumps({"password": "wrong"})

    for _ in range(5):
        client.post(
            "/login", data=body, content_type="application/json", REMOTE_ADDR="1.1.1.1"
        )
    # Different IP — fresh bucket
    resp = client.post(
        "/login", data=body, content_type="application/json", REMOTE_ADDR="2.2.2.2"
    )
    assert resp.status_code == 401  # not 429


# ---------------------------------------------------------------------------
# Admin throttle (default 30/min — well above what we'd hit in tests; we
# verify the throttle class is wired by overriding the rate to 2/min)
# ---------------------------------------------------------------------------


def test_admin_throttle_class_is_applied(client, monkeypatch):
    """DRF caches THROTTLE_RATES on the class at import time, so we override
    it directly to verify the throttle is wired (without spamming 30 requests)."""
    from core.throttling import AdminRateThrottle

    # Override the class-level rate; tear-down via monkeypatch undoes it.
    monkeypatch.setattr(
        AdminRateThrottle, "THROTTLE_RATES", {"admin": "2/min"}, raising=False
    )
    headers = {"HTTP_AUTHORIZATION": "Bearer test-pw"}

    assert client.get("/api/v1/admin/customers", **headers).status_code == 200
    assert client.get("/api/v1/admin/customers", **headers).status_code == 200
    assert client.get("/api/v1/admin/customers", **headers).status_code == 429
