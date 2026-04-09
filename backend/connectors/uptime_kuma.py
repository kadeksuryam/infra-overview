"""Sync UptimeKumaConnector — port of `app/connectors/uptime_kuma.py`.

The asyncio.Lock becomes threading.Lock since the new sync code may be
called from a ThreadPoolExecutor inside the scheduler. The 5-minute monitor
cache and the status-code → text-status map are unchanged.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

import httpx

from connectors.base import Connector
from core.app_config import UptimeKumaConfig
from core.dtos import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)

STATUS_MAP = {
    0: "down",
    1: "up",
    2: "pending",
    3: "maintenance",
}

_CACHE_TTL = 300  # 5 minutes


class UptimeKumaConnector(Connector):
    def __init__(self, config: UptimeKumaConfig) -> None:
        self.config = config
        self._monitors_cache: dict[str, list[HealthStatus]] | None = None
        self._cache_time: float = 0
        self._cache_lock = threading.Lock()
        self._client: httpx.Client | None = None

    def _ensure_client(self) -> httpx.Client:
        if self._client is None:
            headers: dict[str, str] = {}
            if self.config.api_key:
                headers["Authorization"] = f"Bearer {self.config.api_key}"
            self._client = httpx.Client(timeout=30, headers=headers)
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def can_handle(self, server: Server) -> bool:
        return self.config.enabled and bool(self.config.url)

    def fetch_monitors(self) -> dict[str, list[HealthStatus]]:
        if not self.config.url:
            return {}
        result: dict[str, list[HealthStatus]] = {}
        try:
            client = self._ensure_client()
            resp = client.get(f"{self.config.url}/api/status-page/default")
            resp.raise_for_status()
            data = resp.json()

            for group in data.get("publicGroupList", []):
                for monitor in group.get("monitorList", []):
                    hostname = None
                    for tag in monitor.get("tags", []):
                        if tag.get("name") == "hostname":
                            hostname = tag.get("value")
                            break
                    if not hostname:
                        hostname = monitor.get("name", "").strip()
                    if not hostname:
                        logger.debug(
                            "Skipping monitor with empty hostname: %s",
                            monitor.get("name"),
                        )
                        continue

                    status_code = monitor.get("status", -1)
                    result.setdefault(hostname, []).append(
                        HealthStatus(
                            source="uptime_kuma",
                            name=monitor.get("name", ""),
                            status=STATUS_MAP.get(status_code, "unknown"),
                            url=monitor.get("url"),
                            last_check=datetime.now(timezone.utc),
                            response_time_ms=monitor.get("avgPing"),
                        )
                    )
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logger.warning("Failed to fetch Uptime Kuma monitors: %s", e)
        self._monitors_cache = result
        self._cache_time = time.monotonic()
        return result

    def collect(self, server: Server) -> ConnectorResult:
        with self._cache_lock:
            now = time.monotonic()
            if (
                self._monitors_cache is None
                or (now - self._cache_time) > _CACHE_TTL
            ):
                self.fetch_monitors()
        monitors = (self._monitors_cache or {}).get(server.hostname, [])
        return ConnectorResult(hostname=server.hostname, health_checks=monitors)

    def invalidate_cache(self) -> None:
        self._monitors_cache = None

    def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        self.fetch_monitors()
        results: list[ConnectorResult] = []
        for server in servers:
            result = self.collect(server)
            if result.health_checks:
                results.append(result)
        return results
