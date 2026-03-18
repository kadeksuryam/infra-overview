from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

import httpx

from app.config import UptimeKumaConfig
from app.connectors.base import Connector
from app.models import ConnectorResult, HealthStatus, Server

logger = logging.getLogger(__name__)

STATUS_MAP = {
    0: "down",
    1: "up",
    2: "pending",
    3: "maintenance",
}

_CACHE_TTL = 300  # 5 minutes TTL for monitor cache


class UptimeKumaConnector(Connector):
    def __init__(self, config: UptimeKumaConfig) -> None:
        self.config = config
        self._monitors_cache: dict[str, list[HealthStatus]] | None = None
        self._cache_time: float = 0
        self._cache_lock = asyncio.Lock()
        self._client: httpx.AsyncClient | None = None

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            headers: dict[str, str] = {}
            if self.config.api_key:
                headers["Authorization"] = f"Bearer {self.config.api_key}"
            self._client = httpx.AsyncClient(timeout=30, headers=headers)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    def can_handle(self, server: Server) -> bool:
        return self.config.enabled and bool(self.config.url)

    async def fetch_monitors(self) -> dict[str, list[HealthStatus]]:
        """Fetch all monitors and group by hostname tag."""
        if not self.config.url:
            return {}
        result: dict[str, list[HealthStatus]] = {}
        try:
            client = self._ensure_client()
            resp = await client.get(
                f"{self.config.url}/api/status-page/default",
            )
            resp.raise_for_status()
            data = resp.json()

            monitors = data.get("publicGroupList", [])
            for group in monitors:
                for monitor in group.get("monitorList", []):
                    hostname = None
                    # Check tags for hostname mapping
                    for tag in monitor.get("tags", []):
                        if tag.get("name") == "hostname":
                            hostname = tag.get("value")
                            break
                    # Fall back to monitor name
                    if not hostname:
                        hostname = monitor.get("name", "").strip()

                    if not hostname:
                        logger.debug("Skipping monitor with empty hostname: %s", monitor.get("name"))
                        continue

                    status_code = monitor.get("status", -1)
                    hs = HealthStatus(
                        source="uptime_kuma",
                        name=monitor.get("name", ""),
                        status=STATUS_MAP.get(status_code, "unknown"),
                        url=monitor.get("url"),
                        last_check=datetime.now(timezone.utc),
                        response_time_ms=monitor.get("avgPing"),
                    )
                    result.setdefault(hostname, []).append(hs)
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logger.warning("Failed to fetch Uptime Kuma monitors: %s", e)
        self._monitors_cache = result
        self._cache_time = time.monotonic()
        return result

    async def collect(self, server: Server) -> ConnectorResult:
        async with self._cache_lock:
            now = time.monotonic()
            if self._monitors_cache is None or (now - self._cache_time) > _CACHE_TTL:
                await self.fetch_monitors()
        monitors = (self._monitors_cache or {}).get(server.hostname, [])
        return ConnectorResult(
            hostname=server.hostname,
            health_checks=monitors,
        )

    def invalidate_cache(self) -> None:
        """Clear cached monitors so the next collect re-fetches from API."""
        self._monitors_cache = None

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Batch collect: fetch monitors once, then distribute to servers."""
        await self.fetch_monitors()
        results: list[ConnectorResult] = []
        for server in servers:
            result = await self.collect(server)
            if result.health_checks:
                results.append(result)
        return results
