"""Sync MetricsCollector orchestrator — port of `app/metrics/collector.py`."""
from __future__ import annotations

import logging

import httpx

from connectors.base import Connector
from connectors.prometheus import PrometheusClient
from core.app_config import ConnectorsConfig
from core.dtos import ConnectorResult, Server

logger = logging.getLogger(__name__)


class MetricsCollector(Connector):
    def __init__(self, connectors_cfg: ConnectorsConfig) -> None:
        self.cfg = connectors_cfg

    def can_handle(self, server: Server) -> bool:
        return self.cfg.prometheus.enabled

    def collect(self, server: Server) -> ConnectorResult:
        for r in self.collect_all([server]):
            if r.hostname == server.hostname:
                return r
        return ConnectorResult(hostname=server.hostname)

    def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        results: list[ConnectorResult] = []

        if self.cfg.prometheus.enabled:
            try:
                prom = PrometheusClient(self.cfg.prometheus)
                prom_metrics = prom.collect_all(servers)

                for hostname, metrics in prom_metrics.items():
                    results.append(
                        ConnectorResult(
                            hostname=hostname,
                            metrics=metrics,
                            containers=prom.container_data.get(hostname, []),
                        )
                    )
            except httpx.HTTPError:
                logger.exception("Prometheus collection failed")

        return results
