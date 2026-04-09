"""Sync ProbeCollector — port of `app/connectors/probe.py`.

The Prometheus query strings (`probe_success`, `probe_duration_seconds`)
and the IP→hostname mapping logic are preserved verbatim because the
dashboard's health bar UX depends on them.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from connectors.base import Connector
from core.app_config import PrometheusConfig
from core.dtos import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)


def _extract_host(instance: str) -> str:
    """Extract IP/hostname from a blackbox target instance label.

    Examples:
        "http://10.0.0.1:8080/health" -> "10.0.0.1"
        "10.0.0.2:5432"               -> "10.0.0.2"
        "10.0.0.3"                    -> "10.0.0.3"
    """
    if "://" in instance:
        parsed = urlparse(instance)
        return parsed.hostname or instance
    return instance.rsplit(":", 1)[0]


class ProbeCollector(Connector):
    def __init__(self, config: PrometheusConfig) -> None:
        self.config = config

    def can_handle(self, server: Server) -> bool:
        return True

    def collect(self, server: Server) -> ConnectorResult:
        for r in self.collect_all([server]):
            if r.hostname == server.hostname:
                return r
        return ConnectorResult(hostname=server.hostname)

    def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        if not self.config.url:
            return []

        ip_to_host: dict[str, str] = {}
        for s in servers:
            for ip in (s.ip_public, s.ip_private, s.ip_wireguard):
                if ip:
                    ip_to_host[ip] = s.hostname

        headers: dict[str, str] = {}
        if self.config.token:
            headers["Authorization"] = f"Bearer {self.config.token}"

        probe_success: list[dict] = []
        probe_duration: list[dict] = []

        try:
            with httpx.Client(timeout=self.config.timeout_seconds) as client:
                try:
                    resp = client.get(
                        f"{self.config.url}/api/v1/query",
                        params={"query": "probe_success"},
                        headers=headers,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    if data.get("status") == "success":
                        probe_success = data.get("data", {}).get("result", [])
                except (httpx.HTTPError, ValueError):
                    logger.warning("probe_success query failed", exc_info=True)

                try:
                    resp = client.get(
                        f"{self.config.url}/api/v1/query",
                        params={"query": "probe_duration_seconds"},
                        headers=headers,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    if data.get("status") == "success":
                        probe_duration = data.get("data", {}).get("result", [])
                except (httpx.HTTPError, ValueError):
                    logger.warning("probe_duration_seconds query failed", exc_info=True)
        except (httpx.HTTPError, ValueError):
            logger.warning(
                "Prometheus unreachable at %s for probe queries",
                self.config.url,
                exc_info=True,
            )
            return []

        duration_map: dict[tuple[str, str], float] = {}
        for item in probe_duration:
            metric = item.get("metric", {})
            instance = metric.get("instance", "")
            job = metric.get("job", "")
            try:
                duration_map[(instance, job)] = float(item["value"][1])
            except (KeyError, IndexError, TypeError, ValueError):
                continue

        checks_by_host: dict[str, list[HealthStatus]] = {}
        now = datetime.now(timezone.utc)

        for item in probe_success:
            metric = item.get("metric", {})
            instance = metric.get("instance", "")
            job = metric.get("job", "")
            module = metric.get("module", "http")

            if not instance:
                continue

            try:
                success = float(item["value"][1])
            except (KeyError, IndexError, TypeError, ValueError):
                continue

            status = "up" if success == 1.0 else "down"

            duration = duration_map.get((instance, job))
            response_time_ms = int(duration * 1000) if duration is not None else None

            target_ip = _extract_host(instance)
            hostname = ip_to_host.get(target_ip, "unknown")

            checks_by_host.setdefault(hostname, []).append(
                HealthStatus(
                    source="probe",
                    name=instance,
                    status=status,
                    check_type=module,
                    url=instance if "://" in instance else None,
                    last_check=now,
                    response_time_ms=response_time_ms,
                )
            )

        return [
            ConnectorResult(hostname=hostname, health_checks=checks)
            for hostname, checks in checks_by_host.items()
        ]
