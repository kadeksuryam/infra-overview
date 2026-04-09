"""DRF API smoke tests covering the legacy `/api/v1/*` contract.

Verifies:
- pagination envelope shape `{items, total, total_filtered, limit, offset}`
- Bearer auth via OVERVIEW_AUTH_PASSWORD
- public endpoints (health, sync-status) require no auth
- the probe-targets endpoint preserves its exact response shape
- CSV export column order
- search/filter/optimization paths
"""
import os

import pytest

from admin_panel.repositories import (
    create_admin_customer,
    upsert_cost_override,
)
from analytics.repositories import store_optimizations, store_trends
from core.crypto import Crypto, reset_crypto
from core.dtos import (
    CustomerDTO,
    OptimizationSuggestion,
    Project,
    Server,
    TrendResult,
)
from inventory.repositories import store_customers
from inventory import views as iv

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def auth_password(monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "test-password-123")
    iv.invalidate_customer_cache()
    yield
    iv.invalidate_customer_cache()


@pytest.fixture
def auth_headers():
    return {"HTTP_AUTHORIZATION": "Bearer test-password-123"}


@pytest.fixture
def populated_customers():
    customers = [
        CustomerDTO(
            name="Acme",
            slug="acme",
            projects=[
                Project(
                    name="prod",
                    customer="acme",
                    servers=[
                        Server(
                            hostname="app-1",
                            project="prod",
                            environment="prod",
                            provider="hetzner_cloud",
                            status="running",
                            ip_public="1.2.3.4",
                            server_type="cx22",
                            cost_monthly_eur=4.0,
                        ),
                        Server(
                            hostname="db-1",
                            project="prod",
                            environment="prod",
                            provider="hetzner_robot",
                            status="off",
                            cost_monthly_eur=39.0,
                        ),
                    ],
                    total_cost_monthly_eur=43.0,
                )
            ],
            total_cost_monthly_eur=43.0,
        ),
    ]
    store_customers(customers)
    return customers


# ---------------------------------------------------------------------------
# Auth + public endpoints
# ---------------------------------------------------------------------------

def test_health_unauthenticated(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert "scheduler_running" in body


def test_sync_status_unauthenticated(client):
    resp = client.get("/api/v1/sync-status")
    assert resp.status_code == 200
    assert "syncing" in resp.json()


def test_customers_requires_auth(client):
    resp = client.get("/api/v1/customers")
    assert resp.status_code in (401, 403)


def test_customers_bearer_auth(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/customers", **auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"items", "total", "total_filtered", "limit", "offset"}
    assert body["total"] == 1
    assert body["items"][0]["slug"] == "acme"
    assert body["items"][0]["server_count"] == 2
    assert body["items"][0]["running_count"] == 1
    assert body["items"][0]["total_cost_monthly_eur"] == 43.0
    assert "hetzner_cloud" in body["items"][0]["providers"]


def test_customers_invalid_token_rejected(client, populated_customers):
    resp = client.get(
        "/api/v1/customers", **{"HTTP_AUTHORIZATION": "Bearer wrong"}
    )
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Single customer + servers + filters
# ---------------------------------------------------------------------------

def test_get_customer_404(client, auth_headers):
    resp = client.get("/api/v1/customers/nope", **auth_headers)
    assert resp.status_code == 404


def test_get_customer_ok(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/customers/acme", **auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["slug"] == "acme"
    assert len(body["projects"]) == 1


def test_list_servers_filtered(client, auth_headers, populated_customers):
    resp = client.get(
        "/api/v1/servers?provider=hetzner_robot", **auth_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["hostname"] == "db-1"
    assert body["items"][0]["customer"] == "acme"
    assert body["items"][0]["project"] == "prod"


def test_get_server_ok(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/servers/app-1", **auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["hostname"] == "app-1"
    assert body["customer"] == "acme"


def test_get_server_404(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/servers/nope", **auth_headers)
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# CSV export contract
# ---------------------------------------------------------------------------

def test_export_csv_columns(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/servers/export", **auth_headers)
    assert resp.status_code == 200
    assert resp["Content-Type"].startswith("text/csv")
    assert "attachment" in resp["Content-Disposition"]
    body = b"".join(resp.streaming_content).decode()
    lines = body.strip().split("\r\n")
    header = lines[0]
    assert header == (
        "hostname,provider,customer,project,environment,status,server_type,"
        "cpu_cores,ram_gb,disk_gb,ip,location,location_city,location_country,"
        "included_traffic_gb,outgoing_traffic_gb,current_usage_eur,monthly_cost"
    )
    assert any(line.startswith("app-1,hetzner_cloud,acme,prod") for line in lines)


# ---------------------------------------------------------------------------
# Search / providers
# ---------------------------------------------------------------------------

def test_search_short_query_returns_empty(client, auth_headers):
    assert client.get("/api/v1/search?q=a", **auth_headers).json() == []


def test_search_finds_customer_and_server(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/search?q=acme", **auth_headers)
    body = resp.json()
    assert any(r["type"] == "customer" and r["name"] == "Acme" for r in body)

    resp2 = client.get("/api/v1/search?q=app-1", **auth_headers)
    body2 = resp2.json()
    assert any(r["type"] == "server" and r["name"] == "app-1" for r in body2)


def test_providers_aggregates(client, auth_headers, populated_customers):
    resp = client.get("/api/v1/providers", **auth_headers)
    body = resp.json()
    by_name = {p["provider"]: p for p in body}
    assert by_name["hetzner_cloud"]["server_count"] == 1
    assert by_name["hetzner_robot"]["server_count"] == 1


# ---------------------------------------------------------------------------
# Optimizations / trends
# ---------------------------------------------------------------------------

def test_optimizations_endpoint(client, auth_headers, populated_customers):
    store_optimizations(
        [
            OptimizationSuggestion(
                server_hostname="app-1",
                type="downgrade",
                severity="info",
                reason="cpu low",
                savings_monthly=2.5,
            ),
            OptimizationSuggestion(
                server_hostname="db-1",
                type="upgrade",
                severity="warning",
                reason="ram high",
                savings_monthly=-10.0,
            ),
        ]
    )
    resp = client.get("/api/v1/optimizations", **auth_headers)
    body = resp.json()
    assert body["total"] == 2
    # Sorted desc by savings_monthly
    assert body["items"][0]["server_hostname"] == "app-1"
    # Filter by severity
    resp2 = client.get(
        "/api/v1/optimizations?severity=warning", **auth_headers
    )
    assert resp2.json()["total"] == 1


def test_trends_endpoint(client, auth_headers):
    store_trends(
        [
            TrendResult(
                hostname="app-1",
                metric="cpu",
                weeks=6,
                slope_per_week=2.0,
                current_value=20.0,
                predicted_4w=28.0,
                predicted_12w=44.0,
                r_squared=0.9,
                alert="capacity_warning",
            )
        ]
    )
    resp = client.get("/api/v1/trends?alert_only=true", **{"HTTP_AUTHORIZATION": "Bearer test-password-123"})
    body = resp.json()
    assert body["total"] == 1
    assert body["items"][0]["alert"] == "capacity_warning"


# ---------------------------------------------------------------------------
# Probe-targets contract (no auth, no throttle)
# ---------------------------------------------------------------------------

def test_probe_targets_empty_when_no_admin_customers(client):
    resp = client.get("/api/probe-targets/http_2xx")
    assert resp.status_code == 200
    assert resp.json() == []


def test_probe_targets_returns_legacy_shape(client, monkeypatch):
    # Encrypt a healthcheck endpoints JSON blob with the process Crypto
    reset_crypto()
    crypto = Crypto.__new__(Crypto)
    from cryptography.fernet import Fernet
    crypto._fernet = Fernet(Fernet.generate_key())  # type: ignore[attr-defined]

    import core.crypto as crypto_module
    crypto_module._default = crypto

    endpoints_json = (
        '[{"target": "10.0.0.4:5432", "module": "tcp_connect",'
        ' "project": "infra", "env": "prod", "service": "db"}]'
    )
    encrypted = crypto.encrypt(endpoints_json)
    create_admin_customer(
        name="Acme",
        slug="acme",
        healthcheck_endpoints=encrypted,
    )

    resp = client.get("/api/probe-targets/tcp_connect")
    assert resp.status_code == 200
    body = resp.json()
    assert body == [
        {
            "targets": ["10.0.0.4:5432"],
            "labels": {"project": "infra", "env": "prod", "service": "db"},
        }
    ]
    # Other modules return [] for the same data
    assert client.get("/api/probe-targets/http_2xx").json() == []
    reset_crypto()


# ---------------------------------------------------------------------------
# Auth flow (login/logout/csrf)
# ---------------------------------------------------------------------------

def test_login_success(client):
    resp = client.post(
        "/login", data='{"password": "test-password-123"}', content_type="application/json"
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "csrfToken" in body
    # The csrftoken cookie is set
    assert "csrftoken" in resp.cookies


def test_login_failure(client):
    resp = client.post(
        "/login", data='{"password": "wrong"}', content_type="application/json"
    )
    assert resp.status_code == 401


def test_logout(client):
    # Login first
    client.post(
        "/login", data='{"password": "test-password-123"}', content_type="application/json"
    )
    # CSRF token from cookie
    csrf = client.cookies["csrftoken"].value
    resp = client.post("/logout", HTTP_X_CSRFTOKEN=csrf)
    assert resp.status_code == 204
