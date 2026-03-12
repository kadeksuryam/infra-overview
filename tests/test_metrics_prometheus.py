"""Tests for Prometheus HTTP API client."""
import pytest
import respx
import httpx

from app.config import PrometheusConfig
from app.metrics.prometheus import PrometheusClient
from app.models import Server


def _make_prom_response(results: list[dict]) -> dict:
    return {"status": "success", "data": {"resultType": "vector", "result": results}}


def _make_server(hostname="app-prod", ip_public="1.2.3.4", ip_private="10.0.0.1"):
    return Server(hostname=hostname, provider="hetzner_cloud",
                  ip_public=ip_public, ip_private=ip_private)


@pytest.fixture
def prom_config():
    return PrometheusConfig(enabled=True, url="http://prom:9090", timeout_seconds=5)


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_cpu_metrics(prom_config):
    """Test that CPU metrics are correctly extracted."""
    server = _make_server()
    respx.get("http://prom:9090/api/v1/query").mock(
        side_effect=lambda request: httpx.Response(200, json=_make_prom_response(
            [{"metric": {"instance": "1.2.3.4:9100"}, "value": [1234, "42.5"]}]
        )) if "cpu" in str(request.url) and "node_cpu" in str(request.url)
        else httpx.Response(200, json=_make_prom_response([]))
    )

    client = PrometheusClient(prom_config)
    result = await client.collect_all([server])

    assert "app-prod" in result
    assert result["app-prod"].cpu_usage_percent is not None
    assert result["app-prod"].source == "prometheus"


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_memory_metrics(prom_config):
    """Test memory metrics mapping."""
    server = _make_server()

    def handler(request):
        query = str(request.url.params.get("query", ""))
        if "MemTotal" in query and "MemAvailable" not in query:
            return httpx.Response(200, json=_make_prom_response(
                [{"metric": {"instance": "1.2.3.4:9100"}, "value": [1234, "8589934592"]}]
            ))
        if "MemAvailable" in query:
            return httpx.Response(200, json=_make_prom_response(
                [{"metric": {"instance": "1.2.3.4:9100"}, "value": [1234, "4294967296"]}]
            ))
        return httpx.Response(200, json=_make_prom_response([]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(prom_config)
    result = await client.collect_all([server])

    assert "app-prod" in result
    m = result["app-prod"]
    assert m.memory_total_bytes == 8589934592
    assert m.memory_used_bytes == 4294967296
    assert m.memory_usage_percent == 50.0


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_ip_mapping(prom_config):
    """Test that instance IPs are correctly mapped to hostnames."""
    servers = [
        _make_server("srv-a", ip_public="1.1.1.1", ip_private="10.0.0.1"),
        _make_server("srv-b", ip_public="2.2.2.2", ip_private="10.0.0.2"),
    ]

    def handler(request):
        query = str(request.url.params.get("query", ""))
        if "node_load1" in query:
            return httpx.Response(200, json=_make_prom_response([
                {"metric": {"instance": "10.0.0.1:9100"}, "value": [1234, "1.5"]},
                {"metric": {"instance": "10.0.0.2:9100"}, "value": [1234, "0.3"]},
            ]))
        return httpx.Response(200, json=_make_prom_response([]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(prom_config)
    result = await client.collect_all(servers)

    assert "srv-a" in result
    assert "srv-b" in result
    assert result["srv-a"].load_1m == 1.5
    assert result["srv-b"].load_1m == 0.3


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_partial_failure(prom_config):
    """Individual query failures should not prevent other metrics."""
    server = _make_server()
    call_count = 0

    def handler(request):
        nonlocal call_count
        call_count += 1
        query = str(request.url.params.get("query", ""))
        if "node_load1" in query:
            return httpx.Response(200, json=_make_prom_response(
                [{"metric": {"instance": "1.2.3.4:9100"}, "value": [1234, "0.5"]}]
            ))
        if "cpu" in query and "container" not in query:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json=_make_prom_response([]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(prom_config)
    result = await client.collect_all([server])

    # Should still have load metrics despite CPU query failing
    assert "app-prod" in result
    assert result["app-prod"].load_1m == 0.5


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_prometheus_unreachable(prom_config):
    """Prometheus being unreachable should return empty dict."""
    server = _make_server()
    respx.get("http://prom:9090/api/v1/query").mock(side_effect=httpx.ConnectError("refused"))

    client = PrometheusClient(prom_config)
    result = await client.collect_all([server])

    assert result == {}


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_with_bearer_token():
    """Bearer token should be sent in auth header."""
    config = PrometheusConfig(enabled=True, url="http://prom:9090", token="my-secret")
    server = _make_server()

    captured_headers = []

    def handler(request):
        captured_headers.append(dict(request.headers))
        return httpx.Response(200, json=_make_prom_response([]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(config)
    await client.collect_all([server])

    assert len(captured_headers) > 0
    assert captured_headers[0].get("authorization") == "Bearer my-secret"


@pytest.mark.asyncio
async def test_collect_all_no_url():
    """No URL configured should return empty dict."""
    config = PrometheusConfig(enabled=True, url=None)
    client = PrometheusClient(config)
    result = await client.collect_all([_make_server()])
    assert result == {}


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_unmapped_instance_ignored(prom_config):
    """Metrics for unknown instances should be ignored."""
    server = _make_server()

    def handler(request):
        return httpx.Response(200, json=_make_prom_response([
            {"metric": {"instance": "99.99.99.99:9100"}, "value": [1234, "100"]},
        ]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(prom_config)
    result = await client.collect_all([server])

    assert "app-prod" not in result


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_container_data(prom_config):
    """Container metrics from cAdvisor should be available via container_data."""
    server = _make_server()

    def handler(request):
        query = str(request.url.params.get("query", ""))
        if "container_cpu" in query:
            return httpx.Response(200, json=_make_prom_response([
                {"metric": {"instance": "1.2.3.4:9100", "name": "backend", "image": "app:latest"},
                 "value": [1234, "12.5"]},
            ]))
        if "container_memory_usage" in query:
            return httpx.Response(200, json=_make_prom_response([
                {"metric": {"instance": "1.2.3.4:9100", "name": "backend", "image": "app:latest"},
                 "value": [1234, "104857600"]},
            ]))
        if "container_spec_memory_limit" in query:
            return httpx.Response(200, json=_make_prom_response([
                {"metric": {"instance": "1.2.3.4:9100", "name": "backend", "image": "app:latest"},
                 "value": [1234, "536870912"]},
            ]))
        return httpx.Response(200, json=_make_prom_response([]))

    respx.get("http://prom:9090/api/v1/query").mock(side_effect=handler)

    client = PrometheusClient(prom_config)
    await client.collect_all([server])

    assert "app-prod" in client.container_data
    containers = client.container_data["app-prod"]
    assert len(containers) == 1
    c = containers[0]
    assert c.name == "backend"
    assert c.image == "app:latest"
    assert c.cpu_percent == 12.5
    assert c.memory_usage_bytes == 104857600
    assert c.memory_limit_bytes == 536870912
