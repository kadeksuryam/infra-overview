"""Tests for inventory.reconciler — port of legacy tests/test_reconciler.py.

Imports point at the new module locations (`core.app_config`, `core.dtos`,
`inventory.reconciler`); test logic and expectations are unchanged.
"""
import pytest

from core.app_config import (
    AppConfig,
    ConnectorsConfig,
    CustomerConfig,
    ExternalServiceConfig,
    ProviderConfig,
    StaticHostConfig,
)
from core.dtos import (
    ConnectorResult,
    Container,
    DiscoveredResource,
    DiscoveredServer,
    HealthStatus,
    HostConfig,
)
from inventory.reconciler import group_by_provider, reconcile


@pytest.fixture
def config():
    return AppConfig(
        customers=[
            CustomerConfig(name="Test Co", slug="test-co", projects=["proj-a"]),
            CustomerConfig(name="Other Co", slug="other", projects=["proj-b"]),
        ],
        external_services=[
            ExternalServiceConfig(
                project="proj-a", platform="cloudflare", name="test.com", description="DNS"
            ),
        ],
        providers=[ProviderConfig(type="hetzner_cloud", name="proj-a", extras={})],
        static_hosts=[
            StaticHostConfig(
                hostname="static-1",
                project="proj-a",
                environment="prod",
                provider="proxmox",
                ip="10.0.0.5",
            ),
        ],
        infra_repo=None,
        connectors=ConnectorsConfig(),
    )


@pytest.fixture
def discovered_servers():
    return [
        DiscoveredServer(
            hostname="app-prod",
            provider="hetzner_cloud",
            provider_name="proj-a",
            project="proj-a",
            status="running",
            ip_public="1.2.3.4",
            ip_private="10.1.0.2",
            server_type="ccx23",
            location="fsn1",
            cost_monthly_eur=30.0,
        ),
        DiscoveredServer(
            hostname="app-demo",
            provider="hetzner_cloud",
            provider_name="proj-a",
            project="proj-a",
            status="off",
            ip_public="5.6.7.8",
            server_type="cx33",
            location="nbg1",
            cost_monthly_eur=15.0,
        ),
    ]


@pytest.fixture
def discovered_resources():
    return [
        DiscoveredResource(
            type="volume",
            name="data-vol",
            provider="hetzner_cloud",
            provider_name="proj-a",
            project="proj-a",
            details={"size_gb": 50},
            attached_to="app-prod",
        ),
        DiscoveredResource(
            type="network",
            name="app-net",
            provider="hetzner_cloud",
            provider_name="proj-a",
            project="proj-a",
            details={"ip_range": "10.1.0.0/16"},
        ),
    ]


@pytest.fixture
def host_configs():
    return [
        HostConfig(hostname="app-prod", project="proj-a", environment="prod", roles=["docker", "ssh"]),
        HostConfig(hostname="app-demo", project="proj-a", environment="demo", roles=["docker"]),
        HostConfig(hostname="static-1", project="proj-a", environment="prod", roles=["docker"]),
    ]


@pytest.fixture
def wg_peers():
    return {
        "app-prod": "10.10.100.1",
        "app-demo": "10.10.100.2",
        "static-1": "10.10.100.5",
    }


def test_basic_reconciliation(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    assert len(customers) == 2
    test_co = next(c for c in customers if c.slug == "test-co")
    assert len(test_co.projects) == 1
    proj_a = test_co.projects[0]
    assert proj_a.name == "proj-a"
    assert len(proj_a.servers) == 3


def test_server_enriched_with_hostcfg(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    app_prod = next(s for s in proj_a.servers if s.hostname == "app-prod")
    assert app_prod.project == "proj-a"
    assert app_prod.environment == "prod"
    assert app_prod.roles == ["docker", "ssh"]
    assert app_prod.ip_wireguard == "10.10.100.1"
    assert app_prod.ip_public == "1.2.3.4"
    assert app_prod.ip_private == "10.1.0.2"


def test_static_host_included(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    static = next(s for s in proj_a.servers if s.hostname == "static-1")
    assert static.provider == "proxmox"
    assert static.ip_private == "10.0.0.5"
    assert static.ip_wireguard == "10.10.100.5"
    assert static.roles == ["docker"]


def test_resource_attached_to_server(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    app_prod = next(s for s in proj_a.servers if s.hostname == "app-prod")
    assert len(app_prod.resources) == 1
    assert app_prod.resources[0].name == "data-vol"
    assert app_prod.resources[0].type == "volume"


def test_external_services_attached(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    assert len(proj_a.external_services) == 1
    assert proj_a.external_services[0].platform == "cloudflare"


def test_cost_totals(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    test_co = next(c for c in customers if c.slug == "test-co")
    proj_a = test_co.projects[0]
    assert proj_a.total_cost_monthly_eur == 45.0
    assert test_co.total_cost_monthly_eur == 45.0


def test_connector_results_merged(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    connector_results = [
        ConnectorResult(
            hostname="app-prod",
            containers=[
                Container(name="backend", image="app:latest", status="running"),
                Container(name="db", image="postgres:14", status="running"),
            ],
        ),
        ConnectorResult(
            hostname="app-prod",
            health_checks=[HealthStatus(source="healthcheck", name="/health", status="up")],
        ),
    ]
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, connector_results)
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    app_prod = next(s for s in proj_a.servers if s.hostname == "app-prod")
    assert len(app_prod.containers) == 2
    assert app_prod.containers[0].name == "backend"
    assert len(app_prod.health_checks) == 1
    assert app_prod.health_checks[0].status == "up"


def test_group_by_provider(config, discovered_servers, discovered_resources, host_configs, wg_peers):
    customers = reconcile(config, discovered_servers, discovered_resources, host_configs, wg_peers, [])
    by_provider = group_by_provider(customers)
    assert "hetzner_cloud" in by_provider
    assert "proxmox" in by_provider
    assert len(by_provider["hetzner_cloud"]) == 2
    assert len(by_provider["proxmox"]) == 1


def test_unconfigured_server_still_included(config, host_configs, wg_peers):
    servers = [
        DiscoveredServer(
            hostname="mystery-server",
            provider="hetzner_cloud",
            provider_name="proj-a",
            project="proj-a",
            status="running",
        ),
    ]
    customers = reconcile(config, servers, [], [], {}, [])
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    assert any(s.hostname == "mystery-server" for s in proj_a.servers)


def test_empty_discovered_still_has_static(config):
    customers = reconcile(config, [], [], [], {}, [])
    assert len(customers) == 2
    proj_a = next(c for c in customers if c.slug == "test-co").projects[0]
    assert len(proj_a.servers) == 1
    assert proj_a.servers[0].hostname == "static-1"
    other = next(c for c in customers if c.slug == "other")
    assert all(len(p.servers) == 0 for p in other.projects)


def _bare_cfg(static_hosts: list) -> AppConfig:
    return AppConfig(
        customers=[CustomerConfig(name="T", slug="t", projects=["p"])],
        external_services=[],
        providers=[],
        static_hosts=static_hosts,
        infra_repo=None,
        connectors=ConnectorsConfig(),
    )


def test_static_host_private_ip_detected():
    cfg = _bare_cfg(
        [
            StaticHostConfig(hostname="priv", project="p", environment="prod", provider="proxmox", ip="10.0.0.5"),
            StaticHostConfig(hostname="pub", project="p", environment="prod", provider="manual", ip="88.99.1.1"),
            StaticHostConfig(hostname="noip", project="p", environment="prod", provider="manual", ip=None),
        ]
    )
    customers = reconcile(cfg, [], [], [], {}, [])
    proj = customers[0].projects[0]
    priv = next(s for s in proj.servers if s.hostname == "priv")
    assert priv.ip_private == "10.0.0.5"
    assert priv.ip_public is None
    pub = next(s for s in proj.servers if s.hostname == "pub")
    assert pub.ip_public == "88.99.1.1"
    assert pub.ip_private is None
    noip = next(s for s in proj.servers if s.hostname == "noip")
    assert noip.ip_public is None
    assert noip.ip_private is None


def test_static_host_172_16_private_range():
    cfg = _bare_cfg(
        [
            StaticHostConfig(hostname="rfc1918", project="p", environment="prod", provider="manual", ip="172.16.0.1"),
            StaticHostConfig(hostname="rfc1918-high", project="p", environment="prod", provider="manual", ip="172.31.255.254"),
            StaticHostConfig(hostname="public-172", project="p", environment="prod", provider="manual", ip="172.15.0.1"),
            StaticHostConfig(hostname="public-172b", project="p", environment="prod", provider="manual", ip="172.32.0.1"),
            StaticHostConfig(hostname="rfc1918-192", project="p", environment="prod", provider="manual", ip="192.168.1.1"),
        ]
    )
    customers = reconcile(cfg, [], [], [], {}, [])
    proj = customers[0].projects[0]
    assert next(s for s in proj.servers if s.hostname == "rfc1918").ip_private == "172.16.0.1"
    assert next(s for s in proj.servers if s.hostname == "rfc1918-high").ip_private == "172.31.255.254"
    assert next(s for s in proj.servers if s.hostname == "public-172").ip_public == "172.15.0.1"
    assert next(s for s in proj.servers if s.hostname == "public-172b").ip_public == "172.32.0.1"
    assert next(s for s in proj.servers if s.hostname == "rfc1918-192").ip_private == "192.168.1.1"


def test_connector_results_containers_merged():
    cfg = _bare_cfg([])
    servers = [
        DiscoveredServer(hostname="srv", provider="hetzner_cloud", provider_name="p", project="p", status="running"),
    ]
    results = [
        ConnectorResult(hostname="srv", containers=[Container(name="web", image="nginx:1", status="running")]),
        ConnectorResult(hostname="srv", containers=[Container(name="db", image="postgres:16", status="running")]),
    ]
    customers = reconcile(cfg, servers, [], [], {}, results)
    srv = customers[0].projects[0].servers[0]
    assert {c.name for c in srv.containers} == {"web", "db"}


def test_resource_attached_by_provider_id():
    cfg = _bare_cfg([])
    servers = [
        DiscoveredServer(
            hostname="web-server-1",
            provider="hetzner_cloud",
            provider_name="p",
            project="p",
            status="running",
            provider_id="12345678",
        ),
    ]
    resources = [
        DiscoveredResource(
            type="volume",
            name="data-vol",
            provider="hetzner_cloud",
            provider_name="p",
            project="p",
            attached_to="12345678",
        ),
    ]
    customers = reconcile(cfg, servers, resources, [], {}, [])
    srv = customers[0].projects[0].servers[0]
    assert len(srv.resources) == 1
    assert srv.resources[0].name == "data-vol"
