"""Hetzner Robot provider — sync port of `app/providers/hetzner_robot.py`.

Mechanical async→sync conversion. The `/order/server/product` fallback
behaviour is preserved (read-only Robot accounts can't query it, so
pricing falls back to whatever the static map yields).
"""
from __future__ import annotations

import logging
import time

import httpx

from core.app_config import ProviderConfig
from core.dtos import DiscoveredResource, DiscoveredServer
from core.retry import retry_sync
from providers.base import CloudProvider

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
        self._client: httpx.Client | None = None
        self._pricing_cache: dict[str, float] | None = None
        self._pricing_cache_time: float = 0

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "username", "label": "Username", "type": "text", "required": True},
            {"name": "password", "label": "Password", "type": "password", "required": True},
        ]

    @staticmethod
    def test_connection(credentials: dict) -> dict:
        username = credentials.get("username", "")
        password = credentials.get("password", "")
        if not username or not password:
            return {"ok": False, "error": "Username and password required"}
        try:
            with httpx.Client(timeout=10) as client:
                resp = client.get(
                    f"{HETZNER_ROBOT_API}/server",
                    auth=httpx.BasicAuth(username, password),
                )
                resp.raise_for_status()
                servers = len(resp.json())
                sb_resp = client.get(
                    f"{HETZNER_ROBOT_API}/storagebox",
                    auth=httpx.BasicAuth(username, password),
                )
                storageboxes = len(sb_resp.json()) if sb_resp.status_code == 200 else 0
                parts = []
                if servers:
                    parts.append(f"{servers} server{'s' if servers != 1 else ''}")
                if storageboxes:
                    parts.append(
                        f"{storageboxes} storage box{'es' if storageboxes != 1 else ''}"
                    )
                msg = (
                    f"Connected. Found {', '.join(parts)}."
                    if parts
                    else "Connected. No resources found."
                )
                return {"ok": True, "message": msg}
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return {"ok": False, "error": "Invalid credentials"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}

    def _auth(self) -> httpx.BasicAuth | None:
        if self._username and self._password:
            return httpx.BasicAuth(self._username, self._password)
        return None

    def _ensure_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30, auth=self._auth())
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _fetch_pricing(self) -> dict[str, float]:
        """Fetch product pricing from Robot API.

        The /order/server/product endpoint requires ordering permissions
        most read-only Robot accounts don't have — log at debug and return
        what we have.
        """
        now = time.monotonic()
        if (
            self._pricing_cache is not None
            and (now - self._pricing_cache_time) < _CACHE_TTL
        ):
            return self._pricing_cache
        pricing: dict[str, float] = {}
        try:
            client = self._ensure_client()
            resp = client.get(f"{HETZNER_ROBOT_API}/order/server/product")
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
                            pricing[pid] = float(monthly)
                        except (ValueError, TypeError):
                            pass
        except httpx.HTTPError:
            logger.debug(
                "Could not fetch Robot product pricing for %s — using static fallback",
                self.config.name,
            )
        except (KeyError, TypeError, ValueError):
            logger.debug(
                "Unexpected Robot pricing response for %s — using static fallback",
                self.config.name,
            )
        self._pricing_cache = pricing
        self._pricing_cache_time = now
        return pricing

    def discover_servers(self) -> list[DiscoveredServer]:
        if not self._auth():
            logger.warning(
                "No credentials for Hetzner Robot provider %s", self.config.name
            )
            return []
        return retry_sync(
            self._discover_servers_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    def _discover_servers_inner(self) -> list[DiscoveredServer]:
        servers: list[DiscoveredServer] = []
        try:
            client = self._ensure_client()
            pricing = self._fetch_pricing()
            resp = client.get(f"{HETZNER_ROBOT_API}/server")
            resp.raise_for_status()
            for entry in resp.json():
                s = entry.get("server", {})
                ip_list = s.get("ip", [])
                if isinstance(ip_list, list) and ip_list:
                    ip_public = ip_list[0]
                elif isinstance(ip_list, str):
                    ip_public = ip_list
                else:
                    ip_public = None

                dc = s.get("dc") or ""
                dc_prefix = dc.split("-")[0].rstrip("0123456789") if dc else ""
                loc_info = _DC_LOCATIONS.get(dc_prefix, {})

                product = s.get("product")
                cost_monthly = pricing.get(product) if product else None

                servers.append(
                    DiscoveredServer(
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
                    )
                )
        except httpx.HTTPError:
            logger.exception(
                "Failed to discover servers from Hetzner Robot provider %s",
                self.config.name,
            )
        return servers

    def discover_resources(self) -> list[DiscoveredResource]:
        if not self._auth():
            return []
        return retry_sync(
            self._discover_resources_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    def _discover_resources_inner(self) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        try:
            client = self._ensure_client()
            resp = client.get(f"{HETZNER_ROBOT_API}/storagebox")
            resp.raise_for_status()
            for entry in resp.json():
                sb = entry.get("storagebox", {})
                resources.append(
                    DiscoveredResource(
                        type="storage_box",
                        name=sb.get("name", f"storagebox-{sb.get('id', 'unknown')}"),
                        provider="hetzner_robot",
                        provider_name=self.config.name,
                        project=self.config.name,
                        details={
                            "disk_quota_tb": sb.get("disk_quota", 0) / 1024
                            if sb.get("disk_quota")
                            else None,
                            "disk_usage_gb": sb.get("disk_usage"),
                            "location": sb.get("location"),
                        },
                    )
                )
        except httpx.HTTPError:
            logger.exception(
                "Failed to discover storage boxes from Hetzner Robot provider %s",
                self.config.name,
            )
        return resources
