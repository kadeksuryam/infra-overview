"""Smoke tests for admin_panel.views — covers each entity's CRUD happy
path, validation, auth, and the encryption boundary."""
import json

import pytest
from cryptography.fernet import Fernet

import core.crypto as crypto_module
from admin_panel.repositories import get_admin_provider
from core.crypto import Crypto, reset_crypto

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def auth_password(monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "test-pw")
    yield


@pytest.fixture(autouse=True)
def crypto_singleton():
    """Use a deterministic test crypto so encrypted blobs are reproducible."""
    reset_crypto()
    crypto = Crypto.__new__(Crypto)
    crypto._fernet = Fernet(Fernet.generate_key())  # type: ignore[attr-defined]
    crypto_module._default = crypto
    yield crypto
    reset_crypto()


@pytest.fixture(autouse=True)
def disable_background_sync(monkeypatch):
    """Admin mutations fire-and-forget a scheduler cycle in a background
    thread. That thread uses its own DB connection, so its writes commit
    outside the pytest-django test transaction and leak into other tests.
    Disable it for admin unit tests — scheduler behaviour is covered by
    test_scheduler.py."""
    monkeypatch.setattr("admin_panel.views._trigger_background_sync", lambda: None)


@pytest.fixture
def auth():
    return {"HTTP_AUTHORIZATION": "Bearer test-pw"}


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


def test_customer_list_empty(client, auth):
    resp = client.get("/api/v1/admin/customers", **auth)
    assert resp.status_code == 200
    assert resp.json() == {"items": []}


def test_customer_create_validation(client, auth):
    resp = client.post(
        "/api/v1/admin/customers",
        data=json.dumps({"name": "Acme", "slug": "Bad Slug!"}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400
    assert "errors" in resp.json()


def test_customer_create_and_get(client, auth, crypto_singleton):
    body = {
        "name": "Acme",
        "slug": "acme",
        "prometheus_url": "http://prom/",
        "prometheus_token": "secret-prom-token",
        "healthcheck_endpoints": [
            {"target": "http://app/", "module": "http_2xx", "project": "p"}
        ],
    }
    resp = client.post(
        "/api/v1/admin/customers",
        data=json.dumps(body),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 201
    cid = resp.json()["id"]

    # The token + endpoints column are encrypted at rest
    detail = client.get(f"/api/v1/admin/customers/{cid}", **auth).json()
    assert detail["name"] == "Acme"
    assert detail["prometheus_token"] != "secret-prom-token"
    assert crypto_singleton.decrypt(detail["prometheus_token"]) == "secret-prom-token"
    decrypted_eps = json.loads(crypto_singleton.decrypt(detail["healthcheck_endpoints"]))
    assert decrypted_eps[0]["target"] == "http://app/"


def test_customer_delete(client, auth):
    resp = client.post(
        "/api/v1/admin/customers",
        data=json.dumps({"name": "Acme", "slug": "acme"}),
        content_type="application/json",
        **auth,
    )
    cid = resp.json()["id"]
    del_resp = client.delete(f"/api/v1/admin/customers/{cid}", **auth)
    assert del_resp.status_code == 204
    assert client.get(f"/api/v1/admin/customers/{cid}", **auth).status_code == 404


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


def test_provider_create_validation(client, auth):
    # Missing token for hetzner_cloud
    resp = client.post(
        "/api/v1/admin/providers",
        data=json.dumps({"type": "hetzner_cloud", "name": "acme-prod", "credentials": {}}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400


def test_provider_create_encrypts_credentials(client, auth, crypto_singleton):
    resp = client.post(
        "/api/v1/admin/providers",
        data=json.dumps(
            {
                "type": "hetzner_cloud",
                "name": "acme-prod",
                "customer_slug": "acme",
                "credentials": {"token": "real-secret-abc"},
            }
        ),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 201
    pid = resp.json()["id"]

    # Repository row stores encrypted blob
    row = get_admin_provider(pid)
    assert row["credentials"] != "real-secret-abc"
    decrypted = json.loads(crypto_singleton.decrypt(row["credentials"]))
    assert decrypted["token"] == "real-secret-abc"

    # Detail endpoint strips the credentials field
    detail = client.get(f"/api/v1/admin/providers/{pid}", **auth).json()
    assert "credentials" not in detail


def test_provider_test_endpoint_unknown_type(client, auth):
    resp = client.post(
        "/api/v1/admin/providers/test",
        data=json.dumps({"type": "nope", "credentials": {}}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400


def test_provider_test_endpoint_no_token(client, auth):
    """test_connection on hetzner_cloud with empty creds returns ok=False."""
    resp = client.post(
        "/api/v1/admin/providers/test",
        data=json.dumps({"type": "hetzner_cloud", "credentials": {}}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is False
    assert "No token" in body["error"]


# ---------------------------------------------------------------------------
# Static hosts
# ---------------------------------------------------------------------------


def test_static_host_crud_round_trip(client, auth):
    create = client.post(
        "/api/v1/admin/static-hosts",
        data=json.dumps(
            {
                "hostname": "proxmox-1",
                "customer_slug": "acme",
                "project": "infra",
                "environment": "prod",
                "provider": "proxmox",
                "ip": "10.0.0.10",
                "cost_monthly": 42.5,
            }
        ),
        content_type="application/json",
        **auth,
    )
    assert create.status_code == 201
    hid = create.json()["id"]

    listed = client.get("/api/v1/admin/static-hosts", **auth).json()
    assert len(listed["items"]) == 1

    update = client.put(
        f"/api/v1/admin/static-hosts/{hid}",
        data=json.dumps({"cost_monthly": 50.0}),
        content_type="application/json",
        **auth,
    )
    assert update.status_code == 200
    assert update.json()["cost_monthly"] == 50.0

    assert client.delete(f"/api/v1/admin/static-hosts/{hid}", **auth).status_code == 204


def test_static_host_invalid_ip_rejected(client, auth):
    resp = client.post(
        "/api/v1/admin/static-hosts",
        data=json.dumps(
            {
                "hostname": "host-1",
                "project": "p",
                "environment": "prod",
                "provider": "manual",
                "ip": "not-an-ip",
            }
        ),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# External services
# ---------------------------------------------------------------------------


def test_external_service_url_validation(client, auth):
    resp = client.post(
        "/api/v1/admin/external-services",
        data=json.dumps(
            {
                "project": "infra",
                "platform": "cloudflare",
                "name": "dns",
                "url": "not a url",
            }
        ),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Cost overrides
# ---------------------------------------------------------------------------


def test_cost_override_create_and_delete(client, auth):
    resp = client.post(
        "/api/v1/admin/cost-overrides",
        data=json.dumps({"hostname": "auction-1", "cost_monthly_eur": 19.99}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 201
    items = client.get("/api/v1/admin/cost-overrides", **auth).json()["items"]
    assert any(o["hostname"] == "auction-1" for o in items)

    del_ = client.delete("/api/v1/admin/cost-overrides/auction-1", **auth)
    assert del_.status_code == 204


def test_cost_override_negative_rejected(client, auth):
    resp = client.post(
        "/api/v1/admin/cost-overrides",
        data=json.dumps({"hostname": "x", "cost_monthly_eur": -1}),
        content_type="application/json",
        **auth,
    )
    assert resp.status_code == 400


# ---------------------------------------------------------------------------
# Auth required
# ---------------------------------------------------------------------------


def test_admin_endpoints_require_auth(client):
    resp = client.get("/api/v1/admin/customers")
    assert resp.status_code in (401, 403)
