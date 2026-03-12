import json

import pytest
from cryptography.fernet import Fernet

from app.config import (
    AppConfig, ConnectorsConfig, CustomerConfig, ExternalServiceConfig,
    GrafanaConfig, HealthcheckConfig, HealthcheckEndpoint, InfraRepoConfig,
    NodeMetricsConfig, PrometheusConfig, ProviderConfig, StaticHostConfig,
)
from app.crypto import Crypto
from app.db import Database
from app.models import Customer, ExternalService, OptimizationSuggestion, Project, Server, ServerTypeInfo, TrendResult, UtilizationSummary


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "test.db")
    await database.connect()
    yield database
    await database.close()


def make_customers():
    return [
        Customer(
            name="Test Co",
            slug="test-co",
            projects=[
                Project(
                    name="proj-a",
                    customer="test-co",
                    servers=[
                        Server(hostname="app-prod", provider="hetzner_cloud", status="running", cost_monthly_eur=30.0),
                    ],
                    external_services=[
                        ExternalService(name="test.com", platform="cloudflare", description="DNS"),
                    ],
                    total_cost_monthly_eur=30.0,
                ),
            ],
            total_cost_monthly_eur=30.0,
        ),
    ]


@pytest.mark.asyncio
async def test_store_and_load(db):
    customers = make_customers()
    await db.store_customers(customers)
    loaded = await db.load_customers()
    assert len(loaded) == 1
    assert loaded[0].slug == "test-co"
    assert loaded[0].name == "Test Co"
    assert len(loaded[0].projects) == 1
    assert loaded[0].projects[0].servers[0].hostname == "app-prod"


@pytest.mark.asyncio
async def test_store_overwrites(db):
    customers = make_customers()
    await db.store_customers(customers)
    # Update cost
    customers[0].total_cost_monthly_eur = 50.0
    await db.store_customers(customers)
    loaded = await db.load_customers()
    assert len(loaded) == 1
    assert loaded[0].total_cost_monthly_eur == 50.0


@pytest.mark.asyncio
async def test_load_empty(db):
    loaded = await db.load_customers()
    assert loaded == []


@pytest.mark.asyncio
async def test_get_last_updated(db):
    assert await db.get_last_updated() is None
    await db.store_customers(make_customers())
    last = await db.get_last_updated()
    assert last is not None


@pytest.mark.asyncio
async def test_collection_run_lifecycle(db):
    run_id = await db.log_collection_run("running")
    assert run_id > 0
    await db.finish_collection_run(run_id, "completed")
    # Just verify it doesn't crash


@pytest.mark.asyncio
async def test_collection_run_with_errors(db):
    run_id = await db.log_collection_run("running")
    await db.finish_collection_run(run_id, "completed_with_errors", ["error1", "error2"])


@pytest.mark.asyncio
async def test_external_services_round_trip(db):
    customers = make_customers()
    await db.store_customers(customers)
    loaded = await db.load_customers()
    es = loaded[0].projects[0].external_services
    assert len(es) == 1
    assert es[0].platform == "cloudflare"
    assert es[0].name == "test.com"


# --- is_seeded / seed_from_config ---

@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


def make_full_config():
    return AppConfig(
        customers=[
            CustomerConfig(name="Acme Corp", slug="acme", projects=["acme-app"]),
            CustomerConfig(name="Internal", slug="internal", projects=["infra"]),
        ],
        external_services=[
            ExternalServiceConfig(project="acme-app", platform="cloudflare",
                                   name="acme.com", description="CDN", cost_monthly_eur=0),
        ],
        providers=[
            ProviderConfig(type="hetzner_cloud", name="acme-app",
                           extras={"token_env": "FAKE_TOKEN"}),
        ],
        static_hosts=[
            StaticHostConfig(hostname="on-prem-1", project="infra",
                              environment="prod", provider="proxmox", ip="10.0.0.1"),
        ],
        infra_repo=InfraRepoConfig(url="git@example.com:test/infra.git"),
        connectors=ConnectorsConfig(
            prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
            node_metrics=NodeMetricsConfig(enabled=True),
            healthchecks=HealthcheckConfig(enabled=True, endpoints=[
                HealthcheckEndpoint(hostname="srv", url="http://10.0.0.1/health"),
            ]),
        ),
        poll_interval_seconds=60,
        database_path="/tmp/test.db",
    )


@pytest.mark.asyncio
async def test_is_seeded_empty(db):
    assert await db.is_seeded() is False


@pytest.mark.asyncio
async def test_is_seeded_after_seed(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    assert await db.is_seeded() is True


@pytest.mark.asyncio
async def test_seed_creates_customers(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    customers = await db.list_admin_customers()
    assert len(customers) == 2
    slugs = {c["slug"] for c in customers}
    assert slugs == {"acme", "internal"}


@pytest.mark.asyncio
async def test_seed_creates_static_hosts(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    hosts = await db.list_admin_static_hosts()
    assert len(hosts) == 1
    assert hosts[0]["hostname"] == "on-prem-1"
    assert hosts[0]["customer_slug"] == "internal"


@pytest.mark.asyncio
async def test_seed_creates_external_services(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    services = await db.list_admin_external_services()
    assert len(services) == 1
    assert services[0]["name"] == "acme.com"
    assert services[0]["customer_slug"] == "acme"


@pytest.mark.asyncio
async def test_seed_creates_providers_disabled_without_env(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    providers = await db.list_admin_providers()
    assert len(providers) == 1
    assert providers[0]["name"] == "acme-app"
    # Without env var set, provider should be disabled
    assert providers[0]["enabled"] == 0


@pytest.mark.asyncio
async def test_seed_applies_connectors_to_customers(db, crypto):
    """Seeding should apply connector config from config.yaml to each customer."""
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    customers = await db.list_admin_customers()
    acme = next(c for c in customers if c["slug"] == "acme")
    assert acme["prometheus_url"] == "http://prom:9090"
    assert acme["node_exporter_port"] == 9100


# --- build_app_config_from_db ---

@pytest.mark.asyncio
async def test_build_app_config_from_db(db, crypto):
    config = make_full_config()
    await db.seed_from_config(config, crypto)

    bootstrap = AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=config.infra_repo,
        connectors=ConnectorsConfig(),
        poll_interval_seconds=60,
        database_path="/tmp/test.db",
    )

    built = await db.build_app_config_from_db(crypto, bootstrap)

    # Customers
    assert len(built.customers) == 2
    acme = next(c for c in built.customers if c.slug == "acme")
    assert "acme-app" in acme.projects

    # Static hosts
    assert len(built.static_hosts) == 1
    assert built.static_hosts[0].hostname == "on-prem-1"

    # External services
    assert len(built.external_services) == 1
    assert built.external_services[0].name == "acme.com"

    # Connectors are per-customer now (global config is empty)
    assert built.connectors.prometheus.enabled is False

    # Bootstrap settings preserved
    assert built.infra_repo is not None
    assert built.poll_interval_seconds == 60


@pytest.mark.asyncio
async def test_build_app_config_derives_projects_from_static_hosts(db, crypto):
    """Static hosts with customer_slug should add their project to the customer."""
    await db.create_admin_customer("Test", "test")
    await db.create_admin_static_host("host-1", "proj-x", "prod", "proxmox", None, customer_slug="test")

    bootstrap = AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=None, connectors=ConnectorsConfig(),
    )
    built = await db.build_app_config_from_db(crypto, bootstrap)

    test_customer = next(c for c in built.customers if c.slug == "test")
    assert "proj-x" in test_customer.projects


@pytest.mark.asyncio
async def test_build_app_config_derives_projects_from_ext_services(db, crypto):
    """External services with customer_slug should add their project to the customer."""
    await db.create_admin_customer("Test", "test")
    await db.create_admin_external_service("proj-y", "sentry", "sentry", None, None, None, customer_slug="test")

    bootstrap = AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=None, connectors=ConnectorsConfig(),
    )
    built = await db.build_app_config_from_db(crypto, bootstrap)

    test_customer = next(c for c in built.customers if c.slug == "test")
    assert "proj-y" in test_customer.projects


# --- prune_collection_runs ---

@pytest.mark.asyncio
async def test_prune_collection_runs(db):
    for _ in range(10):
        run_id = await db.log_collection_run("running")
        await db.finish_collection_run(run_id, "completed")

    await db.prune_collection_runs(keep=3)

    count = await db._fetchval("SELECT COUNT(*) FROM collection_runs")
    assert count == 3


@pytest.mark.asyncio
async def test_update_admin_provider_name_only(db, crypto):
    """Updating only name should not clear credentials."""
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    providers = await db.list_admin_providers()
    pid = providers[0]["id"]

    original = await db.get_admin_provider(pid)
    await db.update_admin_provider(pid, name="new-name")

    updated = await db.get_admin_provider(pid)
    assert updated["name"] == "new-name"
    assert updated["credentials"] == original["credentials"]


@pytest.mark.asyncio
async def test_update_admin_provider_clear_customer_slug(db, crypto):
    """Setting customer_slug=None should clear it, not be ignored."""
    config = make_full_config()
    await db.seed_from_config(config, crypto)
    providers = await db.list_admin_providers()
    pid = providers[0]["id"]

    await db.update_admin_provider(pid, customer_slug=None)
    updated = await db.get_admin_provider(pid)
    assert updated["customer_slug"] is None


@pytest.mark.asyncio
async def test_store_and_load_server_types(db):
    types = [
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, disk_gb=40, cost_monthly=4.59),
        ServerTypeInfo(name="cx32", provider="hetzner_cloud", cpu_cores=4, ram_gb=8.0, disk_gb=80, cost_monthly=8.98),
    ]
    await db.store_server_types(types)
    loaded = await db.load_server_types()
    assert len(loaded) == 2
    assert loaded[0].name in ("cx22", "cx32")

    # Filter by provider
    loaded_hc = await db.load_server_types(provider="hetzner_cloud")
    assert len(loaded_hc) == 2
    loaded_aws = await db.load_server_types(provider="aws")
    assert len(loaded_aws) == 0


@pytest.mark.asyncio
async def test_store_and_load_utilization(db):
    util = {
        "app-prod": UtilizationSummary(cpu_avg_7d=15.0, ram_avg_7d=40.0),
        "app-demo": UtilizationSummary(cpu_avg_7d=80.0, ram_avg_7d=60.0),
    }
    await db.store_utilization(util)

    loaded = await db.load_utilization()
    assert len(loaded) == 2
    assert loaded["app-prod"].cpu_avg_7d == 15.0

    # Filter by hostname
    loaded_single = await db.load_utilization(hostname="app-prod")
    assert len(loaded_single) == 1
    assert "app-prod" in loaded_single


@pytest.mark.asyncio
async def test_store_and_load_optimizations(db):
    suggestions = [
        OptimizationSuggestion(
            server_hostname="app-prod",
            type="downgrade",
            severity="info",
            current_type="cx32",
            suggested_type="cx22",
            current_cost=8.98,
            suggested_cost=4.59,
            savings_monthly=4.39,
            reason="CPU avg 12% over 30 days",
        ),
    ]
    await db.store_optimizations(suggestions)

    loaded = await db.load_optimizations()
    assert len(loaded) == 1
    assert loaded[0].server_hostname == "app-prod"
    assert loaded[0].savings_monthly == 4.39

    # Filter by hostname
    loaded_single = await db.load_optimizations(hostname="app-prod")
    assert len(loaded_single) == 1
    loaded_none = await db.load_optimizations(hostname="nonexistent")
    assert len(loaded_none) == 0


@pytest.mark.asyncio
async def test_prune_collection_runs_fewer_than_keep(db):
    for _ in range(2):
        run_id = await db.log_collection_run("running")
        await db.finish_collection_run(run_id, "completed")

    await db.prune_collection_runs(keep=100)

    count = await db._fetchval("SELECT COUNT(*) FROM collection_runs")
    assert count == 2


# --- Database corruption resilience ---

@pytest.mark.asyncio
async def test_load_customers_corrupted_json(db):
    """Corrupted JSON in customer cache should be skipped, not crash."""
    await db._execute(
        "INSERT INTO customers (slug, data, updated_at) VALUES ($1, $2, $3)",
        "bad", "not valid json {{{", "2025-01-01",
    )
    loaded = await db.load_customers()
    assert len(loaded) == 0  # corrupted row skipped


@pytest.mark.asyncio
async def test_load_customers_mixed_valid_and_corrupt(db):
    """Valid customers should still load even if some rows are corrupted."""
    customers = make_customers()
    await db.store_customers(customers)
    # Insert a corrupt row
    await db._execute(
        "INSERT INTO customers (slug, data, updated_at) VALUES ($1, $2, $3)",
        "corrupt", "{invalid json", "2025-01-01",
    )
    loaded = await db.load_customers()
    assert len(loaded) == 1
    assert loaded[0].slug == "test-co"


@pytest.mark.asyncio
async def test_load_utilization_corrupted_json(db):
    """Corrupted utilization data should be skipped."""
    await db._execute(
        "INSERT INTO cached_utilization (hostname, data, updated_at) VALUES ($1, $2, $3)",
        "bad-host", "not json", "2025-01-01",
    )
    loaded = await db.load_utilization()
    assert "bad-host" not in loaded


@pytest.mark.asyncio
async def test_load_optimizations_corrupted_json(db):
    """Corrupted optimization data should be skipped."""
    await db._execute(
        "INSERT INTO cached_optimizations (server_hostname, data, updated_at) VALUES ($1, $2, $3)",
        "bad-host", "broken", "2025-01-01",
    )
    loaded = await db.load_optimizations()
    assert len(loaded) == 0


@pytest.mark.asyncio
async def test_store_and_load_trends(db):
    trends = [
        TrendResult(
            hostname="app-prod", metric="cpu", weeks=12,
            slope_per_week=1.5, current_value=45.0,
            predicted_4w=51.0, predicted_12w=63.0,
            r_squared=0.85,
        ),
        TrendResult(
            hostname="app-prod", metric="ram", weeks=12,
            slope_per_week=0.8, current_value=60.0,
            predicted_4w=63.2, predicted_12w=69.6,
            r_squared=0.72,
        ),
        TrendResult(
            hostname="app-demo", metric="cpu", weeks=8,
            slope_per_week=3.0, current_value=75.0,
            predicted_4w=87.0, predicted_12w=100.0,
            r_squared=0.91, alert="capacity_warning",
        ),
    ]
    await db.store_trends(trends)

    # Load all
    loaded = await db.load_trends()
    assert len(loaded) == 3

    # Filter by hostname
    loaded_prod = await db.load_trends(hostname="app-prod")
    assert len(loaded_prod) == 2
    assert all(t.hostname == "app-prod" for t in loaded_prod)

    loaded_demo = await db.load_trends(hostname="app-demo")
    assert len(loaded_demo) == 1
    assert loaded_demo[0].alert == "capacity_warning"

    loaded_none = await db.load_trends(hostname="nonexistent")
    assert len(loaded_none) == 0


@pytest.mark.asyncio
async def test_store_trends_upserts(db):
    """Storing trends for the same hostname+metric should overwrite."""
    t1 = TrendResult(
        hostname="srv-1", metric="cpu", weeks=6,
        slope_per_week=1.0, current_value=30.0,
        predicted_4w=34.0, predicted_12w=42.0, r_squared=0.5,
    )
    await db.store_trends([t1])

    t2 = TrendResult(
        hostname="srv-1", metric="cpu", weeks=8,
        slope_per_week=2.0, current_value=40.0,
        predicted_4w=48.0, predicted_12w=64.0, r_squared=0.7,
    )
    await db.store_trends([t2])

    loaded = await db.load_trends(hostname="srv-1")
    assert len(loaded) == 1
    assert loaded[0].weeks == 8
    assert loaded[0].slope_per_week == 2.0


@pytest.mark.asyncio
async def test_load_trends_corrupted_json(db):
    """Corrupted trend data should be skipped."""
    await db._execute(
        "INSERT INTO cached_trends (hostname, metric, data, updated_at) VALUES ($1, $2, $3, $4)",
        "bad-host", "cpu", "not json", "2025-01-01",
    )
    loaded = await db.load_trends()
    assert len(loaded) == 0


@pytest.mark.asyncio
async def test_customer_prometheus_fields(db):
    """Create/update customer with Prometheus URL and token."""
    crypto = Crypto(key=Fernet.generate_key())
    token_encrypted = crypto.encrypt("my-prom-token")

    cid = await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.example.com",
        prometheus_token=token_encrypted,
    )

    customer = await db.get_admin_customer(cid)
    assert customer["prometheus_url"] == "https://prom.acme.example.com"
    assert customer["prometheus_token"] == token_encrypted

    # Verify listed as well
    customers = await db.list_admin_customers()
    assert len(customers) == 1
    assert customers[0]["prometheus_url"] == "https://prom.acme.example.com"


@pytest.mark.asyncio
async def test_load_customer_connectors_map(db):
    """load_customer_connectors_map returns ConnectorsConfig per customer."""
    crypto = Crypto(key=Fernet.generate_key())
    token_enc = crypto.encrypt("tok-123")

    # Customer with Prometheus
    await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.com",
        prometheus_token=token_enc,
    )
    # Customer without connectors
    await db.create_admin_customer("Beta", "beta")

    cmap = await db.load_customer_connectors_map(crypto)
    assert "acme" in cmap
    assert "beta" in cmap

    acme_cfg = cmap["acme"]
    assert acme_cfg.prometheus.enabled is True
    assert acme_cfg.prometheus.url == "https://prom.acme.com"
    assert acme_cfg.prometheus.token == "tok-123"

    beta_cfg = cmap["beta"]
    assert beta_cfg.prometheus.enabled is False


@pytest.mark.asyncio
async def test_load_customer_connectors_map_no_token(db):
    """Customer with Prometheus URL but no token should still have prometheus enabled."""
    crypto = Crypto(key=Fernet.generate_key())

    await db.create_admin_customer(
        "Acme", "acme",
        prometheus_url="https://prom.acme.com",
        prometheus_token=None,
    )

    cmap = await db.load_customer_connectors_map(crypto)
    assert cmap["acme"].prometheus.enabled is True
    assert cmap["acme"].prometheus.token is None


@pytest.mark.asyncio
async def test_update_customer_connector_fields(db):
    """Update customer connector fields."""
    crypto = Crypto(key=Fernet.generate_key())

    cid = await db.create_admin_customer("Acme", "acme")
    customer = await db.get_admin_customer(cid)
    assert customer["prometheus_url"] is None

    await db.update_admin_customer(
        cid, "Acme", "acme",
        prometheus_url="https://prom.new.com",
        prometheus_token=crypto.encrypt("new-token"),
    )

    customer = await db.get_admin_customer(cid)
    assert customer["prometheus_url"] == "https://prom.new.com"
    assert customer["prometheus_token"] is not None


@pytest.mark.asyncio
async def test_operations_on_closed_db(tmp_path):
    """Operations on a closed/None db should return safe defaults."""
    database = Database(tmp_path / "closed.db")
    # Don't connect - _db is None
    assert await database.load_customers() == []
    assert await database.get_last_updated() is None
    assert await database.load_server_types() == []
    assert await database.load_utilization() == {}
    assert await database.load_optimizations() == []
    assert await database.load_trends() == []
