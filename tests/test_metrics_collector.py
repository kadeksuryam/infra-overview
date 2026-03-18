"""Tests for MetricsCollector orchestrator."""
import pytest
import httpx
from unittest.mock import AsyncMock, patch

from app.config import ConnectorsConfig, PrometheusConfig
from app.metrics.collector import MetricsCollector
from app.models import Server, ServerMetrics


def _make_server(hostname="app-prod", ip_public="1.2.3.4"):
    return Server(hostname=hostname, provider="hetzner_cloud", ip_public=ip_public)


@pytest.mark.asyncio
async def test_prometheus_flow():
    """When prometheus enabled, metrics are collected."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
    )
    collector = MetricsCollector(cfg)

    mock_metrics = {"app-prod": ServerMetrics(cpu_usage_percent=42.0, source="prometheus")}
    with patch("app.metrics.collector.PrometheusClient") as MockProm:
        instance = MockProm.return_value
        instance.collect_all = AsyncMock(return_value=mock_metrics)
        instance.container_data = {}

        results = await collector.collect_all([_make_server()])

    assert len(results) == 1
    assert results[0].hostname == "app-prod"
    assert results[0].metrics.cpu_usage_percent == 42.0


@pytest.mark.asyncio
async def test_prometheus_failure_returns_empty():
    """Prometheus failure should return empty results."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
    )
    collector = MetricsCollector(cfg)

    with patch("app.metrics.collector.PrometheusClient") as MockProm:
        MockProm.return_value.collect_all = AsyncMock(side_effect=httpx.ConnectError("connection refused"))

        results = await collector.collect_all([_make_server()])

    assert results == []


@pytest.mark.asyncio
async def test_prometheus_disabled():
    """When prometheus disabled, no results."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=False),
    )
    collector = MetricsCollector(cfg)
    results = await collector.collect_all([_make_server()])
    assert results == []


@pytest.mark.asyncio
async def test_no_servers():
    """Empty server list should return empty results."""
    cfg = ConnectorsConfig(
        prometheus=PrometheusConfig(enabled=True, url="http://prom:9090"),
    )
    collector = MetricsCollector(cfg)

    with patch("app.metrics.collector.PrometheusClient") as MockProm:
        MockProm.return_value.collect_all = AsyncMock(return_value={})
        results = await collector.collect_all([])

    assert results == []
