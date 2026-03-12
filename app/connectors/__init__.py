from __future__ import annotations

import logging

from app.config import ConnectorsConfig
from app.connectors.base import Connector
from app.connectors.healthcheck import HealthcheckConnector
from app.connectors.uptime_kuma import UptimeKumaConnector
from app.metrics.collector import MetricsCollector

logger = logging.getLogger(__name__)

def create_connectors(config: ConnectorsConfig) -> list[Connector]:
    """Return list of enabled connector instances based on config."""
    connectors: list[Connector] = []

    # Metrics collector (handles both Prometheus and direct scrape)
    if config.prometheus.enabled or config.node_metrics.enabled:
        connectors.append(MetricsCollector(config))

    # Uptime Kuma
    if config.uptime_kuma.enabled:
        if config.uptime_kuma.url:
            connectors.append(UptimeKumaConnector(config.uptime_kuma))
        else:
            logger.warning("Uptime Kuma connector is enabled but no URL configured — skipping")

    # Healthchecks
    if config.healthchecks.enabled:
        if config.healthchecks.endpoints:
            connectors.append(HealthcheckConnector(config.healthchecks))
        else:
            logger.warning("Healthcheck connector is enabled but no endpoints configured — skipping")

    return connectors


__all__ = [
    "Connector",
    "UptimeKumaConnector",
    "HealthcheckConnector",
    "MetricsCollector",
    "create_connectors",
]
