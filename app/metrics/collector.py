"""MetricsCollector orchestrator: Prometheus-based metrics collection."""
from __future__ import annotations

import logging

import httpx

from app.config import ConnectorsConfig
from app.connectors.base import Connector
from app.metrics.prometheus import PrometheusClient
from app.models import ConnectorResult, Server, ServerMetrics

logger = logging.getLogger(__name__)


class MetricsCollector(Connector):
    def __init__(self, connectors_cfg: ConnectorsConfig) -> None:
        self.cfg = connectors_cfg

    def can_handle(self, server: Server) -> bool:
        return self.cfg.prometheus.enabled

    async def collect(self, server: Server) -> ConnectorResult:
        results = await self.collect_all([server])
        for r in results:
            if r.hostname == server.hostname:
                return r
        return ConnectorResult(hostname=server.hostname)

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Collect metrics for all servers via Prometheus."""
        results: list[ConnectorResult] = []

        if self.cfg.prometheus.enabled:
            try:
                prom = PrometheusClient(self.cfg.prometheus)
                prom_metrics = await prom.collect_all(servers)

                for hostname, metrics in prom_metrics.items():
                    results.append(ConnectorResult(
                        hostname=hostname,
                        metrics=metrics,
                        containers=prom.container_data.get(hostname, []),
                    ))
            except httpx.HTTPError:
                logger.exception("Prometheus collection failed")

        return results
