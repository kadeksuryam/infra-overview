"""CSRF behaviour tests — verifies Django session auth requires CSRF on
mutating requests, while bearer auth bypasses it. Mirrors the legacy
test_admin_csrf.py contract.
"""
import json

import pytest
from django.core.cache import cache

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def auth_password(monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "test-pw")
    yield


@pytest.fixture(autouse=True)
def clear_throttle_cache():
    """Login throttles share Django's local-memory cache between tests —
    clear before/after so unrelated test runs don't poison this one."""
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def disable_background_sync(monkeypatch):
    monkeypatch.setattr("admin_panel.views._trigger_background_sync", lambda: None)


# ---------------------------------------------------------------------------
# Bearer auth bypasses CSRF
# ---------------------------------------------------------------------------

def test_bearer_auth_bypasses_csrf_on_mutating_admin_endpoint(client):
    """A POST with Bearer auth and no CSRF token should succeed.
    Legacy: csrf_middleware skipped Bearer-only requests."""
    resp = client.post(
        "/api/v1/admin/customers",
        data=json.dumps({"name": "Acme", "slug": "acme"}),
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer test-pw",
    )
    assert resp.status_code == 201


# ---------------------------------------------------------------------------
# Session auth requires CSRF
# ---------------------------------------------------------------------------

def test_session_auth_requires_csrf_on_mutating_admin_endpoint(client):
    """A POST with session cookie but missing CSRF token should be rejected.
    Use Django's `enforce_csrf_checks=True` client to opt in."""
    from django.test import Client

    enforced = Client(enforce_csrf_checks=True)
    # Log in to establish a session cookie
    login_resp = enforced.post(
        "/login",
        data=json.dumps({"password": "test-pw"}),
        content_type="application/json",
    )
    assert login_resp.status_code == 200

    # POST without X-CSRFToken header → CSRF middleware rejects
    resp = enforced.post(
        "/api/v1/admin/customers",
        data=json.dumps({"name": "Acme", "slug": "acme"}),
        content_type="application/json",
    )
    assert resp.status_code == 403


def test_session_auth_with_csrf_token_succeeds(client):
    """Same flow but with the csrftoken echoed in X-CSRFToken should succeed."""
    from django.test import Client

    enforced = Client(enforce_csrf_checks=True)
    login_resp = enforced.post(
        "/login",
        data=json.dumps({"password": "test-pw"}),
        content_type="application/json",
    )
    assert login_resp.status_code == 200
    csrf = enforced.cookies["csrftoken"].value

    resp = enforced.post(
        "/api/v1/admin/customers",
        data=json.dumps({"name": "Acme", "slug": "acme"}),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=csrf,
    )
    assert resp.status_code == 201


# ---------------------------------------------------------------------------
# CSRF cookie bootstrap
# ---------------------------------------------------------------------------

def test_csrf_endpoint_sets_cookie_and_returns_token(client):
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    body = resp.json()
    assert "csrfToken" in body
    assert "csrftoken" in resp.cookies


def test_login_endpoint_does_not_require_csrf(client):
    """Login bootstraps the CSRF cookie — it must work without one in hand."""
    from django.test import Client

    enforced = Client(enforce_csrf_checks=True)
    resp = enforced.post(
        "/login",
        data=json.dumps({"password": "test-pw"}),
        content_type="application/json",
    )
    assert resp.status_code == 200


def test_bad_bearer_falls_through_to_session_auth(client):
    """Legacy fall-through: a request with a wrong Authorization header AND
    a valid session cookie is still allowed in. BearerTokenAuthentication
    must return None on a wrong token (not raise) so SessionAuthentication
    runs next."""
    # Establish a session via /login (sets sessionid + csrftoken cookies on `client`)
    login_resp = client.post(
        "/login",
        data=json.dumps({"password": "test-pw"}),
        content_type="application/json",
    )
    assert login_resp.status_code == 200

    # Hit a protected endpoint with a deliberately wrong bearer header.
    resp = client.get(
        "/api/v1/customers",
        HTTP_AUTHORIZATION="Bearer this-is-the-wrong-token",
    )
    assert resp.status_code == 200
