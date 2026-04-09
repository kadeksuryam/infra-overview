"""Connector factory — port of `app/connectors/__init__.py`."""
from __future__ import annotations

import logging

from connectors.base import Connector
from connectors.uptime_kuma import UptimeKumaConnector
from core.app_config import ConnectorsConfig

logger = logging.getLogger(__name__)


def create_connectors(config: ConnectorsConfig) -> list[Connector]:
    """Return list of enabled connector instances based on config."""
    connectors: list[Connector] = []

    if config.prometheus.enabled:
        from connectors.collector import MetricsCollector  # local import to avoid cycle

        connectors.append(MetricsCollector(config))

    if config.uptime_kuma.enabled:
        if config.uptime_kuma.url:
            connectors.append(UptimeKumaConnector(config.uptime_kuma))
        else:
            logger.warning(
                "Uptime Kuma connector is enabled but no URL configured — skipping"
            )

    if config.prometheus.enabled:
        from connectors.probe_collector import ProbeCollector

        connectors.append(ProbeCollector(config.prometheus))

    return connectors


__all__ = ["Connector", "UptimeKumaConnector", "create_connectors"]
