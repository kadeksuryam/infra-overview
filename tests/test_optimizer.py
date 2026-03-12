"""Tests for the cost optimization engine."""
import pytest

from app.models import (
    DiskUsage,
    OptimizationSuggestion,
    Server,
    ServerMetrics,
    ServerTypeInfo,
    UtilizationSummary,
)
from app.optimizer import analyze


def _make_server(hostname="srv-1", provider="hetzner_cloud", server_type="cx22",
                 cpu_cores=2, ram_gb=4.0, disk_gb=40, cost=4.0,
                 metrics=None):
    return Server(
        hostname=hostname,
        provider=provider,
        server_type=server_type,
        cpu_cores=cpu_cores,
        ram_gb=ram_gb,
        disk_gb=disk_gb,
        cost_monthly_eur=cost,
        metrics=metrics,
    )


def _make_types():
    return [
        ServerTypeInfo(name="cx11", provider="hetzner_cloud", cpu_cores=1, ram_gb=2.0,
                       disk_gb=20, cost_monthly=3.0),
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0,
                       disk_gb=40, cost_monthly=6.0),
        ServerTypeInfo(name="cx32", provider="hetzner_cloud", cpu_cores=4, ram_gb=8.0,
                       disk_gb=80, cost_monthly=12.0),
        ServerTypeInfo(name="cx42", provider="hetzner_cloud", cpu_cores=8, ram_gb=16.0,
                       disk_gb=160, cost_monthly=24.0),
    ]


@pytest.mark.asyncio
async def test_underutilized_server_suggests_downgrade():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=10.0, ram_avg_7d=15.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 1
    s = suggestions[0]
    assert s.type == "downgrade"
    assert s.severity == "info"
    assert s.suggested_type == "cx11"
    assert s.savings_monthly > 0


@pytest.mark.asyncio
async def test_overutilized_server_suggests_upgrade():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=85.0, ram_avg_7d=50.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 1
    s = suggestions[0]
    assert s.type == "upgrade"
    assert s.severity == "warning"
    assert s.suggested_type == "cx32"


@pytest.mark.asyncio
async def test_right_sized_server_no_suggestion():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=45.0, ram_avg_7d=50.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 0


@pytest.mark.asyncio
async def test_no_utilization_data_no_suggestion():
    server = _make_server()
    types = _make_types()

    suggestions = await analyze([server], types, {})
    assert len(suggestions) == 0


@pytest.mark.asyncio
async def test_disk_waste_suggestion():
    metrics = ServerMetrics(
        disks=[
            DiskUsage(mountpoint="/data", total_bytes=100 * 1024**3,
                      used_bytes=20 * 1024**3, usage_percent=20.0),
        ]
    )
    server = _make_server(metrics=metrics)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=40.0, ram_avg_7d=40.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 1
    assert suggestions[0].type == "resize_disk"
    assert "/data" in suggestions[0].reason


@pytest.mark.asyncio
async def test_disk_below_threshold_no_suggestion():
    """Small disks (< 50 GB) should not trigger disk waste suggestions."""
    metrics = ServerMetrics(
        disks=[
            DiskUsage(mountpoint="/", total_bytes=30 * 1024**3,
                      used_bytes=5 * 1024**3, usage_percent=16.0),
        ]
    )
    server = _make_server(metrics=metrics)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=40.0, ram_avg_7d=40.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 0


@pytest.mark.asyncio
async def test_overutilized_ram_only():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=30.0, ram_avg_7d=90.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 1
    assert suggestions[0].type == "upgrade"
    assert "RAM" in suggestions[0].reason


@pytest.mark.asyncio
async def test_multiple_servers():
    servers = [
        _make_server("under", server_type="cx32", cpu_cores=4, ram_gb=8.0, cost=12.0),
        _make_server("over", server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0),
        _make_server("ok", server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0),
    ]
    types = _make_types()
    utilization = {
        "under": UtilizationSummary(cpu_avg_7d=8.0, ram_avg_7d=12.0),
        "over": UtilizationSummary(cpu_avg_7d=92.0, ram_avg_7d=60.0),
        "ok": UtilizationSummary(cpu_avg_7d=50.0, ram_avg_7d=55.0),
    }

    suggestions = await analyze(servers, types, utilization)
    assert len(suggestions) == 2
    hostnames = {s.server_hostname for s in suggestions}
    assert "under" in hostnames
    assert "over" in hostnames
    assert "ok" not in hostnames


@pytest.mark.asyncio
async def test_no_server_types_no_crash():
    server = _make_server()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=10.0, ram_avg_7d=10.0),
    }

    suggestions = await analyze([server], [], utilization)
    # With no server types, no downgrade/upgrade can be suggested, but shouldn't crash
    assert isinstance(suggestions, list)


@pytest.mark.asyncio
async def test_underutilized_but_already_cheapest():
    """Server is underutilized but already on cheapest type — no suggestion."""
    server = _make_server(server_type="cx11", cpu_cores=1, ram_gb=2.0, cost=3.0)
    types = _make_types()
    utilization = {
        "srv-1": UtilizationSummary(cpu_avg_7d=5.0, ram_avg_7d=10.0),
    }

    suggestions = await analyze([server], types, utilization)
    assert len(suggestions) == 0
