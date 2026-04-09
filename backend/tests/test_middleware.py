"""Verify SecurityHeadersMiddleware sets the same headers as the legacy
FastAPI middleware: X-Content-Type-Options, X-Frame-Options, Referrer-Policy,
Content-Security-Policy with a per-request nonce, and HSTS on HTTPS."""
import pytest

pytestmark = pytest.mark.django_db


def test_x_content_type_options(client):
    resp = client.get("/api/v1/health")
    assert resp["X-Content-Type-Options"] == "nosniff"


def test_x_frame_options(client):
    resp = client.get("/api/v1/health")
    assert resp["X-Frame-Options"] == "DENY"


def test_referrer_policy(client):
    resp = client.get("/api/v1/health")
    assert resp["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_content_security_policy_present_with_nonce(client):
    resp = client.get("/api/v1/health")
    csp = resp["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "nonce-" in csp


def test_csp_nonce_changes_per_request(client):
    csp1 = client.get("/api/v1/health")["Content-Security-Policy"]
    csp2 = client.get("/api/v1/health")["Content-Security-Policy"]
    nonce1 = csp1.split("nonce-")[1].split("'")[0]
    nonce2 = csp2.split("nonce-")[1].split("'")[0]
    assert nonce1 != nonce2


def test_hsts_only_when_https(client):
    insecure = client.get("/api/v1/health")
    assert "Strict-Transport-Security" not in insecure

    secure = client.get("/api/v1/health", secure=True)
    assert secure["Strict-Transport-Security"].startswith("max-age=")
