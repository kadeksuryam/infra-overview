"""Direct node_exporter and cAdvisor scraper (fallback when Prometheus unavailable)."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import httpx

from app.config import NodeMetricsConfig
from app.metrics.parser import parse_metrics
from app.models import ConnectorResult, Container, DiskUsage, NetworkInterface, Server, ServerMetrics

logger = logging.getLogger(__name__)

_MAX_CONCURRENT = 10


class DirectScraper:
    def __init__(self, config: NodeMetricsConfig) -> None:
        self.config = config

    def _get_host_ip(self, server: Server) -> str | None:
        return server.ip_wireguard or server.ip_private or server.ip_public

    async def collect(self, server: Server, client: httpx.AsyncClient) -> ConnectorResult:
        """Scrape node_exporter and cAdvisor directly for a single server."""
        if server.hostname in self.config.skip_hosts:
            return ConnectorResult(hostname=server.hostname, success=False, error="skipped")

        host = self._get_host_ip(server)
        if not host:
            return ConnectorResult(hostname=server.hostname, success=False, error="No reachable IP")

        metrics = ServerMetrics(source="direct_scrape", collected_at=datetime.now(timezone.utc))
        containers: list[Container] = []

        # Scrape node_exporter
        node_ok = False
        try:
            resp = await client.get(
                f"http://{host}:{self.config.node_exporter_port}/metrics",
                timeout=self.config.timeout_seconds,
            )
            resp.raise_for_status()
            data = parse_metrics(resp.text)
            metrics = _extract_node_metrics(data)
            metrics.source = "direct_scrape"
            metrics.collected_at = datetime.now(timezone.utc)
            node_ok = True
        except Exception as e:
            logger.warning("node_exporter scrape failed for %s (%s): %s", server.hostname, host, e)
            return ConnectorResult(hostname=server.hostname, success=False, error=f"node_exporter: {e}")

        # Scrape cAdvisor (non-fatal)
        try:
            resp = await client.get(
                f"http://{host}:{self.config.cadvisor_port}/metrics",
                timeout=self.config.timeout_seconds,
            )
            resp.raise_for_status()
            data = parse_metrics(resp.text)
            containers = _extract_containers(data)
        except Exception as e:
            logger.debug("cAdvisor scrape failed for %s (%s): %s", server.hostname, host, e)

        return ConnectorResult(
            hostname=server.hostname,
            containers=containers,
            metrics=metrics,
            success=node_ok,
        )

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Scrape all servers concurrently with semaphore."""
        sem = asyncio.Semaphore(_MAX_CONCURRENT)
        results: list[ConnectorResult] = []

        async with httpx.AsyncClient() as client:
            async def _scrape(s: Server) -> ConnectorResult:
                async with sem:
                    return await self.collect(s, client)

            tasks = [_scrape(s) for s in servers]
            results = await asyncio.gather(*tasks)

        return list(results)


def _extract_node_metrics(data: dict) -> ServerMetrics:
    """Extract ServerMetrics from parsed node_exporter data."""
    def _val(metric_name: str, labels: dict | None = None) -> float | None:
        entries = data.get(metric_name, [])
        for lbl, val in entries:
            if labels is None or all(lbl.get(k) == v for k, v in labels.items()):
                return val
        return None

    # CPU — since-boot average from counters (rough but acceptable for fallback)
    cpu_idle_total = 0.0
    cpu_total = 0.0
    cpu_count = 0
    seen_cpus: set[str] = set()
    for lbl, val in data.get("node_cpu_seconds_total", []):
        cpu_id = lbl.get("cpu", "")
        if cpu_id not in seen_cpus:
            seen_cpus.add(cpu_id)
            cpu_count += 1
        cpu_total += val
        if lbl.get("mode") == "idle":
            cpu_idle_total += val

    cpu_pct = None
    if cpu_total > 0:
        cpu_pct = round((1 - cpu_idle_total / cpu_total) * 100, 1)

    # Memory
    mem_total = _val("node_memory_MemTotal_bytes")
    mem_available = _val("node_memory_MemAvailable_bytes")
    mem_used = None
    mem_pct = None
    if mem_total is not None and mem_available is not None:
        mem_used = int(mem_total - mem_available)
        mem_pct = round(mem_used / mem_total * 100, 1) if mem_total > 0 else 0

    # Disk
    disks: list[DiskUsage] = []
    disk_size = {}
    disk_avail = {}
    disk_devices = {}
    for lbl, val in data.get("node_filesystem_size_bytes", []):
        fstype = lbl.get("fstype", "")
        if fstype in ("tmpfs", "devtmpfs", "overlay"):
            continue
        mp = lbl.get("mountpoint", "/")
        disk_size[mp] = val
        device = lbl.get("device")
        if device:
            disk_devices[mp] = device
    for lbl, val in data.get("node_filesystem_avail_bytes", []):
        fstype = lbl.get("fstype", "")
        if fstype in ("tmpfs", "devtmpfs", "overlay"):
            continue
        mp = lbl.get("mountpoint", "/")
        disk_avail[mp] = val

    for mp, total in disk_size.items():
        avail = disk_avail.get(mp, 0)
        used = total - avail
        pct = round(used / total * 100, 1) if total > 0 else 0
        disks.append(DiskUsage(
            mountpoint=mp,
            device=disk_devices.get(mp),
            total_bytes=int(total),
            used_bytes=int(used),
            usage_percent=pct,
        ))

    # Load
    load_1m = _val("node_load1")
    load_5m = _val("node_load5")
    load_15m = _val("node_load15")

    # Uptime
    boot_time = _val("node_boot_time_seconds")
    uptime = None
    if boot_time is not None:
        import time
        uptime = time.time() - boot_time

    # Network — node_network_*_bytes_total are cumulative counters.
    # We cannot compute meaningful rates from a single scrape (no previous
    # sample to diff against).  Skip network data in single-scrape mode;
    # Prometheus already computes rate() from its time series.
    network: list[NetworkInterface] = []

    # Process count
    procs_running = _val("node_procs_running")
    procs_blocked = _val("node_procs_blocked")
    process_count = None
    if procs_running is not None:
        process_count = int(procs_running + (procs_blocked or 0))

    return ServerMetrics(
        cpu_usage_percent=cpu_pct,
        cpu_cores=cpu_count or None,
        memory_total_bytes=int(mem_total) if mem_total is not None else None,
        memory_used_bytes=mem_used,
        memory_usage_percent=mem_pct,
        disks=disks,
        load_1m=load_1m,
        load_5m=load_5m,
        load_15m=load_15m,
        uptime_seconds=uptime,
        network=network,
        process_count=process_count,
    )


def _extract_containers(data: dict) -> list[Container]:
    """Extract container info from cAdvisor metrics."""
    containers: dict[str, Container] = {}

    for lbl, val in data.get("container_memory_usage_bytes", []):
        name = lbl.get("name", "")
        image = lbl.get("image", "")
        if not name or not image:
            continue
        containers.setdefault(name, Container(
            name=name, image=image, status="running",
        )).memory_usage_bytes = int(val)

    for lbl, val in data.get("container_spec_memory_limit_bytes", []):
        name = lbl.get("name", "")
        if name in containers:
            containers[name].memory_limit_bytes = int(val)

    return list(containers.values())
