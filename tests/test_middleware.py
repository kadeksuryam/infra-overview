"""Tests for middleware in app.main: security headers, auth, CSRF."""
import os
from unittest.mock import AsyncMock, patch

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from app.crypto import Crypto
from app.db import Database


def _create_full_app(db: Database, crypto: Crypto | None = None):
    """Import the real app and override its state — reuses the full middleware stack."""
    # We import the module-level `app` from main so all middlewares are registered.
    # However, the `app` object mounts StaticFiles which requires the directory to
    # exist, and uses lifespan which starts a scheduler.  Instead we build a fresh
    # FastAPI with the same middleware and routes.
    from app.api.routes import router as api_router
    from app.web.routes import router as web_router
    from app.admin.routes import router as admin_router
    from app.main import security_headers_middleware, auth_middleware, csrf_middleware

    app = FastAPI()

    # Register the three middlewares in the same order as the real app
    # FastAPI applies them in reverse registration order, so register in the
    # same order as main.py: security_headers, auth, csrf
    app.middleware("http")(csrf_middleware)
    app.middleware("http")(auth_middleware)
    app.middleware("http")(security_headers_middleware)

    app.state.db = db
    if crypto:
        app.state.crypto = crypto
    app.state.scheduler = None

    app.include_router(api_router)
    app.include_router(admin_router)
    app.include_router(web_router)

    return app


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


# =====================================================================
# Security Headers
# =====================================================================

class TestSecurityHeaders:
    """Verify that security headers are set on every response."""

    @pytest.mark.asyncio
    async def test_x_content_type_options(self, db):
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"

    @pytest.mark.asyncio
    async def test_x_frame_options(self, db):
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            assert resp.headers.get("X-Frame-Options") == "DENY"

    @pytest.mark.asyncio
    async def test_referrer_policy(self, db):
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    @pytest.mark.asyncio
    async def test_csp_header_present(self, db):
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            csp = resp.headers.get("Content-Security-Policy", "")
            assert "default-src 'self'" in csp
            assert "script-src" in csp
            assert "nonce-" in csp
            assert "frame-ancestors 'none'" in csp

    @pytest.mark.asyncio
    async def test_csp_nonce_unique_per_request(self, db):
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            csp1 = (await client.get("/api/v1/health")).headers["Content-Security-Policy"]
            csp2 = (await client.get("/api/v1/health")).headers["Content-Security-Policy"]
            # Extract nonce values
            import re
            nonces = re.findall(r"nonce-([^']+)", csp1 + " " + csp2)
            assert len(nonces) >= 2
            assert nonces[0] != nonces[1]

    @pytest.mark.asyncio
    async def test_hsts_not_set_on_http(self, db):
        """HSTS should only be set for HTTPS requests."""
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            # AsyncClient uses http by default
            assert "Strict-Transport-Security" not in resp.headers

    @pytest.mark.asyncio
    async def test_hsts_set_on_https(self, db):
        """HSTS should be set for HTTPS requests."""
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="https://testserver") as client:
            resp = await client.get("/api/v1/health")
            hsts = resp.headers.get("Strict-Transport-Security", "")
            assert "max-age=31536000" in hsts
            assert "includeSubDomains" in hsts


# =====================================================================
# Auth Middleware
# =====================================================================

class TestAuthMiddleware:
    """Verify auth middleware allows public paths and blocks protected ones."""

    @pytest.mark.asyncio
    async def test_no_auth_configured_allows_all(self, db, monkeypatch):
        """When OVERVIEW_AUTH_PASSWORD is not set, all requests are allowed."""
        monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD", raising=False)
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/customers")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_public_path_login_allowed(self, db, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret123")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/login")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_public_path_health_allowed(self, db, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret123")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/health")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_protected_path_blocked_without_auth(self, db, monkeypatch):
        """API endpoints return 401 JSON when auth is required but not provided."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret123")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/customers")
            assert resp.status_code == 401
            assert "Authentication required" in resp.json()["detail"]

    @pytest.mark.asyncio
    async def test_bearer_auth_valid(self, db, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "my-password")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer my-password"})
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_bearer_auth_invalid(self, db, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "correct")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer wrong"})
            assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_session_cookie_valid(self, db, crypto, monkeypatch):
        """A valid session cookie should pass the auth middleware for web routes."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session_token = crypto.create_session_token()
            client.cookies.set("session", session_token)
            # Use a web route (not API route, which has its own Depends(require_auth))
            resp = await client.get("/")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_session_cookie_invalid(self, db, crypto, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            client.cookies.set("session", "garbage-token")
            resp = await client.get("/")
            # Invalid session -> middleware redirects to login
            assert resp.status_code in (401, 302)

    @pytest.mark.asyncio
    async def test_revoked_session_rejected(self, db, crypto, monkeypatch):
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        session_token = crypto.create_session_token()
        token_hash = crypto.session_token_hash(session_token)
        await db.revoke_session(token_hash)

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            client.cookies.set("session", session_token)
            resp = await client.get("/")
            # Revoked session -> middleware redirects to login
            assert resp.status_code in (401, 302)

    @pytest.mark.asyncio
    async def test_htmx_request_gets_redirect_header(self, db, monkeypatch):
        """HTMX requests get a 401 with HX-Redirect header instead of redirect."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/", headers={"HX-Request": "true"})
            assert resp.status_code == 401
            assert resp.headers.get("HX-Redirect") == "/login"

    @pytest.mark.asyncio
    async def test_browser_request_redirects_to_login(self, db, monkeypatch):
        """Browser requests get a 302 redirect to /login."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False) as client:
            resp = await client.get("/", headers={"Accept": "text/html"})
            assert resp.status_code == 302
            assert "/login" in resp.headers["location"]

    @pytest.mark.asyncio
    async def test_static_assets_bypass_auth(self, db, monkeypatch):
        """Static assets should not require authentication."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db)

        # Add a minimal static files handler for testing
        from fastapi.staticfiles import StaticFiles
        import tempfile, pathlib
        with tempfile.TemporaryDirectory() as td:
            (pathlib.Path(td) / "test.css").write_text("body{}")
            app.mount("/static", StaticFiles(directory=td), name="static")
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                resp = await client.get("/static/test.css")
                # Should serve the file without 401
                assert resp.status_code == 200


# =====================================================================
# CSRF Middleware
# =====================================================================

class TestCSRFMiddleware:
    """Verify CSRF validation on state-changing requests."""

    @pytest.mark.asyncio
    async def test_get_requests_skip_csrf(self, db, crypto, monkeypatch):
        """GET requests should never be blocked by CSRF."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            resp = await client.get("/api/v1/health")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_post_without_csrf_token_blocked(self, db, crypto, monkeypatch):
        """POST to a protected path without a CSRF token returns 403."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            # POST to admin endpoint (not login/logout) without CSRF
            resp = await client.post("/admin/customers", data={"name": "X", "slug": "x"})
            assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_post_with_valid_csrf_token_allowed(self, db, crypto, monkeypatch):
        """POST with a valid X-CSRF-Token header should proceed."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            csrf = crypto.generate_csrf_token()
            resp = await client.post(
                "/admin/customers",
                data={"name": "Test", "slug": "test"},
                headers={"X-CSRF-Token": csrf},
            )
            # Should pass CSRF check (200 from the route handler)
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_post_with_invalid_csrf_token_blocked(self, db, crypto, monkeypatch):
        """POST with an invalid CSRF token returns 403."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            resp = await client.post(
                "/admin/customers",
                data={"name": "X", "slug": "x"},
                headers={"X-CSRF-Token": "bogus-token"},
            )
            assert resp.status_code == 403

    @pytest.mark.asyncio
    async def test_csrf_skipped_for_bearer_auth(self, db, crypto, monkeypatch):
        """POST with Bearer auth should bypass CSRF validation."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/refresh",
                headers={"Authorization": "Bearer secret"},
            )
            # Should pass CSRF (may be 503 because no scheduler, but not 403)
            assert resp.status_code != 403

    @pytest.mark.asyncio
    async def test_csrf_skipped_when_no_auth_configured(self, db, crypto, monkeypatch):
        """When OVERVIEW_AUTH_PASSWORD is not set, CSRF is not enforced."""
        monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD", raising=False)
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/admin/customers", data={"name": "Test", "slug": "test"})
            # Should not be 403 (CSRF not enforced)
            assert resp.status_code != 403

    @pytest.mark.asyncio
    async def test_csrf_skipped_for_login_path(self, db, crypto, monkeypatch):
        """POST /login should bypass CSRF validation."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post("/login", data={"password": "wrong"})
            # Should not be 403 (login is exempt from CSRF)
            assert resp.status_code != 403

    @pytest.mark.asyncio
    async def test_csrf_skipped_for_logout_path(self, db, crypto, monkeypatch):
        """POST /logout should bypass CSRF validation."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", follow_redirects=False) as client:
            resp = await client.post("/logout")
            # Should not be 403 (logout is exempt from CSRF)
            assert resp.status_code != 403

    @pytest.mark.asyncio
    async def test_csrf_htmx_error_returns_html(self, db, crypto, monkeypatch):
        """HTMX POST without CSRF token returns HTML error, not JSON."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            resp = await client.post(
                "/admin/customers",
                data={"name": "X", "slug": "x"},
                headers={"HX-Request": "true"},
            )
            assert resp.status_code == 403
            assert "expired" in resp.text.lower()

    @pytest.mark.asyncio
    async def test_csrf_non_htmx_error_returns_json(self, db, crypto, monkeypatch):
        """Non-HTMX POST without CSRF token returns JSON error."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        app = _create_full_app(db, crypto)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            session = crypto.create_session_token()
            client.cookies.set("session", session)
            resp = await client.post(
                "/admin/customers",
                data={"name": "X", "slug": "x"},
            )
            assert resp.status_code == 403
            assert resp.json()["detail"] == "CSRF token missing or invalid"


# =====================================================================
# Rate Limiting Integration
# =====================================================================

class TestRateLimitingIntegration:
    """Verify rate limiting is applied via the middleware."""

    @pytest.mark.asyncio
    async def test_login_rate_limit(self, db, monkeypatch):
        """POST /login is rate-limited."""
        monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
        monkeypatch.setenv("LOGIN_RATE_LIMIT", "2")
        monkeypatch.setenv("LOGIN_RATE_WINDOW", "60")

        # We need to reimport to pick up the new env vars for the rate limiter.
        # Instead, we directly manipulate the module-level limiter.
        import app.main as main_mod
        original_limiter = main_mod._login_limiter
        main_mod._login_limiter = main_mod.RateLimiter(max_requests=2, window_seconds=60)
        try:
            app = _create_full_app(db)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                await client.post("/login", data={"password": "wrong"})
                await client.post("/login", data={"password": "wrong"})
                resp = await client.post("/login", data={"password": "wrong"})
                assert resp.status_code == 429
                assert "Too many login attempts" in resp.json()["detail"]
        finally:
            main_mod._login_limiter = original_limiter

    @pytest.mark.asyncio
    async def test_api_rate_limit(self, db, monkeypatch):
        """API endpoints are rate-limited."""
        monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD", raising=False)

        import app.main as main_mod
        original_limiter = main_mod._api_limiter
        main_mod._api_limiter = main_mod.RateLimiter(max_requests=2, window_seconds=60)
        try:
            app = _create_full_app(db)
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                await client.get("/api/v1/health")
                await client.get("/api/v1/health")
                resp = await client.get("/api/v1/health")
                assert resp.status_code == 429
                assert "Rate limit exceeded" in resp.json()["detail"]
        finally:
            main_mod._api_limiter = original_limiter
