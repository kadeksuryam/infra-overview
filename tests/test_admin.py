import json
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.admin.routes import router as admin_router
from app.crypto import Crypto
from app.db import Database


@pytest.fixture
async def admin_app(pg_dsn):
    db = Database(pg_dsn)
    await db.connect()
    crypto = Crypto(key=Fernet.generate_key())

    app = FastAPI()
    app.state.db = db
    app.state.crypto = crypto
    app.state.scheduler = None
    app.include_router(admin_router)

    yield app, db, crypto
    async with db._pool.acquire() as conn:
        await conn.execute(
            "TRUNCATE customers, collection_runs, admin_providers, admin_customers, "
            "admin_static_hosts, admin_external_services, cached_utilization, "
            "cached_optimizations, server_type_catalog, cached_trends, "
            "revoked_sessions, schema_version CASCADE"
        )
    await db.close()


@pytest.fixture
async def client(admin_app):
    app, db, crypto = admin_app
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


# --- Settings page ---

@pytest.mark.asyncio
async def test_settings_page_renders(client):
    resp = await client.get("/admin/settings")
    assert resp.status_code == 200
    assert "Providers" in resp.text
    assert "Customers" in resp.text
    assert "Static Hosts" in resp.text
    assert "External Services" in resp.text
    assert "Server Types" in resp.text


@pytest.mark.asyncio
async def test_settings_tab_switching(client):
    resp = await client.get("/admin/tab/customers", headers={"HX-Request": "true"})
    assert resp.status_code == 200
    assert "Customers" in resp.text


# --- Provider CRUD ---

@pytest.mark.asyncio
async def test_create_provider(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/providers", data={
        "type": "hetzner_cloud",
        "name": "test-project",
        "token": "fake-token-123",
    })
    assert resp.status_code == 200

    providers = await db.list_admin_providers()
    assert len(providers) == 1
    assert providers[0]["name"] == "test-project"
    assert providers[0]["type"] == "hetzner_cloud"
    assert providers[0]["customer_slug"] is None

    # Verify credentials are encrypted
    raw = await db.get_admin_provider(providers[0]["id"])
    creds = json.loads(crypto.decrypt(raw["credentials"]))
    assert creds["token"] == "fake-token-123"


@pytest.mark.asyncio
async def test_create_provider_with_customer(client, admin_app):
    app, db, crypto = admin_app
    await db.create_admin_customer("Test Co", "test-co")

    resp = await client.post("/admin/providers", data={
        "type": "hetzner_cloud",
        "name": "test-project",
        "customer_slug": "test-co",
        "token": "fake-token-123",
    })
    assert resp.status_code == 200

    providers = await db.list_admin_providers()
    assert len(providers) == 1
    assert providers[0]["customer_slug"] == "test-co"


@pytest.mark.asyncio
async def test_create_provider_requires_credentials(client, admin_app):
    resp = await client.post("/admin/providers", data={
        "type": "hetzner_cloud",
        "name": "no-token",
        "token": "",
    })
    assert resp.status_code == 200
    assert "required" in resp.text.lower()

    app, db, crypto = admin_app
    providers = await db.list_admin_providers()
    assert len(providers) == 0


@pytest.mark.asyncio
async def test_update_provider_name_only(client, admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "original-token"}))
    pid = await db.create_admin_provider("hetzner_cloud", "old-name", encrypted)

    resp = await client.post("/admin/providers", data={
        "id": str(pid),
        "type": "hetzner_cloud",
        "name": "new-name",
        "token": "",  # empty = don't update credentials
    })
    assert resp.status_code == 200

    provider = await db.get_admin_provider(pid)
    assert provider["name"] == "new-name"
    # Credentials should be unchanged
    creds = json.loads(crypto.decrypt(provider["credentials"]))
    assert creds["token"] == "original-token"


@pytest.mark.asyncio
async def test_update_provider_credentials(client, admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "old-token"}))
    pid = await db.create_admin_provider("hetzner_cloud", "proj", encrypted)

    resp = await client.post("/admin/providers", data={
        "id": str(pid),
        "type": "hetzner_cloud",
        "name": "proj",
        "token": "new-token",
    })
    assert resp.status_code == 200

    provider = await db.get_admin_provider(pid)
    creds = json.loads(crypto.decrypt(provider["credentials"]))
    assert creds["token"] == "new-token"


@pytest.mark.asyncio
async def test_delete_provider(client, admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "x"}))
    pid = await db.create_admin_provider("hetzner_cloud", "to-delete", encrypted)

    resp = await client.delete(f"/admin/providers/{pid}")
    assert resp.status_code == 200

    providers = await db.list_admin_providers()
    assert len(providers) == 0


@pytest.mark.asyncio
async def test_provider_new_form(client):
    resp = await client.get("/admin/providers/new")
    assert resp.status_code == 200
    assert "Save" in resp.text
    assert "hetzner_cloud" in resp.text


@pytest.mark.asyncio
async def test_provider_edit_form(client, admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "x"}))
    pid = await db.create_admin_provider("hetzner_cloud", "my-proj", encrypted)

    resp = await client.get(f"/admin/providers/{pid}/edit")
    assert resp.status_code == 200
    assert "my-proj" in resp.text
    assert "Update" in resp.text


@pytest.mark.asyncio
async def test_test_connection_unknown_type(client):
    resp = await client.post("/admin/providers/test", data={
        "type": "unknown_provider",
    })
    assert resp.status_code == 200
    assert "Unknown provider type" in resp.text


# --- Customer CRUD ---

@pytest.mark.asyncio
async def test_create_customer(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/customers", data={
        "name": "Test Co",
        "slug": "test-co",
    })
    assert resp.status_code == 200

    customers = await db.list_admin_customers()
    assert len(customers) == 1
    assert customers[0]["name"] == "Test Co"
    assert customers[0]["slug"] == "test-co"


@pytest.mark.asyncio
async def test_update_customer(client, admin_app):
    app, db, crypto = admin_app
    cid = await db.create_admin_customer("Old Name", "old")

    resp = await client.post("/admin/customers", data={
        "id": str(cid),
        "name": "New Name",
        "slug": "new",
    })
    assert resp.status_code == 200

    customer = await db.get_admin_customer(cid)
    assert customer["name"] == "New Name"
    assert customer["slug"] == "new"


@pytest.mark.asyncio
async def test_delete_customer(client, admin_app):
    app, db, crypto = admin_app
    cid = await db.create_admin_customer("Del", "del")

    resp = await client.delete(f"/admin/customers/{cid}")
    assert resp.status_code == 200

    assert len(await db.list_admin_customers()) == 0


# --- Static Host CRUD ---

@pytest.mark.asyncio
async def test_create_static_host(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/static-hosts", data={
        "hostname": "my-host",
        "project": "proj-a",
        "environment": "prod",
        "provider": "proxmox",
        "ip": "10.0.0.5",
    })
    assert resp.status_code == 200

    hosts = await db.list_admin_static_hosts()
    assert len(hosts) == 1
    assert hosts[0]["hostname"] == "my-host"
    assert hosts[0]["ip"] == "10.0.0.5"


@pytest.mark.asyncio
async def test_create_static_host_with_customer(client, admin_app):
    app, db, crypto = admin_app
    await db.create_admin_customer("Test Co", "test-co")
    resp = await client.post("/admin/static-hosts", data={
        "hostname": "my-host",
        "customer_slug": "test-co",
        "project": "proj-a",
        "environment": "prod",
        "provider": "proxmox",
    })
    assert resp.status_code == 200

    hosts = await db.list_admin_static_hosts()
    assert hosts[0]["customer_slug"] == "test-co"


@pytest.mark.asyncio
async def test_delete_static_host(client, admin_app):
    app, db, crypto = admin_app
    hid = await db.create_admin_static_host("h1", "p", "prod", "manual", None)

    resp = await client.delete(f"/admin/static-hosts/{hid}")
    assert resp.status_code == 200
    assert len(await db.list_admin_static_hosts()) == 0


# --- External Service CRUD ---

@pytest.mark.asyncio
async def test_create_external_service(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/external-services", data={
        "project": "proj-a",
        "platform": "cloudflare",
        "name": "example.com",
        "description": "DNS, CDN",
        "url": "https://dash.cloudflare.com/",
        "cost_monthly_eur": "0",
    })
    assert resp.status_code == 200

    services = await db.list_admin_external_services()
    assert len(services) == 1
    assert services[0]["name"] == "example.com"
    assert services[0]["platform"] == "cloudflare"


@pytest.mark.asyncio
async def test_delete_external_service(client, admin_app):
    app, db, crypto = admin_app
    sid = await db.create_admin_external_service("p", "sentry", "s", None, None, None)

    resp = await client.delete(f"/admin/external-services/{sid}")
    assert resp.status_code == 200
    assert len(await db.list_admin_external_services()) == 0


# --- DB: load_admin_provider_configs ---

@pytest.mark.asyncio
async def test_load_admin_provider_configs(admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "my-token"}))
    await db.create_admin_provider("hetzner_cloud", "test-proj", encrypted)

    configs = await db.load_admin_provider_configs(crypto)
    assert len(configs) == 1
    assert configs[0].type == "hetzner_cloud"
    assert configs[0].name == "test-proj"
    assert configs[0].extras["token"] == "my-token"


@pytest.mark.asyncio
async def test_load_admin_provider_configs_bad_encryption(admin_app):
    app, db, crypto = admin_app
    # Store with wrong encryption (simulates key change)
    bad_crypto = Crypto(key=Fernet.generate_key())
    encrypted = bad_crypto.encrypt(json.dumps({"token": "x"}))
    await db.create_admin_provider("hetzner_cloud", "bad", encrypted)

    # Should not crash, just skip the bad provider
    configs = await db.load_admin_provider_configs(crypto)
    assert len(configs) == 0


# --- Provider sync status ---

@pytest.mark.asyncio
async def test_update_provider_sync_status(admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "x"}))
    await db.create_admin_provider("hetzner_cloud", "sync-test", encrypted)

    await db.update_admin_provider_sync("sync-test", 5, "ok")

    providers = await db.list_admin_providers()
    assert providers[0]["server_count"] == 5
    assert providers[0]["last_sync_status"] == "ok"
    assert providers[0]["last_sync_at"] is not None


# --- Provider-customer mapping ---

@pytest.mark.asyncio
async def test_provider_customer_map(admin_app):
    app, db, crypto = admin_app
    encrypted = crypto.encrypt(json.dumps({"token": "x"}))
    await db.create_admin_provider("hetzner_cloud", "proj-a", encrypted, customer_slug="customer-a")
    await db.create_admin_provider("hetzner_cloud", "proj-b", encrypted)

    mapping = await db.get_admin_provider_customer_map()
    assert mapping == {"proj-a": "customer-a"}


# --- Validation integration tests ---

@pytest.mark.asyncio
async def test_create_provider_bad_name(client, admin_app):
    resp = await client.post("/admin/providers", data={
        "type": "hetzner_cloud",
        "name": "!Bad@Name#",
        "token": "fake-token",
    })
    assert resp.status_code == 200
    assert "must start with" in resp.text.lower()

    app, db, crypto = admin_app
    assert len(await db.list_admin_providers()) == 0


@pytest.mark.asyncio
async def test_create_customer_bad_slug(client, admin_app):
    resp = await client.post("/admin/customers", data={
        "name": "Test",
        "slug": "BAD SLUG!",
    })
    assert resp.status_code == 200
    assert "must match pattern" in resp.text

    app, db, crypto = admin_app
    assert len(await db.list_admin_customers()) == 0


@pytest.mark.asyncio
async def test_create_static_host_bad_ip(client, admin_app):
    resp = await client.post("/admin/static-hosts", data={
        "hostname": "host-1",
        "project": "proj",
        "environment": "prod",
        "provider": "proxmox",
        "ip": "not-an-ip",
    })
    assert resp.status_code == 200
    assert "Invalid IP" in resp.text

    app, db, crypto = admin_app
    assert len(await db.list_admin_static_hosts()) == 0


@pytest.mark.asyncio
async def test_create_external_service_negative_cost(client, admin_app):
    resp = await client.post("/admin/external-services", data={
        "project": "proj",
        "platform": "cloudflare",
        "name": "test.com",
        "cost_monthly_eur": "-5",
    })
    assert resp.status_code == 200
    assert "Cost must be" in resp.text

    app, db, crypto = admin_app
    assert len(await db.list_admin_external_services()) == 0


# --- Customer connector fields ---

@pytest.mark.asyncio
async def test_create_customer_with_prometheus(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/customers", data={
        "name": "Acme Corp",
        "slug": "acme",
        "prometheus_url": "https://prom.acme.com",
        "prometheus_token": "bearer-tok-123",
    })
    assert resp.status_code == 200

    customers = await db.list_admin_customers()
    assert len(customers) == 1
    assert customers[0]["prometheus_url"] == "https://prom.acme.com"
    # Token should be encrypted
    assert customers[0]["prometheus_token"] is not None
    assert customers[0]["prometheus_token"] != "bearer-tok-123"
    # Decrypt to verify
    assert crypto.decrypt(customers[0]["prometheus_token"]) == "bearer-tok-123"


@pytest.mark.asyncio
async def test_create_customer_without_prometheus(client, admin_app):
    app, db, crypto = admin_app
    resp = await client.post("/admin/customers", data={
        "name": "Beta Inc",
        "slug": "beta",
    })
    assert resp.status_code == 200

    customer = (await db.list_admin_customers())[0]
    assert customer["prometheus_url"] is None
    assert customer["prometheus_token"] is None


@pytest.mark.asyncio
async def test_update_customer_keeps_existing_token(client, admin_app):
    """When updating with Prometheus URL but empty token, existing token is preserved."""
    app, db, crypto = admin_app
    token_enc = crypto.encrypt("original-token")
    cid = await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.com",
        prometheus_token=token_enc,
    )

    resp = await client.post("/admin/customers", data={
        "id": str(cid),
        "name": "Acme",
        "slug": "acme",
        "prometheus_url": "https://prom.acme.com",
        "prometheus_token": "",  # empty = keep existing
    })
    assert resp.status_code == 200

    customer = await db.get_admin_customer(cid)
    assert customer["prometheus_token"] == token_enc


@pytest.mark.asyncio
async def test_update_customer_clears_prometheus(client, admin_app):
    """When clearing Prometheus URL, token is also cleared."""
    app, db, crypto = admin_app
    cid = await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.com",
        prometheus_token=crypto.encrypt("tok"),
    )

    resp = await client.post("/admin/customers", data={
        "id": str(cid),
        "name": "Acme",
        "slug": "acme",
        "prometheus_url": "",
        "prometheus_token": "",
    })
    assert resp.status_code == 200

    customer = await db.get_admin_customer(cid)
    assert customer["prometheus_url"] is None
    assert customer["prometheus_token"] is None


@pytest.mark.asyncio
async def test_customer_edit_form_shows_prometheus(client, admin_app):
    app, db, crypto = admin_app
    cid = await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.com",
        prometheus_token=crypto.encrypt("tok"),
    )

    resp = await client.get(f"/admin/customers/{cid}/edit")
    assert resp.status_code == 200
    assert "prom.acme.com" in resp.text
    assert "leave blank to keep" in resp.text
