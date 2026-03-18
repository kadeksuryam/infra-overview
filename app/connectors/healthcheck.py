from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from app.config import HealthcheckConfig, HealthcheckEndpoint
from app.connectors.base import Connector
from app.models import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)


class HealthcheckConnector(Connector):
    def __init__(self, config: HealthcheckConfig) -> None:
        self.config = config
        self._endpoints_by_host: dict[str, list[HealthcheckEndpoint]] = {}
        for ep in config.endpoints:
            self._endpoints_by_host.setdefault(ep.hostname, []).append(ep)

    def can_handle(self, server: Server) -> bool:
        return server.hostname in self._endpoints_by_host

    async def collect(self, server: Server) -> ConnectorResult:
        async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
            return await self._collect_with_client(client, server)

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Override to share a single HTTP client across all servers."""
        results: list[ConnectorResult] = []
        async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
            for server in servers:
                if self.can_handle(server):
                    result = await self._collect_with_client(client, server)
                    if result.health_checks:
                        results.append(result)
        return results

    async def _check_endpoint(
        self, client: httpx.AsyncClient, ep: HealthcheckEndpoint, hostname: str,
    ) -> HealthStatus:
        """Check a single endpoint with one retry on transient failure."""
        max_attempts = 2
        status = "unknown"
        response_time_ms = None

        for attempt in range(max_attempts):
            try:
                start = time.monotonic()
                resp = await client.get(ep.url)
                elapsed_ms = int((time.monotonic() - start) * 1000)
                response_time_ms = elapsed_ms
                if resp.status_code == ep.expected_status:
                    status = "up"
                elif resp.status_code >= 500:
                    status = "down"
                else:
                    status = "degraded"
                break  # success, no retry needed
            except (httpx.TimeoutException, httpx.ConnectError):
                status = "down"
                if attempt < max_attempts - 1:
                    continue  # retry once on transient failure
            except (httpx.HTTPError, OSError, ValueError):
                logger.warning("Healthcheck failed for %s at %s (attempt %d)", hostname, ep.url, attempt + 1)
                status = "down"
                break  # non-transient error, don't retry

        return HealthStatus(
            source="healthcheck",
            name=ep.url,
            status=status,
            url=ep.url,
            last_check=datetime.now(timezone.utc),
            response_time_ms=response_time_ms,
        )

    async def _collect_with_client(self, client: httpx.AsyncClient, server: Server) -> ConnectorResult:
        endpoints = self._endpoints_by_host.get(server.hostname, [])
        if not endpoints:
            return ConnectorResult(hostname=server.hostname)

        health_checks: list[HealthStatus] = []
        for ep in endpoints:
            hs = await self._check_endpoint(client, ep, server.hostname)
            health_checks.append(hs)

        return ConnectorResult(hostname=server.hostname, health_checks=health_checks)
