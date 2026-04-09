"""Tests for analytics.optimizer — port of legacy tests/test_optimizer.py.

The legacy tests were `async def` because the legacy `analyze` was an
`async def` (despite having no awaits). The sync port drops the
`@pytest.mark.asyncio` decorator and the `async`/`await` keywords.
"""
from analytics.optimizer import analyze
from core.dtos import (
    DiskUsage,
    Server,
    ServerMetrics,
    ServerTypeInfo,
    UtilizationSummary,
)


def _make_server(
    hostname="srv-1",
    provider="hetzner_cloud",
    server_type="cx22",
    cpu_cores=2,
    ram_gb=4.0,
    disk_gb=40,
    cost=4.0,
    metrics=None,
):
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
        ServerTypeInfo(name="cx11", provider="hetzner_cloud", cpu_cores=1, ram_gb=2.0, disk_gb=20, cost_monthly=3.0),
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, disk_gb=40, cost_monthly=6.0),
        ServerTypeInfo(name="cx32", provider="hetzner_cloud", cpu_cores=4, ram_gb=8.0, disk_gb=80, cost_monthly=12.0),
        ServerTypeInfo(name="cx42", provider="hetzner_cloud", cpu_cores=8, ram_gb=16.0, disk_gb=160, cost_monthly=24.0),
    ]


def test_underutilized_server_suggests_downgrade():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=10.0, ram_avg_7d=15.0)}
    suggestions = analyze([server], _make_types(), util)
    assert len(suggestions) == 1
    assert suggestions[0].type == "downgrade"
    assert suggestions[0].suggested_type == "cx11"
    assert suggestions[0].savings_monthly > 0


def test_overutilized_server_suggests_upgrade():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=85.0, ram_avg_7d=50.0)}
    suggestions = analyze([server], _make_types(), util)
    assert len(suggestions) == 1
    assert suggestions[0].type == "upgrade"
    assert suggestions[0].suggested_type == "cx32"


def test_right_sized_server_no_suggestion():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=45.0, ram_avg_7d=50.0)}
    assert analyze([server], _make_types(), util) == []


def test_no_utilization_data_no_suggestion():
    assert analyze([_make_server()], _make_types(), {}) == []


def test_disk_waste_suggestion():
    metrics = ServerMetrics(
        disks=[
            DiskUsage(
                mountpoint="/data",
                total_bytes=100 * 1024**3,
                used_bytes=20 * 1024**3,
                usage_percent=20.0,
            )
        ]
    )
    server = _make_server(metrics=metrics)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=40.0, ram_avg_7d=40.0)}
    suggestions = analyze([server], _make_types(), util)
    assert len(suggestions) == 1
    assert suggestions[0].type == "resize_disk"
    assert "/data" in suggestions[0].reason


def test_disk_below_threshold_no_suggestion():
    metrics = ServerMetrics(
        disks=[
            DiskUsage(
                mountpoint="/",
                total_bytes=30 * 1024**3,
                used_bytes=5 * 1024**3,
                usage_percent=16.0,
            )
        ]
    )
    server = _make_server(metrics=metrics)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=40.0, ram_avg_7d=40.0)}
    assert analyze([server], _make_types(), util) == []


def test_overutilized_ram_only():
    server = _make_server(server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=30.0, ram_avg_7d=90.0)}
    suggestions = analyze([server], _make_types(), util)
    assert len(suggestions) == 1
    assert suggestions[0].type == "upgrade"
    assert "RAM" in suggestions[0].reason


def test_multiple_servers():
    servers = [
        _make_server("under", server_type="cx32", cpu_cores=4, ram_gb=8.0, cost=12.0),
        _make_server("over", server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0),
        _make_server("ok", server_type="cx22", cpu_cores=2, ram_gb=4.0, cost=6.0),
    ]
    util = {
        "under": UtilizationSummary(cpu_avg_7d=8.0, ram_avg_7d=12.0),
        "over": UtilizationSummary(cpu_avg_7d=92.0, ram_avg_7d=60.0),
        "ok": UtilizationSummary(cpu_avg_7d=50.0, ram_avg_7d=55.0),
    }
    suggestions = analyze(servers, _make_types(), util)
    assert len(suggestions) == 2
    hostnames = {s.server_hostname for s in suggestions}
    assert "under" in hostnames
    assert "over" in hostnames
    assert "ok" not in hostnames


def test_no_server_types_no_crash():
    server = _make_server()
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=10.0, ram_avg_7d=10.0)}
    assert isinstance(analyze([server], [], util), list)


def test_underutilized_but_already_cheapest():
    server = _make_server(server_type="cx11", cpu_cores=1, ram_gb=2.0, cost=3.0)
    util = {"srv-1": UtilizationSummary(cpu_avg_7d=5.0, ram_avg_7d=10.0)}
    assert analyze([server], _make_types(), util) == []
