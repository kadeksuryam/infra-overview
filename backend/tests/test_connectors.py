"""Sync smoke tests for connectors.* — verifies the async→sync ports.

Each port preserves the legacy module's wire format and IP→hostname mapping
exactly. The legacy connector tests are 1000+ lines combined; this file
covers the critical paths to prove the conversions work. Full ports come in
a follow-up before final cutover.
"""
import httpx
import pytest
import respx

from connectors.healthcheck import HealthcheckConnector
from connectors.hostcfg import HostcfgCollector
from connectors.probe_collector import ProbeCollector, _extract_host
from connectors.uptime_kuma import UptimeKumaConnector
from core.app_config import (
    HealthcheckConfig,
    HealthcheckEndpoint,
    PrometheusConfig,
    UptimeKumaConfig,
)
from core.dtos import Server


# --------------------------------------------------------------------------
# ProbeCollector
# --------------------------------------------------------------------------

def test_extract_host_url():
    assert _extract_host("http://10.0.0.1:8080/health") == "10.0.0.1"


def test_extract_host_hostport():
    assert _extract_host("10.0.0.2:5432") == "10.0.0.2"


def test_extract_host_bare():
    assert _extract_host("10.0.0.3") == "10.0.0.3"


def test_probe_collector_no_url():
    pc = ProbeCollector(PrometheusConfig(enabled=True, url=None))
    assert pc.collect_all([Server(hostname="x", provider="hetzner_cloud")]) == []


@respx.mock
def test_probe_collector_happy_path():
    pc = ProbeCollector(
        PrometheusConfig(enabled=True, url="http://prom:9090", timeout_seconds=10)
    )
    server = Server(
        hostname="app-prod",
        provider="hetzner_cloud",
        ip_public="1.2.3.4",
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [
                        {
                            "metric": {
                                "instance": "1.2.3.4:80",
                                "job": "blackbox",
                                "module": "http_2xx",
                            },
                            "value": [1700000000, "1"],
                        }
                    ]
                },
            },
        )
    )
    respx.get(
        "http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}
    ).mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "result": [
                        {
                            "metric": {"instance": "1.2.3.4:80", "job": "blackbox"},
                            "value": [1700000000, "0.123"],
                        }
                    ]
                },
            },
        )
    )

    results = pc.collect_all([server])
    assert len(results) == 1
    r = results[0]
    assert r.hostname == "app-prod"
    assert len(r.health_checks) == 1
    hs = r.health_checks[0]
    assert hs.status == "up"
    assert hs.check_type == "http_2xx"
    assert hs.response_time_ms == 123


# --------------------------------------------------------------------------
# UptimeKumaConnector
# --------------------------------------------------------------------------

@respx.mock
def test_uptime_kuma_fetch_monitors():
    cfg = UptimeKumaConfig(enabled=True, url="http://uk.local", api_key="t")
    c = UptimeKumaConnector(cfg)

    respx.get("http://uk.local/api/status-page/default").mock(
        return_value=httpx.Response(
            200,
            json={
                "publicGroupList": [
                    {
                        "monitorList": [
                            {
                                "name": "app-prod-http",
                                "status": 1,
                                "url": "https://app/",
                                "avgPing": 42,
                                "tags": [{"name": "hostname", "value": "app-prod"}],
                            },
                            {
                                "name": "app-demo-http",
                                "status": 0,
                                "tags": [],
                            },
                        ]
                    }
                ]
            },
        )
    )

    monitors = c.fetch_monitors()
    assert "app-prod" in monitors
    assert monitors["app-prod"][0].status == "up"
    assert monitors["app-prod"][0].response_time_ms == 42
    # Falls back to monitor name when no hostname tag
    assert "app-demo-http" in monitors
    assert monitors["app-demo-http"][0].status == "down"


# --------------------------------------------------------------------------
# HealthcheckConnector
# --------------------------------------------------------------------------

@respx.mock
def test_healthcheck_status_codes():
    cfg = HealthcheckConfig(
        enabled=True,
        timeout_seconds=5,
        endpoints=[
            HealthcheckEndpoint(hostname="app", url="http://app/health"),
            HealthcheckEndpoint(hostname="app", url="http://app/down", expected_status=200),
            HealthcheckEndpoint(hostname="app", url="http://app/degraded", expected_status=200),
        ],
    )
    c = HealthcheckConnector(cfg)
    respx.get("http://app/health").mock(return_value=httpx.Response(200))
    respx.get("http://app/down").mock(return_value=httpx.Response(503))
    respx.get("http://app/degraded").mock(return_value=httpx.Response(404))

    server = Server(hostname="app", provider="manual")
    result = c.collect(server)
    statuses = {hs.url: hs.status for hs in result.health_checks}
    assert statuses["http://app/health"] == "up"
    assert statuses["http://app/down"] == "down"
    assert statuses["http://app/degraded"] == "degraded"


def test_healthcheck_can_handle_only_known_hosts():
    cfg = HealthcheckConfig(
        enabled=True,
        endpoints=[HealthcheckEndpoint(hostname="known", url="http://x/")],
    )
    c = HealthcheckConnector(cfg)
    assert c.can_handle(Server(hostname="known", provider="manual"))
    assert not c.can_handle(Server(hostname="unknown", provider="manual"))


# --------------------------------------------------------------------------
# HostcfgCollector
# --------------------------------------------------------------------------

def test_hostcfg_collector_walks_directory(tmp_path):
    (tmp_path / "proj-a" / "prod" / "host-1").mkdir(parents=True)
    (tmp_path / "proj-a" / "prod" / "host-1" / "host_roles.yml").write_text(
        "- docker\n- ssh\n"
    )
    (tmp_path / "proj-a" / "demo" / "host-2").mkdir(parents=True)
    (tmp_path / "proj-a" / "demo" / "host-2" / "host_roles.yml").write_text(
        "roles:\n  - postgres\n"
    )
    # Hidden dir should be skipped
    (tmp_path / ".git").mkdir()

    collector = HostcfgCollector(tmp_path)
    hosts = collector.collect_hosts()
    assert len(hosts) == 2
    by_name = {h.hostname: h for h in hosts}
    assert by_name["host-1"].project == "proj-a"
    assert by_name["host-1"].environment == "prod"
    assert by_name["host-1"].roles == ["docker", "ssh"]
    assert by_name["host-2"].roles == ["postgres"]


def test_hostcfg_collector_peers(tmp_path):
    peers_file = tmp_path / "peers.yml"
    peers_file.write_text(
        "peers:\n"
        "  - name: host-1\n"
        "    ip: 10.10.0.1\n"
        "  - hostname: host-2\n"
        "    allowed_ips: 10.10.0.2/32\n"
    )
    collector = HostcfgCollector(tmp_path)
    mapping = collector.collect_peers(peers_file)
    assert mapping == {"host-1": "10.10.0.1", "host-2": "10.10.0.2"}
