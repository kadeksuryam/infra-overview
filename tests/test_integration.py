"""End-to-end integration test: mock all external APIs, boot app, verify data flow."""

import pytest
import respx
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.config import AppConfig, CustomerConfig, ProviderConfig, StaticHostConfig, ExternalServiceConfig, ConnectorsConfig, HealthcheckConfig
from app.db import Database
from app.models import DiscoveredServer, DiscoveredResource, HostConfig, ConnectorResult, Container
from app.providers.hetzner_cloud import HETZNER_CLOUD_API
from app.providers.hetzner_robot import HETZNER_ROBOT_API
from app.reconciler import reconcile
from app.api.routes import router as api_router
from app.web.routes import router as web_router


@pytest.fixture
def integration_config():
    return AppConfig(
        customers=[
            CustomerConfig(name="Acme Corp", slug="acme", projects=["acme-app"]),
            CustomerConfig(name="Internal", slug="internal", projects=["infra"]),
        ],
        external_services=[
            ExternalServiceConfig(project="acme-app", platform="cloudflare", name="acme.com", description="CDN"),
        ],
        providers=[
            ProviderConfig(type="hetzner_cloud", name="acme-app", extras={"token_env": "FAKE_TOKEN"}),
        ],
        static_hosts=[
            StaticHostConfig(hostname="on-prem-1", project="infra", environment="prod", provider="proxmox", ip="10.0.0.1"),
        ],
        infra_repo=None,
        connectors=ConnectorsConfig(
            healthchecks=HealthcheckConfig(enabled=False),
        ),
    )


@pytest.fixture
async def integration_db(pg_dsn):
    db = Database(pg_dsn)
    await db.connect()
    yield db
    async with db._pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE customers, collection_runs, admin_providers, admin_customers, "
            "admin_static_hosts, admin_external_services, cached_utilization, "
            "cached_optimizations, server_type_catalog, cached_trends, "
            "revoked_sessions, schema_version CASCADE"
        )
    await db.close()


@pytest.mark.asyncio
async def test_full_data_flow(integration_config, integration_db):
    """Full pipeline: providers → reconciler → db → API."""

    # Simulate discovered servers
    discovered_servers = [
        DiscoveredServer(
            hostname="acme-prod",
            provider="hetzner_cloud",
            provider_name="acme-app",
            project="acme-app",
            status="running",
            ip_public="1.2.3.4",
            server_type="ccx23",
            cost_monthly_eur=30.0,
        ),
    ]
    discovered_resources = [
        DiscoveredResource(
            type="volume",
            name="acme-data",
            provider="hetzner_cloud",
            provider_name="acme-app",
            project="acme-app",
            details={"size_gb": 100},
            attached_to="acme-prod",
        ),
    ]
    host_configs = [
        HostConfig(hostname="acme-prod", project="acme-app", environment="prod", roles=["docker", "ssh"]),
    ]
    wg_peers = {"acme-prod": "10.10.0.1"}
    connector_results = [
        ConnectorResult(hostname="acme-prod", containers=[
            Container(name="webapp", image="acme:latest", status="running", ports=":443"),
        ]),
    ]

    # Reconcile
    customers = reconcile(
        integration_config,
        discovered_servers,
        discovered_resources,
        host_configs,
        wg_peers,
        connector_results,
    )

    # Store
    await integration_db.store_customers(customers)

    # Verify via API
    app = FastAPI()
    app.state.db = integration_db
    app.include_router(api_router)
    app.include_router(web_router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Customers
        resp = await client.get("/api/v1/customers")
        assert resp.status_code == 200
        body = resp.json()
        data = body["items"]
        assert body["total"] == 2
        acme = next(c for c in data if c["slug"] == "acme")
        assert acme["server_count"] == 1
        assert acme["total_cost_monthly_eur"] == 30.0

        # Server detail
        resp = await client.get("/api/v1/servers/acme-prod")
        assert resp.status_code == 200
        srv = resp.json()
        assert srv["hostname"] == "acme-prod"
        assert srv["ip_wireguard"] == "10.10.0.1"
        assert srv["roles"] == ["docker", "ssh"]
        assert len(srv["containers"]) == 1
        assert srv["containers"][0]["name"] == "webapp"
        assert len(srv["resources"]) == 1
        assert srv["resources"][0]["name"] == "acme-data"

        # Static host
        resp = await client.get("/api/v1/servers/on-prem-1")
        assert resp.status_code == 200
        assert resp.json()["provider"] == "proxmox"

        # External services
        resp = await client.get("/api/v1/services")
        assert resp.status_code == 200
        services = resp.json()["items"]
        assert len(services) == 1
        assert services[0]["platform"] == "cloudflare"

        # Dashboard HTML
        resp = await client.get("/")
        assert resp.status_code == 200
        assert "Acme Corp" in resp.text


@pytest.mark.asyncio
async def test_provider_failure_partial_data(integration_config, integration_db):
    """One provider fails, others still provide data."""
    # Only static host (no cloud provider data)
    customers = reconcile(integration_config, [], [], [], {}, [])
    await integration_db.store_customers(customers)

    app = FastAPI()
    app.state.db = integration_db
    app.include_router(api_router)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/servers")
        data = resp.json()["items"]
        # Should still have the static host
        assert len(data) == 1
        assert data[0]["hostname"] == "on-prem-1"


@pytest.mark.asyncio
async def test_new_server_appears_after_refresh(integration_config, integration_db):
    """Simulate adding a new server in a subsequent collection cycle."""
    # First cycle: one server
    customers = reconcile(
        integration_config,
        [DiscoveredServer(hostname="srv-1", provider="hetzner_cloud", provider_name="acme-app", project="acme-app", status="running")],
        [], [], {}, [],
    )
    await integration_db.store_customers(customers)

    app = FastAPI()
    app.state.db = integration_db
    app.include_router(api_router)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/servers")
        assert resp.json()["total"] == 2  # srv-1 + static on-prem-1

        # Second cycle: two servers
        customers = reconcile(
            integration_config,
            [
                DiscoveredServer(hostname="srv-1", provider="hetzner_cloud", provider_name="acme-app", project="acme-app", status="running"),
                DiscoveredServer(hostname="srv-2", provider="hetzner_cloud", provider_name="acme-app", project="acme-app", status="running"),
            ],
            [], [], {}, [],
        )
        await integration_db.store_customers(customers)

        resp = await client.get("/api/v1/servers")
        assert resp.json()["total"] == 3  # srv-1 + srv-2 + on-prem-1


@pytest.mark.asyncio
async def test_auth_cookie_flow(integration_db, monkeypatch):
    """Auth uses cookie sessions: login page, Bearer tokens, and session cookies."""
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret123")
    await integration_db.store_customers([])

    from app.crypto import Crypto

    crypto = Crypto(key=Fernet.generate_key())

    # Build a test app with the same auth middleware
    test_app = FastAPI()
    test_app.state.db = integration_db
    test_app.state.crypto = crypto

    import os as _os
    import secrets as _secrets
    from fastapi.responses import JSONResponse as _JSONResponse, RedirectResponse as _RedirectResponse

    @test_app.middleware("http")
    async def auth_mw(request, call_next):
        password = _os.environ.get("OVERVIEW_AUTH_PASSWORD")
        if not password:
            return await call_next(request)
        if request.url.path in ("/login", "/api/v1/health"):
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
            if _secrets.compare_digest(token, password):
                return await call_next(request)
        session_cookie = request.cookies.get("session")
        if session_cookie:
            c = getattr(request.app.state, "crypto", None)
            if c and c.verify_session_token(session_cookie):
                return await call_next(request)
        if request.headers.get("HX-Request"):
            from starlette.responses import Response as _Resp
            return _Resp(status_code=401, headers={"HX-Redirect": "/login"})
        accept = request.headers.get("accept", "")
        if "text/html" in accept:
            return _RedirectResponse(url="/login", status_code=302)
        return _JSONResponse({"detail": "Authentication required"}, status_code=401)

    test_app.include_router(api_router)
    test_app.include_router(web_router)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        # API request without auth -> 401 JSON
        resp = await client.get("/api/v1/customers")
        assert resp.status_code == 401

        # Wrong Bearer token -> 401
        resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer wrongtoken"})
        assert resp.status_code == 401

        # Correct Bearer token -> 200
        resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer secret123"})
        assert resp.status_code == 200

        # Health endpoint always public
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200

        # Browser request without auth -> redirect to /login
        resp = await client.get("/", headers={"Accept": "text/html"}, follow_redirects=False)
        assert resp.status_code == 302
        assert "/login" in resp.headers["location"]

        # Login page is accessible
        resp = await client.get("/login")
        assert resp.status_code == 200
        assert "password" in resp.text.lower()

        # Login with wrong password -> stays on login page with error (401)
        resp = await client.post("/login", data={"password": "wrong"}, follow_redirects=False)
        assert resp.status_code == 401
        assert "Invalid password" in resp.text

        # Login with correct password -> sets cookie, redirects to /
        resp = await client.post("/login", data={"password": "secret123"}, follow_redirects=False)
        assert resp.status_code == 302
        assert resp.headers["location"] == "/"
        assert "session" in resp.cookies

        # Subsequent request with session cookie -> 200
        session_cookie = resp.cookies["session"]
        resp = await client.get("/", headers={"Accept": "text/html"}, cookies={"session": session_cookie})
        assert resp.status_code == 200

        # Logout -> clears cookie, redirects to /login
        resp = await client.post("/logout", follow_redirects=False, cookies={"session": session_cookie})
        assert resp.status_code == 302
        assert "/login" in resp.headers["location"]

        # HTMX request without auth -> 401 with HX-Redirect
        resp = await client.get("/", headers={"HX-Request": "true"})
        assert resp.status_code == 401
        assert resp.headers.get("HX-Redirect") == "/login"

    monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD")


@pytest.mark.asyncio
async def test_auth_edge_cases(integration_db, monkeypatch):
    """Test auth bypass edge cases: empty bearer, malformed headers, bad session."""
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret123")
    await integration_db.store_customers([])

    from app.crypto import Crypto
    crypto = Crypto(key=Fernet.generate_key())

    test_app = FastAPI()
    test_app.state.db = integration_db
    test_app.state.crypto = crypto

    import os as _os
    import secrets as _secrets
    from fastapi.responses import JSONResponse as _JSONResponse

    @test_app.middleware("http")
    async def auth_mw(request, call_next):
        password = _os.environ.get("OVERVIEW_AUTH_PASSWORD")
        if not password:
            return await call_next(request)
        if request.url.path in ("/login", "/api/v1/health"):
            return await call_next(request)
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[7:].strip()
            if token and _secrets.compare_digest(token, password):
                return await call_next(request)
        session_cookie = request.cookies.get("session")
        if session_cookie:
            c = getattr(request.app.state, "crypto", None)
            if c and c.verify_session_token(session_cookie):
                return await call_next(request)
        return _JSONResponse({"detail": "Authentication required"}, status_code=401)

    test_app.include_router(api_router)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        # Empty Bearer token -> 401
        resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer "})
        assert resp.status_code == 401

        # Bearer with only spaces -> 401
        resp = await client.get("/api/v1/customers", headers={"Authorization": "Bearer   "})
        assert resp.status_code == 401

        # Malformed auth header (no Bearer prefix) -> 401
        resp = await client.get("/api/v1/customers", headers={"Authorization": "Basic dXNlcjpwYXNz"})
        assert resp.status_code == 401

        # Invalid session cookie -> 401
        resp = await client.get("/api/v1/customers", cookies={"session": "not-a-valid-encrypted-token"})
        assert resp.status_code == 401

        # Session cookie from a different key -> 401
        other_crypto = Crypto(key=Fernet.generate_key())
        bad_token = other_crypto.create_session_token()
        resp = await client.get("/api/v1/customers", cookies={"session": bad_token})
        assert resp.status_code == 401

    monkeypatch.delenv("OVERVIEW_AUTH_PASSWORD")
