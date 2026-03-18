import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import Database
from app.models import Customer, ExternalService, OptimizationSuggestion, Project, Resource, Server, ServerTypeInfo


@pytest.fixture
async def populated_db(pg_dsn):
    db = Database(pg_dsn)
    await db.connect()
    customers = [
        Customer(
            name="Test Co",
            slug="test-co",
            projects=[
                Project(
                    name="proj-a",
                    customer="test-co",
                    servers=[
                        Server(
                            hostname="app-prod",
                            project="proj-a",
                            environment="prod",
                            provider="hetzner_cloud",
                            status="running",
                            ip_public="1.2.3.4",
                            server_type="ccx23",
                            cost_monthly_eur=30.0,
                            resources=[
                                Resource(type="volume", name="data-vol", provider="hetzner_cloud", details={"size_gb": 50}),
                            ],
                        ),
                        Server(
                            hostname="app-demo",
                            project="proj-a",
                            environment="demo",
                            provider="hetzner_cloud",
                            status="off",
                            cost_monthly_eur=15.0,
                        ),
                    ],
                    resources=[
                        Resource(type="network", name="app-net", provider="hetzner_cloud"),
                    ],
                    external_services=[
                        ExternalService(name="test.com", platform="cloudflare", description="DNS"),
                    ],
                    total_cost_monthly_eur=45.0,
                ),
            ],
            total_cost_monthly_eur=45.0,
        ),
        Customer(
            name="Other Co",
            slug="other",
            projects=[
                Project(
                    name="proj-b",
                    customer="other",
                    servers=[
                        Server(
                            hostname="other-prod",
                            project="proj-b",
                            environment="prod",
                            provider="proxmox",
                            status="running",
                        ),
                    ],
                ),
            ],
        ),
    ]
    await db.store_customers(customers)
    yield db
    async with db._pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE customers, collection_runs, admin_providers, admin_customers, "
            "admin_static_hosts, admin_external_services, cached_utilization, "
            "cached_optimizations, server_type_catalog, cached_trends, "
            "revoked_sessions, schema_version CASCADE"
        )
    await db.close()


@pytest.fixture
async def client(populated_db):
    # Import here to avoid lifespan startup
    from fastapi import FastAPI
    from app.api.routes import router

    app = FastAPI()
    app.state.db = populated_db
    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_list_customers(client):
    resp = await client.get("/api/v1/customers")
    assert resp.status_code == 200
    body = resp.json()
    assert "items" in body
    assert body["total"] == 2
    data = body["items"]
    assert len(data) == 2
    tc = next(c for c in data if c["slug"] == "test-co")
    assert tc["name"] == "Test Co"
    assert tc["server_count"] == 2
    assert tc["running_count"] == 1
    assert tc["project_count"] == 1
    assert "hetzner_cloud" in tc["providers"]
    assert "cloudflare" in tc["providers"]
    assert tc["total_cost_monthly_eur"] == 45.0


@pytest.mark.asyncio
async def test_get_customer(client):
    resp = await client.get("/api/v1/customers/test-co")
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Test Co"
    assert len(data["projects"]) == 1
    assert data["projects"][0]["name"] == "proj-a"


@pytest.mark.asyncio
async def test_get_customer_not_found(client):
    resp = await client.get("/api/v1/customers/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_servers(client):
    resp = await client.get("/api/v1/servers")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3  # 2 test-co + 1 other
    assert len(body["items"]) == 3


@pytest.mark.asyncio
async def test_list_servers_filter_customer(client):
    resp = await client.get("/api/v1/servers?customer=test-co")
    body = resp.json()
    data = body["items"]
    assert len(data) == 2
    assert all(s["customer"] == "test-co" for s in data)


@pytest.mark.asyncio
async def test_list_servers_filter_provider(client):
    resp = await client.get("/api/v1/servers?provider=proxmox")
    body = resp.json()
    data = body["items"]
    assert len(data) == 1
    assert data[0]["hostname"] == "other-prod"


@pytest.mark.asyncio
async def test_list_servers_filter_env(client):
    resp = await client.get("/api/v1/servers?env=prod")
    body = resp.json()
    assert len(body["items"]) == 2  # app-prod + other-prod


@pytest.mark.asyncio
async def test_list_servers_filter_status(client):
    resp = await client.get("/api/v1/servers?status=running")
    body = resp.json()
    assert len(body["items"]) == 2


@pytest.mark.asyncio
async def test_get_server(client):
    resp = await client.get("/api/v1/servers/app-prod")
    assert resp.status_code == 200
    data = resp.json()
    assert data["hostname"] == "app-prod"
    assert data["customer"] == "test-co"
    assert data["project"] == "proj-a"
    assert data["cost_monthly_eur"] == 30.0


@pytest.mark.asyncio
async def test_get_server_not_found(client):
    resp = await client.get("/api/v1/servers/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_list_resources(client):
    resp = await client.get("/api/v1/resources")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] >= 2  # network + volume


@pytest.mark.asyncio
async def test_list_resources_filter_type(client):
    resp = await client.get("/api/v1/resources?type=volume")
    body = resp.json()
    data = body["items"]
    assert len(data) == 1
    assert data[0]["name"] == "data-vol"


@pytest.mark.asyncio
async def test_list_services(client):
    resp = await client.get("/api/v1/services")
    assert resp.status_code == 200
    body = resp.json()
    data = body["items"]
    assert len(data) == 1
    assert data[0]["platform"] == "cloudflare"


@pytest.mark.asyncio
async def test_list_services_filter_platform(client):
    resp = await client.get("/api/v1/services?platform=sentry")
    body = resp.json()
    assert len(body["items"]) == 0


@pytest.mark.asyncio
async def test_list_providers(client):
    resp = await client.get("/api/v1/providers")
    assert resp.status_code == 200
    data = resp.json()
    providers = {p["provider"] for p in data}
    assert "hetzner_cloud" in providers
    assert "proxmox" in providers


@pytest.mark.asyncio
async def test_health(client):
    resp = await client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert "last_updated" in data


@pytest.mark.asyncio
async def test_list_server_types(populated_db, client):
    types = [
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, disk_gb=40, cost_monthly=4.59),
        ServerTypeInfo(name="cx32", provider="hetzner_cloud", cpu_cores=4, ram_gb=8.0, disk_gb=80, cost_monthly=8.98),
    ]
    await populated_db.store_server_types(types)
    resp = await client.get("/api/v1/server-types")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    names = {st["name"] for st in data}
    assert "cx22" in names
    assert "cx32" in names


@pytest.mark.asyncio
async def test_list_server_types_filter_provider(populated_db, client):
    types = [
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0),
    ]
    await populated_db.store_server_types(types)
    resp = await client.get("/api/v1/server-types?provider=aws")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_list_optimizations_requires_auth(client, monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
    resp = await client.get("/api/v1/optimizations")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_list_optimizations_with_auth(populated_db, client, monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
    suggestions = [
        OptimizationSuggestion(
            server_hostname="app-prod", type="downgrade", severity="info",
            reason="CPU avg 12%", savings_monthly=4.39,
        ),
    ]
    await populated_db.store_optimizations(suggestions)
    resp = await client.get("/api/v1/optimizations", headers={"Authorization": "Bearer secret"})
    assert resp.status_code == 200
    body = resp.json()
    data = body["items"]
    assert len(data) == 1
    assert data[0]["server_hostname"] == "app-prod"


@pytest.mark.asyncio
async def test_refresh_no_auth(client):
    resp = await client.post("/api/v1/refresh")
    # No scheduler in test, but should not crash
    assert resp.status_code in (401, 503)


@pytest.mark.asyncio
async def test_search_servers(client):
    resp = await client.get("/api/v1/search?q=app")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    hostnames = {r["name"] for r in data if r["type"] == "server"}
    assert "app-prod" in hostnames
    assert "app-demo" in hostnames


@pytest.mark.asyncio
async def test_search_customers(client):
    resp = await client.get("/api/v1/search?q=test")
    assert resp.status_code == 200
    data = resp.json()
    customers = [r for r in data if r["type"] == "customer"]
    assert len(customers) >= 1
    assert customers[0]["name"] == "Test Co"


@pytest.mark.asyncio
async def test_search_short_query(client):
    resp = await client.get("/api/v1/search?q=a")
    assert resp.status_code == 200
    assert resp.json() == []


@pytest.mark.asyncio
async def test_refresh_with_auth(client, monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "secret")
    resp = await client.post("/api/v1/refresh", headers={"Authorization": "Bearer secret"})
    # No scheduler, so 503
    assert resp.status_code == 503


# --- Pagination edge cases ---

@pytest.mark.asyncio
async def test_pagination_limit(client):
    resp = await client.get("/api/v1/servers?limit=1")
    body = resp.json()
    assert len(body["items"]) == 1
    assert body["total"] == 3
    assert body["limit"] == 1
    assert body["offset"] == 0


@pytest.mark.asyncio
async def test_pagination_offset(client):
    resp = await client.get("/api/v1/servers?offset=2")
    body = resp.json()
    assert len(body["items"]) == 1
    assert body["total"] == 3
    assert body["offset"] == 2


@pytest.mark.asyncio
async def test_pagination_limit_and_offset(client):
    resp = await client.get("/api/v1/servers?limit=1&offset=1")
    body = resp.json()
    assert len(body["items"]) == 1
    assert body["total"] == 3


@pytest.mark.asyncio
async def test_pagination_offset_beyond_total(client):
    resp = await client.get("/api/v1/servers?offset=999")
    body = resp.json()
    assert len(body["items"]) == 0
    assert body["total"] == 3


@pytest.mark.asyncio
async def test_pagination_negative_offset_rejected(client):
    resp = await client.get("/api/v1/servers?offset=-5")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pagination_limit_over_max_rejected(client):
    resp = await client.get("/api/v1/servers?limit=999")
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_pagination_limit_zero_rejected(client):
    resp = await client.get("/api/v1/servers?limit=0")
    assert resp.status_code == 422
