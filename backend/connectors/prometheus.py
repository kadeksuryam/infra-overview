"""Sync PrometheusClient — port of `app/metrics/prometheus.py`.

The PromQL query strings (CPU, RAM, disk, network, container_*) are
preserved verbatim — these dictate what shows up on the server detail page,
and any change risks silent metric regressions.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

import httpx

from core.app_config import PrometheusConfig
from core.dtos import (
    Container,
    DiskUsage,
    NetworkInterface,
    Server,
    ServerMetrics,
    UtilizationSummary,
)

logger = logging.getLogger(__name__)

QUERIES = {
    "cpu": '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)',
    "cpu_cores": 'count by(instance) (node_cpu_seconds_total{mode="idle"})',
    "mem_total": "node_memory_MemTotal_bytes",
    "mem_used": "node_memory_MemTotal_bytes - node_memory_MemAvailable_bytes",
    "disk_total": 'node_filesystem_size_bytes{fstype!~"tmpfs|devtmpfs|overlay"}',
    "disk_used": (
        'node_filesystem_size_bytes{fstype!~"tmpfs|devtmpfs|overlay"} - '
        'node_filesystem_avail_bytes{fstype!~"tmpfs|devtmpfs|overlay"}'
    ),
    "load1": "node_load1",
    "load5": "node_load5",
    "load15": "node_load15",
    "uptime": "time() - node_boot_time_seconds",
    "net_rx": (
        'rate(node_network_receive_bytes_total{device!~"lo|veth.*|docker.*|br-.*"}[5m])'
    ),
    "net_tx": (
        'rate(node_network_transmit_bytes_total{device!~"lo|veth.*|docker.*|br-.*"}[5m])'
    ),
    "procs": "node_procs_running + node_procs_blocked",
    "container_cpu": 'rate(container_cpu_usage_seconds_total{name!="",image!=""}[5m]) * 100',
    "container_mem": 'container_memory_usage_bytes{name!="",image!=""}',
    "container_mem_limit": 'container_spec_memory_limit_bytes{name!="",image!=""}',
}


def _instance_ip(instance: str) -> str:
    return instance.rsplit(":", 1)[0]


class PrometheusClient:
    def __init__(self, config: PrometheusConfig) -> None:
        self.config = config
        self.container_data: dict[str, list[Container]] = {}

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.config.token:
            headers["Authorization"] = f"Bearer {self.config.token}"
        return headers

    def collect_all(self, servers: list[Server]) -> dict[str, ServerMetrics]:
        if not self.config.url:
            return {}

        ip_to_host: dict[str, str] = {}
        for s in servers:
            for ip in (s.ip_public, s.ip_private, s.ip_wireguard):
                if ip:
                    ip_to_host[ip] = s.hostname

        query_results: dict[str, list[dict]] = {}
        try:
            with httpx.Client(timeout=self.config.timeout_seconds) as client:
                for qname, query in QUERIES.items():
                    try:
                        resp = client.get(
                            f"{self.config.url}/api/v1/query",
                            params={"query": query},
                            headers=self._headers(),
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        if data.get("status") == "success":
                            query_results[qname] = data.get("data", {}).get("result", [])
                        else:
                            logger.warning(
                                "Prometheus query %s failed: %s",
                                qname,
                                data.get("error"),
                            )
                    except (httpx.HTTPError, ValueError):
                        logger.warning(
                            "Prometheus query %s failed", qname, exc_info=True
                        )
        except (httpx.HTTPError, ValueError):
            logger.warning(
                "Prometheus unreachable at %s", self.config.url, exc_info=True
            )
            return {}

        metrics_by_host: dict[str, dict] = {}

        def _get_host(instance: str) -> str | None:
            return ip_to_host.get(_instance_ip(instance))

        scalar_map = {
            "cpu": "cpu_usage_percent",
            "cpu_cores": "cpu_cores",
            "mem_total": "memory_total_bytes",
            "mem_used": "memory_used_bytes",
            "load1": "load_1m",
            "load5": "load_5m",
            "load15": "load_15m",
            "uptime": "uptime_seconds",
            "procs": "process_count",
        }

        for qname, field_name in scalar_map.items():
            for result in query_results.get(qname, []):
                instance = result.get("metric", {}).get("instance", "")
                hostname = _get_host(instance)
                if not hostname:
                    continue
                try:
                    value = float(result["value"][1])
                except (KeyError, IndexError, TypeError, ValueError):
                    continue
                if value != value or value == float("inf") or value == float("-inf"):
                    continue
                metrics_by_host.setdefault(hostname, {})[field_name] = value

        # Disk metrics (per mountpoint)
        disk_totals: dict[str, dict[str, float]] = {}
        disk_used: dict[str, dict[str, float]] = {}
        disk_devices: dict[str, dict[str, str]] = {}

        for result in query_results.get("disk_total", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            mp = metric.get("mountpoint", "/")
            disk_totals.setdefault(hostname, {})[mp] = float(result["value"][1])
            device = metric.get("device")
            if device:
                disk_devices.setdefault(hostname, {})[mp] = device

        for result in query_results.get("disk_used", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            mp = metric.get("mountpoint", "/")
            disk_used.setdefault(hostname, {})[mp] = float(result["value"][1])

        for hostname in disk_totals:
            disks: list[DiskUsage] = []
            for mp, total in disk_totals[hostname].items():
                used = disk_used.get(hostname, {}).get(mp, 0)
                pct = (used / total * 100) if total > 0 else 0
                disks.append(
                    DiskUsage(
                        mountpoint=mp,
                        device=disk_devices.get(hostname, {}).get(mp),
                        total_bytes=int(total),
                        used_bytes=int(used),
                        usage_percent=round(pct, 1),
                    )
                )
            metrics_by_host.setdefault(hostname, {})["disks"] = disks

        # Network metrics
        net_rx: dict[str, dict[str, float]] = {}
        net_tx: dict[str, dict[str, float]] = {}

        for result in query_results.get("net_rx", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            device = metric.get("device", "unknown")
            net_rx.setdefault(hostname, {})[device] = float(result["value"][1])

        for result in query_results.get("net_tx", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            device = metric.get("device", "unknown")
            net_tx.setdefault(hostname, {})[device] = float(result["value"][1])

        all_net_hosts = set(net_rx) | set(net_tx)
        for hostname in all_net_hosts:
            interfaces: list[NetworkInterface] = []
            all_devices = set(net_rx.get(hostname, {})) | set(net_tx.get(hostname, {}))
            for device in sorted(all_devices):
                interfaces.append(
                    NetworkInterface(
                        name=device,
                        rx_bytes_per_sec=net_rx.get(hostname, {}).get(device, 0),
                        tx_bytes_per_sec=net_tx.get(hostname, {}).get(device, 0),
                    )
                )
            metrics_by_host.setdefault(hostname, {})["network"] = interfaces

        # Container metrics from cAdvisor
        container_data: dict[str, dict[str, dict]] = {}

        for result in query_results.get("container_cpu", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            cname = metric.get("name", "")
            if not cname:
                continue
            entry = container_data.setdefault(hostname, {}).setdefault(cname, {})
            entry["cpu"] = float(result["value"][1])
            if "image" not in entry and metric.get("image"):
                entry["image"] = metric["image"]

        for result in query_results.get("container_mem", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            cname = metric.get("name", "")
            if not cname:
                continue
            entry = container_data.setdefault(hostname, {}).setdefault(cname, {})
            entry["mem"] = int(float(result["value"][1]))
            if "image" not in entry and metric.get("image"):
                entry["image"] = metric["image"]

        for result in query_results.get("container_mem_limit", []):
            metric = result.get("metric", {})
            hostname = _get_host(metric.get("instance", ""))
            if not hostname:
                continue
            cname = metric.get("name", "")
            if not cname:
                continue
            entry = container_data.setdefault(hostname, {}).setdefault(cname, {})
            entry["limit"] = int(float(result["value"][1]))

        self.container_data = {}
        for hostname, cdata in container_data.items():
            containers: list[Container] = []
            for cname, info in cdata.items():
                containers.append(
                    Container(
                        name=cname,
                        image=info.get("image", "unknown"),
                        status="running",
                        cpu_percent=info.get("cpu"),
                        memory_usage_bytes=info.get("mem"),
                        memory_limit_bytes=info.get("limit"),
                    )
                )
            self.container_data[hostname] = containers

        result_map: dict[str, ServerMetrics] = {}
        now = datetime.now(timezone.utc)
        for hostname, data in metrics_by_host.items():
            mem_total = data.get("memory_total_bytes")
            mem_used = data.get("memory_used_bytes")
            mem_pct = None
            if mem_total is not None and mem_used is not None and mem_total > 0:
                mem_pct = round(mem_used / mem_total * 100, 1)

            cpu_cores = data.get("cpu_cores")

            result_map[hostname] = ServerMetrics(
                cpu_usage_percent=round(data["cpu_usage_percent"], 1)
                if "cpu_usage_percent" in data
                else None,
                cpu_cores=int(cpu_cores) if cpu_cores is not None else None,
                memory_total_bytes=int(mem_total) if mem_total is not None else None,
                memory_used_bytes=int(mem_used) if mem_used is not None else None,
                memory_usage_percent=mem_pct,
                disks=data.get("disks", []),
                load_1m=data.get("load_1m"),
                load_5m=data.get("load_5m"),
                load_15m=data.get("load_15m"),
                uptime_seconds=data.get("uptime_seconds"),
                network=data.get("network", []),
                process_count=int(data["process_count"])
                if "process_count" in data
                else None,
                collected_at=now,
                source="prometheus",
            )

        return result_map

    def collect_utilization(self, servers: list[Server]) -> dict[str, UtilizationSummary]:
        if not self.config.url:
            return {}

        ip_to_host: dict[str, str] = {}
        for s in servers:
            for ip in (s.ip_public, s.ip_private, s.ip_wireguard):
                if ip:
                    ip_to_host[ip] = s.hostname

        historical_queries = {
            "cpu_avg_7d": (
                'avg by(instance) (avg_over_time(('
                '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
                ')[7d:5m]))'
            ),
            "cpu_avg_30d": (
                'avg by(instance) (avg_over_time(('
                '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
                ')[30d:5m]))'
            ),
            "cpu_peak_7d": (
                'max by(instance) (max_over_time(('
                '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
                ')[7d:5m]))'
            ),
            "ram_avg_7d": (
                'avg by(instance) (avg_over_time(('
                '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
                ')[7d:5m]))'
            ),
            "ram_avg_30d": (
                'avg by(instance) (avg_over_time(('
                '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
                ')[30d:5m]))'
            ),
            "ram_peak_7d": (
                'max by(instance) (max_over_time(('
                '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
                ')[7d:5m]))'
            ),
            "samples_7d": "count_over_time(up[7d])",
            "samples_30d": "count_over_time(up[30d])",
        }

        data_by_host: dict[str, dict[str, float]] = {}
        try:
            with httpx.Client(timeout=self.config.timeout_seconds) as client:
                for qname, query in historical_queries.items():
                    try:
                        resp = client.get(
                            f"{self.config.url}/api/v1/query",
                            params={"query": query},
                            headers=self._headers(),
                        )
                        resp.raise_for_status()
                        result = resp.json()
                        if result.get("status") == "success":
                            for item in result.get("data", {}).get("result", []):
                                instance = item.get("metric", {}).get("instance", "")
                                ip = _instance_ip(instance)
                                hostname = ip_to_host.get(ip)
                                if hostname:
                                    try:
                                        value = float(item["value"][1])
                                    except (KeyError, IndexError, TypeError, ValueError):
                                        continue
                                    if (
                                        value != value
                                        or value == float("inf")
                                        or value == float("-inf")
                                    ):
                                        continue
                                    data_by_host.setdefault(hostname, {})[qname] = round(
                                        value, 1
                                    )
                    except (httpx.HTTPError, ValueError):
                        logger.warning(
                            "Historical query %s failed", qname, exc_info=True
                        )
        except (httpx.HTTPError, ValueError):
            logger.warning(
                "Prometheus unreachable for utilization queries", exc_info=True
            )
            return {}

        logger.info(
            "collect_utilization: ip_to_host has %d entries, data_by_host has %d entries",
            len(ip_to_host), len(data_by_host),
        )
        if not data_by_host:
            logger.warning(
                "collect_utilization: no data matched. IPs known: %s",
                list(ip_to_host.keys())[:10],
            )

        result: dict[str, UtilizationSummary] = {}
        for hostname, data in data_by_host.items():
            data_days: int | None = None
            s7 = data.get("samples_7d")
            s30 = data.get("samples_30d")
            if s7 and s30 and s7 > 0:
                data_days = min(30, max(1, int(7 * s30 / s7)))

            result[hostname] = UtilizationSummary(
                cpu_avg_7d=data.get("cpu_avg_7d"),
                cpu_avg_30d=data.get("cpu_avg_30d"),
                cpu_peak_7d=data.get("cpu_peak_7d"),
                ram_avg_7d=data.get("ram_avg_7d"),
                ram_avg_30d=data.get("ram_avg_30d"),
                ram_peak_7d=data.get("ram_peak_7d"),
                data_available_days=data_days,
            )
        return result

    def collect_weekly_trends(
        self, servers: list[Server], num_weeks: int = 12
    ) -> dict[str, dict[str, list[float]]]:
        if not self.config.url:
            return {}

        ip_to_host: dict[str, str] = {}
        for s in servers:
            for ip in (s.ip_public, s.ip_private, s.ip_wireguard):
                if ip:
                    ip_to_host[ip] = s.hostname

        now = datetime.now(timezone.utc)
        end = now
        start = now - timedelta(weeks=num_weeks)

        trend_queries = {
            "cpu": (
                'avg by(instance) (avg_over_time(('
                '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100)'
                ')[1d:1h]))'
            ),
            "ram": (
                'avg by(instance) (avg_over_time(('
                '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100'
                ')[1d:1h]))'
            ),
        }

        step = 7 * 24 * 3600

        data_by_host: dict[str, dict[str, list[float]]] = {}
        try:
            with httpx.Client(timeout=self.config.timeout_seconds) as client:
                for metric_name, query in trend_queries.items():
                    try:
                        resp = client.get(
                            f"{self.config.url}/api/v1/query_range",
                            params={
                                "query": query,
                                "start": start.timestamp(),
                                "end": end.timestamp(),
                                "step": step,
                            },
                            headers=self._headers(),
                        )
                        resp.raise_for_status()
                        result = resp.json()
                        if result.get("status") != "success":
                            logger.warning(
                                "Trend query %s failed: %s",
                                metric_name,
                                result.get("error"),
                            )
                            continue

                        for item in result.get("data", {}).get("result", []):
                            instance = item.get("metric", {}).get("instance", "")
                            ip = _instance_ip(instance)
                            hostname = ip_to_host.get(ip)
                            if not hostname:
                                continue

                            values: list[float] = []
                            for _ts, val in item.get("values", []):
                                try:
                                    v = float(val)
                                    if v != v or v == float("inf") or v == float("-inf"):
                                        continue
                                    values.append(round(v, 1))
                                except (TypeError, ValueError):
                                    continue

                            if values:
                                data_by_host.setdefault(hostname, {})[metric_name] = values
                    except (httpx.HTTPError, ValueError):
                        logger.warning(
                            "Trend query %s failed", metric_name, exc_info=True
                        )
        except (httpx.HTTPError, ValueError):
            logger.warning(
                "Prometheus unreachable for trend queries", exc_info=True
            )
            return {}

        return data_by_host
