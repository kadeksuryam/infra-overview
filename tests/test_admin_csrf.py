"""Tests for admin operations with full auth + CSRF middleware stack.

These tests use the same middleware as the real app (main.py) to verify
that CSRF tokens are correctly generated, included in responses, and
validated on state-changing requests.
"""
import os
import re
import secrets

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from httpx import ASGITransport, AsyncClient

from app.admin.routes import router as admin_router
from app.api.routes import router as api_router
from app.crypto import Crypto
from app.db import Database
from app.web.routes import router as web_router


def _build_app_with_middleware(db: Database, crypto: Crypto, password: str) -> FastAPI:
    """Build a FastAPI app with the same middleware stack as main.py."""
    app = FastAPI()
    app.state.db = db
    app.state.crypto = crypto
    app.state.scheduler = None

    # Mount static files (needed for template rendering)
    app.mount("/static", StaticFiles(directory="app/static"), name="static")

    # Security headers middleware (innermost — registered first)
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        return response

    # Auth middleware (middle — registered second)
    @app.middleware("http")
    async def auth_middleware(request: Request, call_next):
        path = request.url.path
        if not password:
            return await call_next(request)
        if path in ("/login", "/api/v1/health"):
            return await call_next(request)
        if path.startswith("/static/") or path == "/favicon.ico":
            return await call_next(request)
        # Bearer token
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
            if token and secrets.compare_digest(token, password):
                return await call_next(request)
        # Session cookie
        session_cookie = request.cookies.get("session")
        if session_cookie:
            c = getattr(request.app.state, "crypto", None)
            if c and c.verify_session_token(session_cookie):
                d = getattr(request.app.state, "db", None)
                if d:
                    token_hash = c.session_token_hash(session_cookie)
                    if not await d.is_session_revoked(token_hash):
                        return await call_next(request)
                else:
                    return await call_next(request)
        if request.headers.get("HX-Request"):
            return Response(status_code=401, headers={"HX-Redirect": "/login"})
        accept = request.headers.get("accept", "")
        if "text/html" in accept:
            return RedirectResponse(url="/login", status_code=302)
        return JSONResponse({"detail": "Authentication required"}, status_code=401)

    # CSRF middleware (outermost — registered third, runs first)
    @app.middleware("http")
    async def csrf_middleware(request: Request, call_next):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            return await call_next(request)
        if not password:
            return await call_next(request)
        if request.url.path in ("/login", "/logout"):
            return await call_next(request)
        c = getattr(request.app.state, "crypto", None)
        if not c:
            return await call_next(request)
        header_token = request.headers.get("X-CSRF-Token", "")
        if not header_token or not c.verify_csrf_token(header_token):
            new_token = c.generate_csrf_token()
            if request.headers.get("HX-Request"):
                return Response(
                    content='<div class="alert alert-error">Security token expired. Please try again.</div>',
                    status_code=403,
                    media_type="text/html",
                    headers={"X-New-CSRF-Token": new_token},
                )
            return JSONResponse(
                {"detail": "CSRF token missing or invalid"},
                status_code=403,
                headers={"X-New-CSRF-Token": new_token},
            )
        return await call_next(request)

    app.include_router(api_router)
    app.include_router(admin_router)
    app.include_router(web_router)
    return app


def _extract_csrf_token(html: str) -> str:
    """Extract CSRF token from <meta name="csrf-token" content="..."> tag."""
    match = re.search(r'<meta\s+name="csrf-token"\s+content="([^"]*)"', html)
    if match:
        return match.group(1)
    return ""


async def _login(client: AsyncClient, password: str) -> str:
    """Login and return the session cookie value."""
    resp = await client.post("/login", data={"password": password}, follow_redirects=False)
    assert resp.status_code == 302, f"Login failed: {resp.status_code}"
    return resp.cookies["session"]


# --- Fixtures ---

@pytest.fixture
async def full_app(pg_dsn, monkeypatch):
    """App with full middleware, auth enabled."""
    password = "test-password-123"
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", password)

    db = Database(pg_dsn)
    await db.connect()
    crypto = Crypto(key=Fernet.generate_key())

    app = _build_app_with_middleware(db, crypto, password)
    yield app, db, crypto, password

    async with db._pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE customers, collection_runs, admin_providers, admin_customers, "
            "admin_static_hosts, admin_external_services, cached_utilization, "
            "cached_optimizations, server_type_catalog, cached_trends, "
            "revoked_sessions, schema_version CASCADE"
        )
    await db.close()
    monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD")


@pytest.fixture
async def noauth_app(pg_dsn, monkeypatch):
    """App with full middleware, auth DISABLED (no password)."""
    monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD", raising=False)

    db = Database(pg_dsn)
    await db.connect()
    crypto = Crypto(key=Fernet.generate_key())

    app = _build_app_with_middleware(db, crypto, "")
    yield app, db, crypto

    async with db._pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE customers, collection_runs, admin_providers, admin_customers, "
            "admin_static_hosts, admin_external_services, cached_utilization, "
            "cached_optimizations, server_type_catalog, cached_trends, "
            "revoked_sessions, schema_version CASCADE"
        )
    await db.close()


# === Auth-enabled tests ===

@pytest.mark.asyncio
async def test_admin_page_contains_csrf_meta_tag(full_app):
    """The settings page must include a non-empty CSRF token in the meta tag."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get("/admin/settings", cookies={"session": session})
        assert resp.status_code == 200
        token = _extract_csrf_token(resp.text)
        assert token, "CSRF token meta tag is empty!"
        assert crypto.verify_csrf_token(token), "CSRF token in meta tag is not valid"


@pytest.mark.asyncio
async def test_create_customer_with_csrf_token(full_app):
    """POST with valid CSRF token should succeed."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Get CSRF token from admin page
        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)
        assert csrf_token

        # Submit customer form with CSRF header (simulating HTMX behavior)
        resp = await client.post(
            "/admin/customers",
            data={"name": "Test Corp", "slug": "test-corp"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text[:200]}"

    # Verify customer was created
    customers = await db.list_admin_customers()
    assert len(customers) == 1
    assert customers[0]["slug"] == "test-corp"


@pytest.mark.asyncio
async def test_create_customer_without_csrf_token_returns_403(full_app):
    """POST without CSRF token should be rejected with 403."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Submit without X-CSRF-Token header
        resp = await client.post(
            "/admin/customers",
            data={"name": "Test", "slug": "test"},
            headers={"HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403

    # Customer should NOT be created
    customers = await db.list_admin_customers()
    assert len(customers) == 0


@pytest.mark.asyncio
async def test_create_customer_with_invalid_csrf_token_returns_403(full_app):
    """POST with wrong CSRF token should be rejected with 403."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.post(
            "/admin/customers",
            data={"name": "Test", "slug": "test"},
            headers={"X-CSRF-Token": "garbage-token", "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403


@pytest.mark.asyncio
async def test_delete_customer_with_csrf_token(full_app):
    """DELETE with valid CSRF token should succeed."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Create a customer first
        cid = await db.create_admin_customer("To Delete", "to-delete")

        # Get CSRF token
        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)

        # Delete with CSRF header
        resp = await client.delete(
            f"/admin/customers/{cid}",
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200

    customers = await db.list_admin_customers()
    assert len(customers) == 0


@pytest.mark.asyncio
async def test_delete_without_csrf_returns_403(full_app):
    """DELETE without CSRF token should be rejected."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        cid = await db.create_admin_customer("Keep", "keep")

        resp = await client.delete(
            f"/admin/customers/{cid}",
            headers={"HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403

    # Customer should still exist
    customers = await db.list_admin_customers()
    assert len(customers) == 1


@pytest.mark.asyncio
async def test_create_provider_with_csrf_token(full_app):
    """Provider creation works with valid CSRF token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)

        resp = await client.post(
            "/admin/providers",
            data={"type": "hetzner_cloud", "name": "my-project", "token": "fake-token"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200

    providers = await db.list_admin_providers()
    assert len(providers) == 1


@pytest.mark.asyncio
async def test_sync_with_csrf_token(full_app):
    """Sync trigger requires CSRF token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Without CSRF token -> 403
        resp = await client.post(
            "/admin/sync",
            headers={"HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403

        # With CSRF token -> succeeds (scheduler is None, so returns error about scheduler)
        resp2 = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp2.text)

        resp = await client.post(
            "/admin/sync",
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        assert "not available" in resp.text.lower() or "triggered" in resp.text.lower()


@pytest.mark.asyncio
async def test_bearer_auth_bypasses_csrf(full_app):
    """API requests with Bearer auth should skip CSRF check."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # POST /api/v1/refresh with Bearer token (no CSRF needed)
        resp = await client.post(
            "/api/v1/refresh",
            headers={"Authorization": f"Bearer {password}"},
        )
        # Should not be 403 (CSRF is skipped for Bearer auth)
        assert resp.status_code != 403


@pytest.mark.asyncio
async def test_csrf_token_from_form_loads_fresh(full_app):
    """HTMX-loaded forms include a fresh CSRF token in hidden input."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get(
            "/admin/customers/new",
            headers={"HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        # The form should contain a csrf_token hidden input
        assert 'name="csrf_token"' in resp.text
        # Extract the form's CSRF token
        form_match = re.search(r'name="csrf_token"\s+value="([^"]*)"', resp.text)
        assert form_match, "Form doesn't contain csrf_token hidden input"
        form_token = form_match.group(1)
        assert form_token, "Form CSRF token is empty"
        assert crypto.verify_csrf_token(form_token), "Form CSRF token is invalid"


@pytest.mark.asyncio
async def test_full_admin_flow_login_to_crud(full_app):
    """Full flow: login -> get settings -> create customer -> edit -> delete."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Without auth -> redirect to login
        resp = await client.get("/admin/settings", headers={"Accept": "text/html"}, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["location"]

        # 2. Login
        session = await _login(client, password)

        # 3. Load settings and get CSRF token
        resp = await client.get("/admin/settings", cookies={"session": session})
        assert resp.status_code == 200
        csrf_token = _extract_csrf_token(resp.text)
        assert csrf_token

        # 4. Create customer
        resp = await client.post(
            "/admin/customers",
            data={"name": "Acme Corp", "slug": "acme"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        customers = await db.list_admin_customers()
        assert len(customers) == 1

        # 5. Edit customer (update name)
        cid = customers[0]["id"]
        resp = await client.post(
            "/admin/customers",
            data={"id": str(cid), "name": "Acme Industries", "slug": "acme"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        updated = await db.get_admin_customer(cid)
        assert updated["name"] == "Acme Industries"

        # 6. Delete customer
        resp = await client.delete(
            f"/admin/customers/{cid}",
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        assert len(await db.list_admin_customers()) == 0


@pytest.mark.asyncio
async def test_403_error_message_for_htmx(full_app):
    """HTMX 403 response should contain helpful error message and fresh token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.post(
            "/admin/customers",
            data={"name": "Test", "slug": "test"},
            headers={"HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403
        assert "Security token expired" in resp.text
        # Must include a fresh, valid CSRF token for auto-recovery
        new_token = resp.headers.get("X-New-CSRF-Token")
        assert new_token, "403 response must include X-New-CSRF-Token header"
        assert crypto.verify_csrf_token(new_token), "Fresh CSRF token must be valid"


@pytest.mark.asyncio
async def test_403_json_for_non_htmx(full_app):
    """Non-HTMX 403 response should be JSON with fresh token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.post(
            "/admin/customers",
            data={"name": "Test", "slug": "test"},
            cookies={"session": session},
        )
        assert resp.status_code == 403
        assert resp.json()["detail"] == "CSRF token missing or invalid"
        new_token = resp.headers.get("X-New-CSRF-Token")
        assert new_token, "JSON 403 must also include X-New-CSRF-Token"
        assert crypto.verify_csrf_token(new_token)


# === No-auth tests (CSRF should be disabled) ===

@pytest.mark.asyncio
async def test_noauth_admin_works_without_csrf(noauth_app):
    """With auth disabled, admin operations work without CSRF tokens."""
    app, db, crypto = noauth_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Should work without any auth or CSRF
        resp = await client.post(
            "/admin/customers",
            data={"name": "Test", "slug": "test"},
        )
        assert resp.status_code == 200

    customers = await db.list_admin_customers()
    assert len(customers) == 1


@pytest.mark.asyncio
async def test_noauth_settings_page_renders(noauth_app):
    """Settings page renders without auth."""
    app, db, crypto = noauth_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/admin/settings")
        assert resp.status_code == 200
        assert "Settings" in resp.text


@pytest.mark.asyncio
async def test_noauth_delete_works_without_csrf(noauth_app):
    """With auth disabled, delete works without CSRF."""
    app, db, crypto = noauth_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        cid = await db.create_admin_customer("Del", "del")

        resp = await client.delete(f"/admin/customers/{cid}")
        assert resp.status_code == 200
        assert len(await db.list_admin_customers()) == 0


# === Edge cases ===

@pytest.mark.asyncio
async def test_csrf_token_reusable_within_session(full_app):
    """A CSRF token should be valid for multiple requests within its TTL."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)

        # First request
        resp = await client.post(
            "/admin/customers",
            data={"name": "First", "slug": "first"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200

        # Second request with same token
        resp = await client.post(
            "/admin/customers",
            data={"name": "Second", "slug": "second"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200

    customers = await db.list_admin_customers()
    assert len(customers) == 2


@pytest.mark.asyncio
async def test_expired_session_redirects_to_login(full_app):
    """With an invalid session, browser requests redirect to login."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/admin/settings",
            headers={"Accept": "text/html"},
            cookies={"session": "invalid-session-token"},
            follow_redirects=False,
        )
        assert resp.status_code == 302
        assert "/login" in resp.headers["location"]


@pytest.mark.asyncio
async def test_expired_session_htmx_returns_401_with_redirect(full_app):
    """With an invalid session, HTMX requests get 401 with HX-Redirect."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/admin/settings",
            headers={"HX-Request": "true"},
            cookies={"session": "invalid-session-token"},
        )
        assert resp.status_code == 401
        assert resp.headers.get("HX-Redirect") == "/login"


@pytest.mark.asyncio
async def test_static_host_crud_with_csrf(full_app):
    """Static host CRUD requires CSRF token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)

        # Create
        resp = await client.post(
            "/admin/static-hosts",
            data={"hostname": "pve-1", "project": "infra", "environment": "prod",
                  "provider": "proxmox", "ip": "10.0.0.1"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        hosts = await db.list_admin_static_hosts()
        assert len(hosts) == 1

        # Delete
        resp = await client.delete(
            f"/admin/static-hosts/{hosts[0]['id']}",
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        assert len(await db.list_admin_static_hosts()) == 0


@pytest.mark.asyncio
async def test_external_service_crud_with_csrf(full_app):
    """External service CRUD requires CSRF token."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        resp = await client.get("/admin/settings", cookies={"session": session})
        csrf_token = _extract_csrf_token(resp.text)

        # Create
        resp = await client.post(
            "/admin/external-services",
            data={"project": "web", "platform": "cloudflare", "name": "example.com",
                  "cost_monthly_eur": "0"},
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        services = await db.list_admin_external_services()
        assert len(services) == 1

        # Delete
        resp = await client.delete(
            f"/admin/external-services/{services[0]['id']}",
            headers={"X-CSRF-Token": csrf_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200
        assert len(await db.list_admin_external_services()) == 0


@pytest.mark.asyncio
async def test_csrf_recovery_flow(full_app):
    """Simulate the browser auto-recovery: fail with bad token, get fresh one, retry succeeds."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Step 1: Submit with invalid/expired CSRF token
        resp = await client.post(
            "/admin/customers",
            data={"name": "Recovery Test", "slug": "recovery"},
            headers={"X-CSRF-Token": "expired-token", "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 403
        # Server should include a fresh token
        new_token = resp.headers.get("X-New-CSRF-Token")
        assert new_token
        assert crypto.verify_csrf_token(new_token)

        # Step 2: Retry with the fresh token from the 403 response
        resp = await client.post(
            "/admin/customers",
            data={"name": "Recovery Test", "slug": "recovery"},
            headers={"X-CSRF-Token": new_token, "HX-Request": "true"},
            cookies={"session": session},
        )
        assert resp.status_code == 200

    # Customer was created
    customers = await db.list_admin_customers()
    assert len(customers) == 1
    assert customers[0]["slug"] == "recovery"


@pytest.mark.asyncio
async def test_csrf_recovery_flow_json(full_app):
    """Non-HTMX (JSON) clients can also recover from CSRF failure."""
    app, db, crypto, password = full_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        session = await _login(client, password)

        # Fail with no token
        resp = await client.post(
            "/admin/customers",
            data={"name": "JSON Recovery", "slug": "json-recovery"},
            cookies={"session": session},
        )
        assert resp.status_code == 403
        new_token = resp.headers.get("X-New-CSRF-Token")
        assert new_token

        # Retry with fresh token
        resp = await client.post(
            "/admin/customers",
            data={"name": "JSON Recovery", "slug": "json-recovery"},
            headers={"X-CSRF-Token": new_token},
            cookies={"session": session},
        )
        assert resp.status_code == 200
    customers = await db.list_admin_customers()
    assert len(customers) == 1
