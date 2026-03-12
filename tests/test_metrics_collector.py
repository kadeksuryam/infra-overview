"""Tests for MetricsCollector orchestrator."""
import pytest
import respx
import httpx
from unittest.mock import AsyncMock, patch

from app.config import ConnectorsConfig, NodeMetricsConfig, PrometheusConfig
from app.metrics.collector import MetricsCollector
from app.models import Server, ServerMetrics


def _make_server(hostname="app-prod", ip_public="1.2.3.4"):
    return Server(hostname=hostname, provider="hetzner_cloud", ip_public=ip_public)


def _make_prom_response(results=None):
    return {"status": "success", "data": {"resultType": "vector", "result": results or []}}


@pytest.mark.asyncio
async def test_prometheus_only_flow():
    """When prometheus enabled and node_metrics disabled, only prometheus runs."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
        node_metrics=NodeMetricsConfig(enabled=False),
    )
    collector = MetricsCollector(cfg)

    mock_metrics = {"app-prod": ServerMetrics(cpu_usage_percent=42.0, source="prometheus")}
    with patch("app.metrics.collector.PrometheusClient") as MockProm:
        instance = MockProm.return_value
        instance.collect_all = AsyncMock(return_value=mock_metrics)

        results = await collector.collect_all([_make_server()])

    assert len(results) == 1
    assert results[0].hostname == "app-prod"
    assert results[0].metrics.cpu_usage_percent == 42.0


@pytest.mark.asyncio
async def test_direct_scrape_only_flow():
    """When prometheus disabled and node_metrics enabled, only direct scrape runs."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=False),
        node_metrics=NodeMetricsConfig(enabled=True),
    )
    collector = MetricsCollector(cfg)

    from app.models import ConnectorResult
    mock_result = ConnectorResult(
        hostname="app-prod",
        metrics=ServerMetrics(load_1m=0.5, source="direct_scrape"),
        success=True,
    )
    with patch("app.metrics.collector.DirectScraper") as MockScraper:
        instance = MockScraper.return_value
        instance.collect_all = AsyncMock(return_value=[mock_result])

        results = await collector.collect_all([_make_server()])

    assert len(results) == 1
    assert results[0].metrics.source == "direct_scrape"


@pytest.mark.asyncio
async def test_prometheus_primary_with_fallback():
    """Servers not covered by prometheus should be scraped directly."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
        node_metrics=NodeMetricsConfig(enabled=True),
    )
    servers = [_make_server("srv-a", "1.1.1.1"), _make_server("srv-b", "2.2.2.2")]
    collector = MetricsCollector(cfg)

    # Prometheus only returns data for srv-a
    mock_metrics = {"srv-a": ServerMetrics(cpu_usage_percent=30.0, source="prometheus")}

    from app.models import ConnectorResult
    mock_scrape = ConnectorResult(
        hostname="srv-b",
        metrics=ServerMetrics(load_1m=1.0, source="direct_scrape"),
        success=True,
    )

    with patch("app.metrics.collector.PrometheusClient") as MockProm, \
         patch("app.metrics.collector.DirectScraper") as MockScraper:
        MockProm.return_value.collect_all = AsyncMock(return_value=mock_metrics)
        MockScraper.return_value.collect_all = AsyncMock(return_value=[mock_scrape])

        results = await collector.collect_all(servers)

    assert len(results) == 2
    hostnames = {r.hostname for r in results}
    assert hostnames == {"srv-a", "srv-b"}


@pytest.mark.asyncio
async def test_prometheus_failure_fallback():
    """Prometheus failure should cause all servers to be scraped directly."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
        node_metrics=NodeMetricsConfig(enabled=True),
    )
    collector = MetricsCollector(cfg)
    servers = [_make_server("srv-a"), _make_server("srv-b")]

    from app.models import ConnectorResult
    mock_scrapes = [
        ConnectorResult(hostname="srv-a", metrics=ServerMetrics(source="direct_scrape"), success=True),
        ConnectorResult(hostname="srv-b", metrics=ServerMetrics(source="direct_scrape"), success=True),
    ]

    with patch("app.metrics.collector.PrometheusClient") as MockProm, \
         patch("app.metrics.collector.DirectScraper") as MockScraper:
        MockProm.return_value.collect_all = AsyncMock(side_effect=Exception("connection refused"))
        MockScraper.return_value.collect_all = AsyncMock(return_value=mock_scrapes)

        results = await collector.collect_all(servers)

    # All servers should be scraped directly
    assert len(results) == 2
    # DirectScraper should have been called with ALL servers (not just uncovered)
    MockScraper.return_value.collect_all.assert_called_once()
    called_servers = MockScraper.return_value.collect_all.call_args[0][0]
    assert len(called_servers) == 2


@pytest.mark.asyncio
async def test_both_disabled():
    """When both prometheus and node_metrics are disabled, no results."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=False),
        node_metrics=NodeMetricsConfig(enabled=False),
    )
    collector = MetricsCollector(cfg)
    results = await collector.collect_all([_make_server()])
    assert results == []


@pytest.mark.asyncio
async def test_no_servers():
    """Empty server list should return empty results."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
        node_metrics=NodeMetricsConfig(enabled=True),
    )
    collector = MetricsCollector(cfg)

    with patch("app.metrics.collector.PrometheusClient") as MockProm:
        MockProm.return_value.collect_all = AsyncMock(return_value={})
        results = await collector.collect_all([])

    assert results == []
