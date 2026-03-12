"""Tests for direct node_exporter/cAdvisor scraper."""
import pytest
import respx
import httpx

from app.config import NodeMetricsConfig
from app.metrics.scraper import DirectScraper
from app.models import Server

NODE_EXPORTER_SAMPLE = """# HELP node_cpu_seconds_total Seconds the CPUs spent in each mode.
# TYPE node_cpu_seconds_total counter
node_cpu_seconds_total{cpu="0",mode="idle"} 8000
node_cpu_seconds_total{cpu="0",mode="user"} 1500
node_cpu_seconds_total{cpu="0",mode="system"} 500
# HELP node_memory_MemTotal_bytes Memory information field MemTotal_bytes.
# TYPE node_memory_MemTotal_bytes gauge
node_memory_MemTotal_bytes 8589934592
# HELP node_memory_MemAvailable_bytes Memory information field MemAvailable_bytes.
# TYPE node_memory_MemAvailable_bytes gauge
node_memory_MemAvailable_bytes 4294967296
# HELP node_filesystem_size_bytes Filesystem size in bytes.
# TYPE node_filesystem_size_bytes gauge
node_filesystem_size_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 5.0e+10
# HELP node_filesystem_avail_bytes Filesystem space available to non-root users in bytes.
# TYPE node_filesystem_avail_bytes gauge
node_filesystem_avail_bytes{device="/dev/sda1",fstype="ext4",mountpoint="/"} 3.0e+10
# HELP node_load1 1m load average.
# TYPE node_load1 gauge
node_load1 0.52
# HELP node_load5 5m load average.
# TYPE node_load5 gauge
node_load5 0.48
# HELP node_load15 15m load average.
# TYPE node_load15 gauge
node_load15 0.35
# HELP node_boot_time_seconds Node boot time, in unixtime.
# TYPE node_boot_time_seconds gauge
node_boot_time_seconds 1700000000
# HELP node_procs_running Number of processes in runnable state.
# TYPE node_procs_running gauge
node_procs_running 3
# HELP node_procs_blocked Number of processes blocked waiting for I/O to complete.
# TYPE node_procs_blocked gauge
node_procs_blocked 0
"""

CADVISOR_SAMPLE = """# HELP container_memory_usage_bytes Current memory usage in bytes.
# TYPE container_memory_usage_bytes gauge
container_memory_usage_bytes{name="app",image="myapp:latest"} 104857600
container_memory_usage_bytes{name="db",image="postgres:15"} 209715200
# HELP container_spec_memory_limit_bytes Memory limit for the container.
# TYPE container_spec_memory_limit_bytes gauge
container_spec_memory_limit_bytes{name="app",image="myapp:latest"} 536870912
container_spec_memory_limit_bytes{name="db",image="postgres:15"} 1073741824
"""


def _make_server(hostname="app-prod", ip_public="1.2.3.4"):
    return Server(hostname=hostname, provider="hetzner_cloud", ip_public=ip_public)


@pytest.fixture
def node_config():
    return NodeMetricsConfig(enabled=True, node_exporter_port=9100, cadvisor_port=8080, timeout_seconds=3)


@pytest.mark.asyncio
@respx.mock
async def test_collect_extracts_system_metrics(node_config):
    """Test extraction of system metrics from node_exporter."""
    server = _make_server()
    respx.get("http://1.2.3.4:9100/metrics").mock(return_value=httpx.Response(200, text=NODE_EXPORTER_SAMPLE))
    respx.get("http://1.2.3.4:8080/metrics").mock(return_value=httpx.Response(200, text=CADVISOR_SAMPLE))

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is True
    assert result.metrics is not None
    assert result.metrics.source == "direct_scrape"
    assert result.metrics.memory_total_bytes == 8589934592
    assert result.metrics.memory_used_bytes == 4294967296
    assert result.metrics.memory_usage_percent == 50.0
    assert result.metrics.load_1m == 0.52
    assert result.metrics.load_5m == 0.48
    assert result.metrics.load_15m == 0.35
    assert result.metrics.process_count == 3
    assert len(result.metrics.disks) == 1
    assert result.metrics.disks[0].mountpoint == "/"
    assert result.metrics.disks[0].total_bytes == 50000000000


@pytest.mark.asyncio
@respx.mock
async def test_collect_extracts_containers(node_config):
    """Test container extraction from cAdvisor."""
    server = _make_server()
    respx.get("http://1.2.3.4:9100/metrics").mock(return_value=httpx.Response(200, text=NODE_EXPORTER_SAMPLE))
    respx.get("http://1.2.3.4:8080/metrics").mock(return_value=httpx.Response(200, text=CADVISOR_SAMPLE))

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert len(result.containers) == 2
    names = {c.name for c in result.containers}
    assert names == {"app", "db"}
    app_container = next(c for c in result.containers if c.name == "app")
    assert app_container.memory_usage_bytes == 104857600
    assert app_container.memory_limit_bytes == 536870912


@pytest.mark.asyncio
@respx.mock
async def test_collect_cadvisor_failure_nonfatal(node_config):
    """cAdvisor failure should not prevent system metrics collection."""
    server = _make_server()
    respx.get("http://1.2.3.4:9100/metrics").mock(return_value=httpx.Response(200, text=NODE_EXPORTER_SAMPLE))
    respx.get("http://1.2.3.4:8080/metrics").mock(return_value=httpx.Response(502))

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is True
    assert result.metrics is not None
    assert result.metrics.load_1m == 0.52
    assert result.containers == []


@pytest.mark.asyncio
@respx.mock
async def test_collect_node_exporter_failure(node_config):
    """node_exporter failure should return error result."""
    server = _make_server()
    respx.get("http://1.2.3.4:9100/metrics").mock(return_value=httpx.Response(502))

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is False
    assert result.error is not None


@pytest.mark.asyncio
async def test_collect_skip_hosts(node_config):
    """Hosts in skip list should be skipped."""
    node_config.skip_hosts = ["skip-me"]
    server = _make_server(hostname="skip-me")

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is False
    assert result.error == "skipped"


@pytest.mark.asyncio
async def test_collect_no_ip():
    """Server with no IP should return error."""
    config = NodeMetricsConfig(enabled=True)
    server = Server(hostname="no-ip", provider="manual")

    scraper = DirectScraper(config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is False
    assert "No reachable IP" in result.error


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_concurrent(node_config):
    """collect_all should scrape all servers concurrently."""
    servers = [_make_server(f"srv-{i}", f"10.0.0.{i}") for i in range(3)]
    for i in range(3):
        respx.get(f"http://10.0.0.{i}:9100/metrics").mock(return_value=httpx.Response(200, text=NODE_EXPORTER_SAMPLE))
        respx.get(f"http://10.0.0.{i}:8080/metrics").mock(return_value=httpx.Response(200, text=CADVISOR_SAMPLE))

    scraper = DirectScraper(node_config)
    results = await scraper.collect_all(servers)

    assert len(results) == 3
    assert all(r.success for r in results)


@pytest.mark.asyncio
@respx.mock
async def test_collect_prefers_wireguard_ip(node_config):
    """Scraper should prefer WireGuard IP over public IP."""
    server = Server(hostname="srv", provider="hetzner_cloud",
                    ip_public="1.2.3.4", ip_wireguard="10.10.100.1")
    respx.get("http://10.10.100.1:9100/metrics").mock(return_value=httpx.Response(200, text=NODE_EXPORTER_SAMPLE))
    respx.get("http://10.10.100.1:8080/metrics").mock(return_value=httpx.Response(200, text=CADVISOR_SAMPLE))

    scraper = DirectScraper(node_config)
    async with httpx.AsyncClient() as client:
        result = await scraper.collect(server, client)

    assert result.success is True
