"""Tests for ProbeCollector — blackbox_exporter probe results from Prometheus."""
import pytest
import httpx
import respx

from app.config import PrometheusConfig
from app.connectors.probe import ProbeCollector, _extract_host
from app.models import Server


def _make_server(hostname="app-prod", ip_public="10.0.0.1", ip_private=None, ip_wireguard=None):
    return Server(
        hostname=hostname, provider="hetzner_cloud",
        ip_public=ip_public, ip_private=ip_private, ip_wireguard=ip_wireguard,
    )


def _prom_response(results):
    """Build a Prometheus instant query response."""
    return httpx.Response(200, json={
        "status": "success",
        "data": {"resultType": "vector", "result": results},
    })


class TestExtractHost:
    def test_http_url(self):
        assert _extract_host("http://10.0.0.1:8080/health") == "10.0.0.1"

    def test_https_url(self):
        assert _extract_host("https://10.0.0.2:443/api") == "10.0.0.2"

    def test_bare_host_port(self):
        assert _extract_host("10.0.0.3:5432") == "10.0.0.3"

    def test_bare_ip(self):
        assert _extract_host("10.0.0.4") == "10.0.0.4"

    def test_http_no_port(self):
        assert _extract_host("http://10.0.0.5/health") == "10.0.0.5"


@pytest.mark.asyncio
async def test_disabled_returns_empty():
    collector = ProbeCollector(PrometheusConfig(enabled=True, url=None))
    results = await collector.collect_all([_make_server()])
    assert results == []


@pytest.mark.asyncio
@respx.mock
async def test_collect_probe_success_up():
    """Probe success=1 should map to status 'up'."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "http://10.0.0.1:8080/health", "job": "blackbox", "module": "http_2xx"},
            "value": [1710000000, "1"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "http://10.0.0.1:8080/health", "job": "blackbox"},
            "value": [1710000000, "0.042"],
        }]),
    )

    results = await collector.collect_all([_make_server()])
    assert len(results) == 1
    assert results[0].hostname == "app-prod"
    assert len(results[0].health_checks) == 1

    check = results[0].health_checks[0]
    assert check.status == "up"
    assert check.source == "probe"
    assert check.check_type == "http_2xx"
    assert check.name == "http://10.0.0.1:8080/health"
    assert check.response_time_ms == 42
    assert check.url == "http://10.0.0.1:8080/health"


@pytest.mark.asyncio
@respx.mock
async def test_collect_probe_success_down():
    """Probe success=0 should map to status 'down'."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "http://10.0.0.1:8080/health", "job": "blackbox", "module": "http_2xx"},
            "value": [1710000000, "0"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([]),
    )

    results = await collector.collect_all([_make_server()])
    assert len(results) == 1
    check = results[0].health_checks[0]
    assert check.status == "down"
    assert check.response_time_ms is None


@pytest.mark.asyncio
@respx.mock
async def test_collect_tcp_probe():
    """TCP probe target (bare host:port) should work."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "10.0.0.1:5432", "job": "blackbox", "module": "tcp_connect"},
            "value": [1710000000, "1"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "10.0.0.1:5432", "job": "blackbox"},
            "value": [1710000000, "0.003"],
        }]),
    )

    results = await collector.collect_all([_make_server()])
    assert len(results) == 1
    check = results[0].health_checks[0]
    assert check.status == "up"
    assert check.check_type == "tcp_connect"
    assert check.url is None  # bare host:port, not a URL
    assert check.response_time_ms == 3


@pytest.mark.asyncio
@respx.mock
async def test_unknown_target_ip():
    """Probes for IPs not matching any server go to hostname 'unknown'."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "http://192.168.1.99:80/", "job": "blackbox", "module": "http_2xx"},
            "value": [1710000000, "1"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([]),
    )

    results = await collector.collect_all([_make_server()])
    assert len(results) == 1
    assert results[0].hostname == "unknown"


@pytest.mark.asyncio
@respx.mock
async def test_multiple_probes_same_host():
    """Multiple probes for the same server IP should group into one result."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([
            {
                "metric": {"instance": "http://10.0.0.1:8080/health", "job": "blackbox", "module": "http_2xx"},
                "value": [1710000000, "1"],
            },
            {
                "metric": {"instance": "10.0.0.1:5432", "job": "blackbox", "module": "tcp_connect"},
                "value": [1710000000, "1"],
            },
        ]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([]),
    )

    results = await collector.collect_all([_make_server()])
    assert len(results) == 1
    assert results[0].hostname == "app-prod"
    assert len(results[0].health_checks) == 2


@pytest.mark.asyncio
@respx.mock
async def test_prometheus_unreachable():
    """When Prometheus is unreachable, return empty results."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=httpx.ConnectError("refused"))

    results = await collector.collect_all([_make_server()])
    assert results == []


@pytest.mark.asyncio
@respx.mock
async def test_private_ip_mapping():
    """Probes should match on private and wireguard IPs too."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)
    server = _make_server(hostname="db-prod", ip_public=None, ip_private="10.1.0.5", ip_wireguard="10.8.0.5")

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "10.1.0.5:5432", "job": "blackbox", "module": "tcp_connect"},
            "value": [1710000000, "1"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([]),
    )

    results = await collector.collect_all([server])
    assert len(results) == 1
    assert results[0].hostname == "db-prod"


@pytest.mark.asyncio
@respx.mock
async def test_collect_with_auth_token():
    """Bearer token should be sent in headers."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090", token="secret-token")
    collector = ProbeCollector(config)

    def check_auth(request):
        assert request.headers.get("Authorization") == "Bearer secret-token"
        return _prom_response([])

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        side_effect=check_auth,
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        side_effect=check_auth,
    )

    results = await collector.collect_all([_make_server()])
    assert results == []


@pytest.mark.asyncio
@respx.mock
async def test_can_handle_returns_true():
    """ProbeCollector handles all servers."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)
    assert collector.can_handle(_make_server()) is True


@pytest.mark.asyncio
@respx.mock
async def test_collect_single_server():
    """collect() for a single server should delegate to collect_all."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090")
    collector = ProbeCollector(config)

    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_success"}).mock(
        return_value=_prom_response([{
            "metric": {"instance": "http://10.0.0.1:8080/health", "job": "blackbox", "module": "http_2xx"},
            "value": [1710000000, "1"],
        }]),
    )
    respx.get("http://prom:9090/api/v1/query", params={"query": "probe_duration_seconds"}).mock(
        return_value=_prom_response([]),
    )

    result = await collector.collect(_make_server())
    assert result.hostname == "app-prod"
    assert len(result.health_checks) == 1
