"""MetricsCollector orchestrator: Prometheus primary, direct scrape fallback."""
from __future__ import annotations

import logging

from app.config import ConnectorsConfig
from app.connectors.base import Connector
from app.metrics.prometheus import PrometheusClient
from app.metrics.scraper import DirectScraper
from app.models import ConnectorResult, Server, ServerMetrics

logger = logging.getLogger(__name__)


class MetricsCollector(Connector):
    def __init__(self, connectors_cfg: ConnectorsConfig) -> None:
        self.cfg = connectors_cfg

    def can_handle(self, server: Server) -> bool:
        return self.cfg.prometheus.enabled or self.cfg.node_metrics.enabled

    async def collect(self, server: Server) -> ConnectorResult:
        results = await self.collect_all([server])
        for r in results:
            if r.hostname == server.hostname:
                return r
        return ConnectorResult(hostname=server.hostname)

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Collect metrics for all servers. Prometheus first, then direct scrape fallback."""
        results: list[ConnectorResult] = []
        covered: set[str] = set()

        # 1. Prometheus (primary)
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
                    covered.add(hostname)
            except Exception:
                logger.exception("Prometheus collection failed, falling through to direct scrape")

        # 2. Direct scrape (fallback for uncovered servers)
        if self.cfg.node_metrics.enabled:
            uncovered = [s for s in servers if s.hostname not in covered]
            if uncovered:
                try:
                    scraper = DirectScraper(self.cfg.node_metrics)
                    scrape_results = await scraper.collect_all(uncovered)
                    results.extend(scrape_results)
                except Exception:
                    logger.exception("Direct scrape collection failed")

        return results
