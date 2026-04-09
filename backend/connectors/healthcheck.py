"""Sync HealthcheckConnector — port of `app/connectors/healthcheck.py`.

Single retry on transient failure (timeout/connect-error) is preserved
exactly. Status mapping (200 → up, 5xx → down, otherwise → degraded) is
unchanged.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from connectors.base import Connector
from core.app_config import HealthcheckConfig, HealthcheckEndpoint
from core.dtos import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)


class HealthcheckConnector(Connector):
    def __init__(self, config: HealthcheckConfig) -> None:
        self.config = config
        self._endpoints_by_host: dict[str, list[HealthcheckEndpoint]] = {}
        for ep in config.endpoints:
            self._endpoints_by_host.setdefault(ep.hostname, []).append(ep)

    def can_handle(self, server: Server) -> bool:
        return server.hostname in self._endpoints_by_host

    def collect(self, server: Server) -> ConnectorResult:
        with httpx.Client(timeout=self.config.timeout_seconds) as client:
            return self._collect_with_client(client, server)

    def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        results: list[ConnectorResult] = []
        with httpx.Client(timeout=self.config.timeout_seconds) as client:
            for server in servers:
                if self.can_handle(server):
                    result = self._collect_with_client(client, server)
                    if result.health_checks:
                        results.append(result)
        return results

    def _check_endpoint(
        self, client: httpx.Client, ep: HealthcheckEndpoint, hostname: str
    ) -> HealthStatus:
        max_attempts = 2
        status = "unknown"
        response_time_ms: int | None = None

        for attempt in range(max_attempts):
            try:
                start = time.monotonic()
                resp = client.get(ep.url)
                elapsed_ms = int((time.monotonic() - start) * 1000)
                response_time_ms = elapsed_ms
                if resp.status_code == ep.expected_status:
                    status = "up"
                elif resp.status_code >= 500:
                    status = "down"
                else:
                    status = "degraded"
                break
            except (httpx.TimeoutException, httpx.ConnectError):
                status = "down"
                if attempt < max_attempts - 1:
                    continue
            except (httpx.HTTPError, OSError, ValueError):
                logger.warning(
                    "Healthcheck failed for %s at %s (attempt %d)",
                    hostname,
                    ep.url,
                    attempt + 1,
                )
                status = "down"
                break

        return HealthStatus(
            source="healthcheck",
            name=ep.url,
            status=status,
            url=ep.url,
            last_check=datetime.now(timezone.utc),
            response_time_ms=response_time_ms,
        )

    def _collect_with_client(
        self, client: httpx.Client, server: Server
    ) -> ConnectorResult:
        endpoints = self._endpoints_by_host.get(server.hostname, [])
        if not endpoints:
            return ConnectorResult(hostname=server.hostname)
        return ConnectorResult(
            hostname=server.hostname,
            health_checks=[self._check_endpoint(client, ep, server.hostname) for ep in endpoints],
        )
