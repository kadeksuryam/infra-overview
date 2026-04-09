"""Repository smoke tests — covers each repo module's happy path against a
real Postgres test database via pytest-django."""
import pytest
from cryptography.fernet import Fernet

from admin_panel import repositories as admin_repo
from analytics import repositories as analytics_repo
from core.crypto import Crypto
from core.dtos import (
    CustomerDTO,
    OptimizationSuggestion,
    ServerTypeInfo,
    TrendResult,
    UtilizationSummary,
)
from health import repositories as health_repo
from inventory import repositories as inv_repo

pytestmark = pytest.mark.django_db


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


# ---------------------------------------------------------------------------
# admin_panel
# ---------------------------------------------------------------------------


def test_admin_customer_crud():
    cid = admin_repo.create_admin_customer(
        name="Acme",
        slug="acme",
        prometheus_url="http://prom.example/",
    )
    assert cid > 0
    rows = admin_repo.list_admin_customers()
    assert len(rows) == 1
    assert rows[0]["slug"] == "acme"
    assert rows[0]["prometheus_url"] == "http://prom.example/"

    admin_repo.update_admin_customer(cid, name="Acme Corp", slug="acme")
    assert admin_repo.get_admin_customer(cid)["name"] == "Acme Corp"

    admin_repo.delete_admin_customer(cid)
    assert admin_repo.list_admin_customers() == []


def test_admin_provider_encrypt_decrypt(crypto):
    encrypted = crypto.encrypt('{"token": "secret-abc"}')
    pid = admin_repo.create_admin_provider(
        ptype="hetzner_cloud",
        name="acme-prod",
        encrypted_creds=encrypted,
        customer_slug="acme",
    )
    assert pid > 0

    configs = admin_repo.load_admin_provider_configs(crypto)
    assert len(configs) == 1
    cfg = configs[0]
    assert cfg.type == "hetzner_cloud"
    assert cfg.name == "acme-prod"
    assert cfg.extras == {"token": "secret-abc"}

    map_ = admin_repo.get_admin_provider_customer_map()
    assert map_ == {"acme-prod": "acme"}


def test_load_customer_connectors_map_decrypts_tokens(crypto):
    encrypted = crypto.encrypt("prom-secret-token")
    admin_repo.create_admin_customer(
        name="Acme",
        slug="acme",
        prometheus_url="http://prom/",
        prometheus_token=encrypted,
        grafana_url="http://grafana/",
    )
    out = admin_repo.load_customer_connectors_map(crypto)
    assert "acme" in out
    cfg = out["acme"]
    assert cfg.prometheus.enabled
    assert cfg.prometheus.token == "prom-secret-token"
    assert cfg.grafana.url == "http://grafana/"


def test_static_host_crud():
    hid = admin_repo.create_admin_static_host(
        hostname="proxmox-1",
        customer_slug="acme",
        project="infra",
        environment="prod",
        provider="proxmox",
        ip="10.0.0.10",
        cost_monthly=42.5,
    )
    assert hid > 0
    assert len(admin_repo.list_admin_static_hosts()) == 1

    admin_repo.update_admin_static_host(hid, cost_monthly=50.0)
    assert admin_repo.get_admin_static_host(hid)["cost_monthly"] == 50.0

    admin_repo.delete_admin_static_host(hid)
    assert admin_repo.list_admin_static_hosts() == []


def test_external_service_crud():
    sid = admin_repo.create_admin_external_service(
        customer_slug="acme",
        project="infra",
        platform="cloudflare",
        name="dns",
        cost_monthly_eur=20.0,
    )
    assert len(admin_repo.list_admin_external_services()) == 1
    admin_repo.delete_admin_external_service(sid)


def test_cost_override_upsert_and_lookup():
    admin_repo.upsert_cost_override("auction-srv-1", 19.99, "Hetzner auction")
    admin_repo.upsert_cost_override("auction-srv-2", 25.50)
    assert len(admin_repo.list_cost_overrides()) == 2

    overrides_map = analytics_repo.load_cost_overrides_map()
    assert overrides_map == {"auction-srv-1": 19.99, "auction-srv-2": 25.50}

    admin_repo.upsert_cost_override("auction-srv-1", 22.00)  # update existing
    assert (
        admin_repo.get_cost_override("auction-srv-1")["cost_monthly_eur"] == 22.00
    )


def test_server_type_catalog_upsert_and_filter():
    admin_repo.upsert_server_type(
        ServerTypeInfo(
            name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, cost_monthly=4.0
        )
    )
    admin_repo.upsert_server_type(
        ServerTypeInfo(
            name="ax41", provider="hetzner_robot", cpu_cores=8, ram_gb=64.0, cost_monthly=39.0
        )
    )

    all_types = admin_repo.list_server_types()
    assert len(all_types) == 2
    hc_only = admin_repo.list_server_types(provider="hetzner_cloud")
    assert len(hc_only) == 1
    assert hc_only[0].name == "cx22"


# ---------------------------------------------------------------------------
# inventory
# ---------------------------------------------------------------------------


def test_customer_blob_round_trip():
    customers = [
        CustomerDTO(name="Acme", slug="acme", projects=[], total_cost_monthly_eur=100.0),
        CustomerDTO(name="Bigco", slug="bigco", projects=[]),
    ]
    inv_repo.store_customers(customers)
    loaded = inv_repo.load_customers()
    assert len(loaded) == 2
    by_slug = {c.slug: c for c in loaded}
    assert by_slug["acme"].name == "Acme"
    assert by_slug["acme"].total_cost_monthly_eur == 100.0


def test_collection_run_lifecycle():
    # Order-independent — clear any rows leaked from concurrent-thread tests
    # in test_scheduler.py whose writes commit outside the test transaction.
    inv_repo.CollectionRun.objects.all().delete()

    rid = inv_repo.start_collection_run()
    assert rid > 0
    inv_repo.finish_collection_run(rid, "completed")

    # Pruning leaves recent runs intact
    for _ in range(5):
        rid2 = inv_repo.start_collection_run()
        inv_repo.finish_collection_run(rid2, "completed")
    pruned = inv_repo.prune_collection_runs(keep=3)
    assert pruned == 3


# ---------------------------------------------------------------------------
# health
# ---------------------------------------------------------------------------


def test_health_history_and_uptime_compute():
    checks = [
        {
            "hostname": "app-1",
            "check_name": "http",
            "check_type": "http_2xx",
            "status": "up",
            "response_time_ms": 50,
        },
        {
            "hostname": "app-1",
            "check_name": "http",
            "check_type": "http_2xx",
            "status": "up",
        },
        {
            "hostname": "app-1",
            "check_name": "http",
            "check_type": "http_2xx",
            "status": "down",
        },
    ]
    health_repo.insert_health_checks("acme", checks)
    assert health_repo.get_last_status("app-1", "http") == "down"

    uptime = health_repo.compute_uptime("app-1", "http")
    # 2 of 3 up → 66.67%
    assert uptime["uptime_24h"] == round(2 / 3 * 100, 2)
    assert uptime["total_checks_24h"] == 3


def test_incident_open_close():
    from datetime import datetime, timezone

    started = datetime.now(timezone.utc)
    inc_id = health_repo.open_incident(
        customer_slug="acme",
        hostname="app-1",
        check_name="http",
        check_type="http_2xx",
        started_at=started,
        previous_status="up",
        incident_status="down",
    )
    assert inc_id > 0
    assert len(health_repo.get_open_incidents("acme")) == 1
    open_incident = health_repo.get_open_incident_for_check("app-1", "http")
    assert open_incident["id"] == inc_id

    health_repo.close_incident(inc_id, datetime.now(timezone.utc), 60)
    assert health_repo.get_open_incidents("acme") == []
    recent = health_repo.get_recent_incidents("app-1")
    assert len(recent) == 1
    assert recent[0]["duration_seconds"] == 60


# ---------------------------------------------------------------------------
# analytics
# ---------------------------------------------------------------------------


def test_utilization_round_trip():
    util = {"app-1": UtilizationSummary(cpu_avg_7d=45.0, ram_avg_7d=60.0)}
    analytics_repo.store_utilization(util)
    loaded = analytics_repo.load_utilization()
    assert "app-1" in loaded
    assert loaded["app-1"].cpu_avg_7d == 45.0


def test_optimization_replace_all_semantics():
    analytics_repo.store_optimizations(
        [
            OptimizationSuggestion(
                server_hostname="app-1", type="downgrade", severity="info", reason="x"
            ),
            OptimizationSuggestion(
                server_hostname="app-2", type="upgrade", severity="warning", reason="y"
            ),
        ]
    )
    assert len(analytics_repo.load_optimizations()) == 2

    # Calling again with one suggestion replaces the lot.
    analytics_repo.store_optimizations(
        [
            OptimizationSuggestion(
                server_hostname="app-3", type="resize_disk", severity="info", reason="z"
            )
        ]
    )
    loaded = analytics_repo.load_optimizations()
    assert len(loaded) == 1
    assert loaded[0].server_hostname == "app-3"


def test_trends_round_trip():
    analytics_repo.store_trends(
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
            )
        ]
    )
    loaded = analytics_repo.load_trends("app-1")
    assert len(loaded) == 1
    assert loaded[0].slope_per_week == 2.0
    assert analytics_repo.get_trends_updated_at("app-1") is not None
