from __future__ import annotations

import logging
import time

import httpx

from app.config import ProviderConfig
from app.models import DiscoveredResource, DiscoveredServer
from app.providers.base import CloudProvider
from app.retry import retry_async

logger = logging.getLogger(__name__)

HETZNER_ROBOT_API = "https://robot-ws.your-server.de"
_RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError)
_CACHE_TTL = 3600  # 1 hour


# Hetzner datacenter prefix → location info
_DC_LOCATIONS: dict[str, dict[str, str]] = {
    "FSN": {"city": "Falkenstein", "country": "DE", "network_zone": "eu-central"},
    "NBG": {"city": "Nuremberg", "country": "DE", "network_zone": "eu-central"},
    "HEL": {"city": "Helsinki", "country": "FI", "network_zone": "eu-central"},
}


class HetznerRobotProvider(CloudProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._username = config.extras.get("username") or config.resolve_env("username_env")
        self._password = config.extras.get("password") or config.resolve_env("password_env")
        self._client: httpx.AsyncClient | None = None
        self._pricing_cache: dict[str, float] | None = None
        self._pricing_cache_time: float = 0

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "username", "label": "Username", "type": "text", "required": True},
            {"name": "password", "label": "Password", "type": "password", "required": True},
        ]

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        username = credentials.get("username", "")
        password = credentials.get("password", "")
        if not username or not password:
            return {"ok": False, "error": "Username and password required"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{HETZNER_ROBOT_API}/server",
                    auth=httpx.BasicAuth(username, password),
                )
                resp.raise_for_status()
                servers = len(resp.json())
                # Also check storage boxes
                sb_resp = await client.get(
                    f"{HETZNER_ROBOT_API}/storagebox",
                    auth=httpx.BasicAuth(username, password),
                )
                storageboxes = len(sb_resp.json()) if sb_resp.status_code == 200 else 0
                parts = []
                if servers:
                    parts.append(f"{servers} server{'s' if servers != 1 else ''}")
                if storageboxes:
                    parts.append(f"{storageboxes} storage box{'es' if storageboxes != 1 else ''}")
                msg = f"Connected. Found {', '.join(parts)}." if parts else "Connected. No resources found."
                return {"ok": True, "message": msg}
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return {"ok": False, "error": "Invalid credentials"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _auth(self) -> httpx.BasicAuth | None:
        if self._username and self._password:
            return httpx.BasicAuth(self._username, self._password)
        return None

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30, auth=self._auth())
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _fetch_pricing(self) -> dict[str, float]:
        """Fetch product pricing from Robot API, falling back to static table.

        Returns {product_id: monthly_price}.
        The /order/server/product endpoint often requires ordering permissions
        that read-only Robot accounts don't have, so we fall back to a static
        price table for well-known products.
        """
        now = time.monotonic()
        if self._pricing_cache is not None and (now - self._pricing_cache_time) < _CACHE_TTL:
            return self._pricing_cache
        pricing: dict[str, float] = {}  # populated from API if available
        try:
            client = self._ensure_client()
            resp = await client.get(f"{HETZNER_ROBOT_API}/order/server/product")
            resp.raise_for_status()
            for entry in resp.json():
                p = entry.get("product", {})
                pid = p.get("id")
                prices = p.get("prices", [])
                if pid and prices:
                    price_obj = prices[0].get("price", {})
                    monthly = price_obj.get("net")
                    if monthly is not None:
                        try:
                            pricing[pid] = float(monthly)  # override static with live
                        except (ValueError, TypeError):
                            pass
        except httpx.HTTPError:
            logger.debug("Could not fetch Robot product pricing for %s — using static fallback", self.config.name)
        except (KeyError, TypeError, ValueError):
            logger.debug("Unexpected Robot pricing response for %s — using static fallback", self.config.name)
        self._pricing_cache = pricing
        self._pricing_cache_time = now
        return pricing

    async def discover_servers(self) -> list[DiscoveredServer]:
        auth = self._auth()
        if not auth:
            logger.warning("No credentials for Hetzner Robot provider %s", self.config.name)
            return []
        return await retry_async(
            self._discover_servers_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    async def _discover_servers_inner(self) -> list[DiscoveredServer]:
        servers: list[DiscoveredServer] = []
        try:
            client = self._ensure_client()
            pricing = await self._fetch_pricing()
            resp = await client.get(f"{HETZNER_ROBOT_API}/server")
            resp.raise_for_status()
            for entry in resp.json():
                s = entry.get("server", {})
                ip_list = s.get("ip", [])
                ip_public = ip_list[0] if isinstance(ip_list, list) and ip_list else (ip_list if isinstance(ip_list, str) else None)

                # Location from datacenter code (e.g. "FSN1-DC14" → prefix "FSN")
                dc = s.get("dc") or ""
                dc_prefix = dc.split("-")[0].rstrip("0123456789") if dc else ""
                loc_info = _DC_LOCATIONS.get(dc_prefix, {})

                # Product pricing (won't match auction servers — that's expected)
                product = s.get("product")
                cost_monthly = pricing.get(product) if product else None

                servers.append(DiscoveredServer(
                    hostname=s.get("server_name", s.get("server_ip", "unknown")),
                    provider="hetzner_robot",
                    provider_name=self.config.name,
                    project=self.config.name,
                    status="running" if s.get("status") == "ready" else "unknown",
                    ip_public=ip_public,
                    server_type=product,
                    location=dc or None,
                    location_city=loc_info.get("city"),
                    location_country=loc_info.get("country"),
                    network_zone=loc_info.get("network_zone"),
                    cost_monthly_eur=cost_monthly,
                ))
        except httpx.HTTPError:
            logger.exception("Failed to discover servers from Hetzner Robot provider %s", self.config.name)
        return servers

    async def discover_resources(self) -> list[DiscoveredResource]:
        auth = self._auth()
        if not auth:
            return []
        return await retry_async(
            self._discover_resources_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    async def _discover_resources_inner(self) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        try:
            client = self._ensure_client()
            resp = await client.get(f"{HETZNER_ROBOT_API}/storagebox")
            resp.raise_for_status()
            for entry in resp.json():
                sb = entry.get("storagebox", {})
                resources.append(DiscoveredResource(
                    type="storage_box",
                    name=sb.get("name", f"storagebox-{sb.get('id', 'unknown')}"),
                    provider="hetzner_robot",
                    provider_name=self.config.name,
                    project=self.config.name,
                    details={
                        "disk_quota_tb": sb.get("disk_quota", 0) / 1024 if sb.get("disk_quota") else None,
                        "disk_usage_gb": sb.get("disk_usage"),
                        "location": sb.get("location"),
                    },
                ))
        except httpx.HTTPError:
            logger.exception("Failed to discover storage boxes from Hetzner Robot provider %s", self.config.name)
        return resources
