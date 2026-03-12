import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.crypto import Crypto
from app.db import Database
from app.models import (
    Container,
    Customer,
    ExternalService,
    HealthStatus,
    Project,
    Resource,
    Server,
)
from app.web.routes import router


@pytest.fixture
async def populated_db(tmp_path):
    db = Database(tmp_path / "test.db")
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
                            containers=[
                                Container(name="backend", image="app:latest", status="running", ports=":80"),
                                Container(name="db", image="postgres:14", status="running"),
                            ],
                            health_checks=[
                                HealthStatus(source="healthcheck", name="/health", status="up", response_time_ms=42),
                            ],
                            resources=[
                                Resource(type="volume", name="data-vol", provider="hetzner_cloud"),
                            ],
                        ),
                    ],
                    external_services=[
                        ExternalService(name="test.com", platform="cloudflare", description="DNS"),
                    ],
                    total_cost_monthly_eur=30.0,
                ),
            ],
            total_cost_monthly_eur=30.0,
        ),
        Customer(
            name="Other Co",
            slug="other",
            projects=[
                Project(
                    name="proj-b",
                    customer="other",
                    servers=[
                        Server(hostname="other-prod", project="proj-b", environment="prod", provider="proxmox", status="running"),
                    ],
                ),
            ],
        ),
    ]
    await db.store_customers(customers)
    yield db
    await db.close()


@pytest.fixture
def client(populated_db):
    app = FastAPI()
    app.state.db = populated_db
    app.include_router(router)
    return TestClient(app)


@pytest.mark.asyncio
async def test_dashboard_renders(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Test Co" in resp.text
    assert "Other Co" in resp.text
    assert "Infrastructure Overview" in resp.text


@pytest.mark.asyncio
async def test_dashboard_customer_cards(client):
    resp = client.get("/?group=customer")
    assert resp.status_code == 200
    assert "test-co" in resp.text  # slug in link
    assert "Hetzner Cloud" in resp.text or "hetzner_cloud" in resp.text


@pytest.mark.asyncio
async def test_dashboard_provider_grouping(client):
    resp = client.get("/?group=provider")
    assert resp.status_code == 200
    assert "app-prod" in resp.text
    assert "other-prod" in resp.text


@pytest.mark.asyncio
async def test_dashboard_environment_grouping(client):
    resp = client.get("/?group=environment")
    assert resp.status_code == 200
    assert "prod" in resp.text


@pytest.mark.asyncio
async def test_dashboard_htmx_partial(client):
    resp = client.get("/?group=customer", headers={"HX-Request": "true"})
    assert resp.status_code == 200
    # Should be partial (no full HTML structure)
    assert "<!DOCTYPE html>" not in resp.text
    assert "Test Co" in resp.text


@pytest.mark.asyncio
async def test_customer_detail(client):
    resp = client.get("/customer/test-co")
    assert resp.status_code == 200
    assert "Test Co" in resp.text
    assert "proj-a" in resp.text
    assert "app-prod" in resp.text
    assert "cloudflare" in resp.text or "Cloudflare" in resp.text


@pytest.mark.asyncio
async def test_customer_not_found(client):
    resp = client.get("/customer/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_server_detail(client):
    resp = client.get("/server/app-prod")
    assert resp.status_code == 200
    assert "app-prod" in resp.text
    assert "backend" in resp.text
    assert "postgres:14" in resp.text
    assert "data-vol" in resp.text
    assert "ccx23" in resp.text


@pytest.mark.asyncio
async def test_server_health_checks_shown(client):
    resp = client.get("/server/app-prod")
    assert resp.status_code == 200
    assert "/health" in resp.text
    assert "42" in resp.text  # response time


@pytest.mark.asyncio
async def test_server_not_found(client):
    resp = client.get("/server/nonexistent")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_dashboard_stats_bar(client):
    resp = client.get("/")
    assert resp.status_code == 200
    # Stats bar should show total server count and running count
    assert "Total Servers" in resp.text
    assert "Running" in resp.text


@pytest.mark.asyncio
async def test_dashboard_search_on_all_views(client):
    resp = client.get("/?group=customer")
    assert resp.status_code == 200
    assert "search-input" in resp.text  # search input present


@pytest.mark.asyncio
async def test_dashboard_health_banner(client):
    """Dashboard shows an operational status or down alert."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "alert-banner" in resp.text
    # Verify banner has actual health content
    assert "operational" in resp.text or "down" in resp.text


@pytest.mark.asyncio
async def test_customer_detail_stats(client):
    resp = client.get("/customer/test-co")
    assert resp.status_code == 200
    assert "stat-card" in resp.text
    assert "Servers" in resp.text


@pytest.mark.asyncio
async def test_server_detail_section_nav(client):
    resp = client.get("/server/app-prod")
    assert resp.status_code == 200
    assert "section-nav" in resp.text or "Containers" in resp.text


@pytest.mark.asyncio
async def test_404_has_search(client):
    resp = client.get("/customer/nonexistent")
    assert resp.status_code == 404
    assert "Dashboard" in resp.text
    assert "Search" in resp.text


@pytest.mark.asyncio
async def test_optimizations_page(client):
    resp = client.get("/optimizations")
    assert resp.status_code == 200
    assert "Optimizations" in resp.text or "optimization" in resp.text.lower()


@pytest.mark.asyncio
async def test_external_services_in_customer(client):
    resp = client.get("/customer/test-co")
    assert resp.status_code == 200
    assert "test.com" in resp.text
    assert "DNS" in resp.text


@pytest.mark.asyncio
async def test_dashboard_fallback_from_admin_db(tmp_path):
    """When customer cache is empty but admin DB has customers, dashboard shows them via reconciler fallback."""
    from app.config import AppConfig, ConnectorsConfig

    db = Database(tmp_path / "fallback.db")
    await db.connect()
    crypto = Crypto(key_path=str(tmp_path / ".key"))

    # Seed admin DB with a customer and static host (but don't call store_customers)
    await db.create_admin_customer("Fallback Co", "fallback-co")
    await db.create_admin_static_host(
        "static-srv", "fb-project", "prod", "proxmox", "10.0.0.5",
        customer_slug="fallback-co",
    )

    # Verify cache is empty
    assert await db.load_customers() == []

    bootstrap = AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=None, connectors=ConnectorsConfig(),
    )

    app = FastAPI()
    app.state.db = db
    app.state.crypto = crypto
    app.state.config = bootstrap
    app.include_router(router)

    test_client = TestClient(app)
    resp = test_client.get("/")
    assert resp.status_code == 200
    assert "Fallback Co" in resp.text
    assert "1 server" in resp.text  # customer card shows server count

    await db.close()


@pytest.mark.asyncio
async def test_dashboard_fallback_graceful_without_crypto(tmp_path):
    """When crypto is missing, fallback is skipped and dashboard still renders."""
    db = Database(tmp_path / "nocrypto.db")
    await db.connect()
    await db.create_admin_customer("Ghost Co", "ghost")

    app = FastAPI()
    app.state.db = db
    # No crypto or config set on app.state

    app.include_router(router)
    test_client = TestClient(app)

    resp = test_client.get("/")
    assert resp.status_code == 200
    # Should show empty state, not crash
    assert "No customers configured" in resp.text

    await db.close()


@pytest.mark.asyncio
async def test_login_page_renders(tmp_path):
    """Login page renders without requiring auth."""
    db = Database(tmp_path / "login.db")
    await db.connect()

    app = FastAPI()
    app.state.db = db
    app.include_router(router)
    test_client = TestClient(app)

    resp = test_client.get("/login")
    assert resp.status_code == 200
    assert "password" in resp.text.lower()
    assert "Sign in" in resp.text

    await db.close()


@pytest.mark.asyncio
async def test_login_post_without_auth_configured(tmp_path):
    """POST /login fails gracefully when OVERVIEW_AUTH_PASSWORD is not set."""
    db = Database(tmp_path / "noauth.db")
    await db.connect()

    app = FastAPI()
    app.state.db = db
    app.include_router(router)
    test_client = TestClient(app)

    resp = test_client.post("/login", data={"password": "anything"}, follow_redirects=False)
    assert resp.status_code == 200
    assert "Invalid password" in resp.text

    await db.close()


@pytest.mark.asyncio
async def test_logout_redirects_to_login(tmp_path):
    """POST /logout clears cookie and redirects to login."""
    db = Database(tmp_path / "logout.db")
    await db.connect()

    app = FastAPI()
    app.state.db = db
    app.include_router(router)
    test_client = TestClient(app)

    resp = test_client.post("/logout", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers["location"]

    await db.close()
