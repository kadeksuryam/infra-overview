"""ProbeCollector — queries Prometheus for blackbox_exporter probe results."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import httpx

from app.config import PrometheusConfig
from app.connectors.base import Connector
from app.models import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)


def _extract_host(instance: str) -> str:
    """Extract IP/hostname from a blackbox target instance label.

    Examples:
        "http://10.0.0.1:8080/health" -> "10.0.0.1"
        "10.0.0.2:5432" -> "10.0.0.2"
        "10.0.0.3" -> "10.0.0.3"
    """
    if "://" in instance:
        parsed = urlparse(instance)
        host = parsed.hostname or instance
        return host
    # bare host:port
    return instance.rsplit(":", 1)[0]


class ProbeCollector(Connector):
    """Queries Prometheus for blackbox_exporter probe results."""

    def __init__(self, config: PrometheusConfig) -> None:
        self.config = config

    def can_handle(self, server: Server) -> bool:
        return True

    async def collect(self, server: Server) -> ConnectorResult:
        results = await self.collect_all([server])
        for r in results:
            if r.hostname == server.hostname:
                return r
        return ConnectorResult(hostname=server.hostname)

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Query Prometheus for probe_success and probe_duration_seconds."""
        if not self.config.url:
            return []

        # Build IP -> hostname map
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
            async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
                # Query probe_success
                try:
                    resp = await client.get(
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

                # Query probe_duration_seconds
                try:
                    resp = await client.get(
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
            logger.warning("Prometheus unreachable at %s for probe queries", self.config.url, exc_info=True)
            return []

        # Build duration lookup: (instance, job) -> duration_seconds
        duration_map: dict[tuple[str, str], float] = {}
        for item in probe_duration:
            metric = item.get("metric", {})
            instance = metric.get("instance", "")
            job = metric.get("job", "")
            try:
                duration_map[(instance, job)] = float(item["value"][1])
            except (KeyError, IndexError, TypeError, ValueError):
                continue

        # Build per-hostname health checks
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

            # Get response time
            duration = duration_map.get((instance, job))
            response_time_ms = int(duration * 1000) if duration is not None else None

            # Map target IP to hostname
            target_ip = _extract_host(instance)
            hostname = ip_to_host.get(target_ip, "unknown")

            hs = HealthStatus(
                source="probe",
                name=instance,
                status=status,
                check_type=module,
                url=instance if "://" in instance else None,
                last_check=now,
                response_time_ms=response_time_ms,
            )
            checks_by_host.setdefault(hostname, []).append(hs)

        # Build ConnectorResults
        results: list[ConnectorResult] = []
        for hostname, checks in checks_by_host.items():
            results.append(ConnectorResult(hostname=hostname, health_checks=checks))

        return results
