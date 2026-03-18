from __future__ import annotations

import logging

from app.config import ConnectorsConfig
from app.connectors.base import Connector
from app.connectors.uptime_kuma import UptimeKumaConnector

logger = logging.getLogger(__name__)

def create_connectors(config: ConnectorsConfig) -> list[Connector]:
    """Return list of enabled connector instances based on config."""
    connectors: list[Connector] = []

    # Metrics collector (handles both Prometheus and direct scrape)
    # Lazy import to avoid circular dependency: collector -> base -> __init__ -> collector
    if config.prometheus.enabled:
        from app.metrics.collector import MetricsCollector
        connectors.append(MetricsCollector(config))

    # Uptime Kuma
    if config.uptime_kuma.enabled:
        if config.uptime_kuma.url:
            connectors.append(UptimeKumaConnector(config.uptime_kuma))
        else:
            logger.warning("Uptime Kuma connector is enabled but no URL configured — skipping")

    # Probe collector (blackbox_exporter via Prometheus)
    if config.prometheus.enabled:
        from app.connectors.probe import ProbeCollector
        connectors.append(ProbeCollector(config.prometheus))

    return connectors


__all__ = [
    "Connector",
    "UptimeKumaConnector",
    "create_connectors",
    "ProbeCollector",
]
