"""Hetzner Cloud provider — sync port of `app/providers/hetzner_cloud.py`.

The conversion is mechanical: `httpx.AsyncClient` → `httpx.Client`, all
`async`/`await` removed, `retry_async` → `retry_sync`. Pricing math,
pagination, server-type caching, and the hourly→current-month billing
calculation are preserved verbatim — these are the bits the cost reports
depend on.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from core.app_config import ProviderConfig
from core.dtos import DiscoveredResource, DiscoveredServer, ServerTypeInfo
from core.retry import retry_sync
from providers.base import CloudProvider

logger = logging.getLogger(__name__)

HETZNER_CLOUD_API = "https://api.hetzner.cloud/v1"
_MAX_PAGES = 100
_RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError)
_CACHE_TTL = 3600  # 1 hour TTL for pricing and server type caches


class HetznerCloudProvider(CloudProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._token = config.extras.get("token") or config.resolve_env("token_env")
        self._pricing_cache: dict[str, dict[str, float]] | None = None
        self._server_types_cache: dict[str, dict] | None = None
        self._pricing_cache_time: float = 0
        self._server_types_cache_time: float = 0
        self._client: httpx.Client | None = None

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [{"name": "token", "label": "API Token", "type": "password", "required": True}]

    @staticmethod
    def test_connection(credentials: dict) -> dict:
        token = credentials.get("token", "")
        if not token:
            return {"ok": False, "error": "No token provided"}
        try:
            with httpx.Client(timeout=10) as client:
                resp = client.get(
                    f"{HETZNER_CLOUD_API}/servers",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"per_page": 1},
                )
                resp.raise_for_status()
                total = (
                    resp.json()
                    .get("meta", {})
                    .get("pagination", {})
                    .get("total_entries", 0)
                )
                return {
                    "ok": True,
                    "message": f"Connected. Found {total} server{'s' if total != 1 else ''}.",
                }
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                return {"ok": False, "error": "Invalid API token"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:  # noqa: BLE001 — surface message verbatim
            return {"ok": False, "error": str(e)}

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    def _ensure_client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(timeout=30, headers=self._headers())
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def _fetch_pricing(self) -> dict[str, dict[str, float]]:
        """Fetch pricing per server type. Returns {name: {"monthly": ..., "hourly": ...}}."""
        now = time.monotonic()
        if (
            self._pricing_cache is not None
            and (now - self._pricing_cache_time) < _CACHE_TTL
        ):
            return self._pricing_cache
        try:
            client = self._ensure_client()
            resp = client.get(f"{HETZNER_CLOUD_API}/pricing")
            resp.raise_for_status()
            data = resp.json()
            pricing: dict[str, dict[str, float]] = {}
            for st in data.get("pricing", {}).get("server_types", []):
                name = st.get("name")
                prices = st.get("prices", [])
                if prices:
                    entry: dict[str, float] = {}
                    monthly = prices[0].get("price_monthly", {}).get("net")
                    hourly = prices[0].get("price_hourly", {}).get("net")
                    if monthly is not None:
                        entry["monthly"] = float(monthly)
                    if hourly is not None:
                        entry["hourly"] = float(hourly)
                    if entry:
                        pricing[name] = entry
            self._pricing_cache = pricing
            self._pricing_cache_time = now
            return pricing
        except (httpx.HTTPError, KeyError, ValueError):
            logger.exception(
                "Failed to fetch Hetzner Cloud pricing for %s", self.config.name
            )
            return {}

    def _fetch_server_types(self) -> dict[str, dict]:
        now = time.monotonic()
        if (
            self._server_types_cache is not None
            and (now - self._server_types_cache_time) < _CACHE_TTL
        ):
            return self._server_types_cache
        try:
            client = self._ensure_client()
            specs: dict[str, dict] = {}
            page = 1
            while True:
                resp = client.get(
                    f"{HETZNER_CLOUD_API}/server_types",
                    params={"page": page, "per_page": 50},
                )
                resp.raise_for_status()
                data = resp.json()
                for st in data.get("server_types", []):
                    name = st.get("name")
                    if name:
                        specs[name] = {
                            "cpu_cores": st.get("cores"),
                            "ram_gb": round(st.get("memory", 0), 1),
                            "disk_gb": st.get("disk"),
                            "cpu_type": st.get("cpu_type", "shared"),
                        }
                meta = data.get("meta", {}).get("pagination", {})
                if page >= meta.get("last_page", 1) or page >= _MAX_PAGES:
                    break
                page += 1
            self._server_types_cache = specs
            self._server_types_cache_time = now
            return specs
        except (httpx.HTTPError, KeyError, ValueError):
            logger.exception("Failed to fetch server types for %s", self.config.name)
            return {}

    def discover_servers(self) -> list[DiscoveredServer]:
        if not self._token:
            logger.warning("No token for Hetzner Cloud provider %s", self.config.name)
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
            type_specs = self._fetch_server_types()
            page = 1
            while True:
                resp = client.get(
                    f"{HETZNER_CLOUD_API}/servers",
                    params={"page": page, "per_page": 50},
                )
                resp.raise_for_status()
                data = resp.json()
                for s in data.get("servers", []):
                    server_type_name = s.get("server_type", {}).get("name")
                    public_net = s.get("public_net", {})
                    ip_public = public_net.get("ipv4", {}).get("ip")
                    private_nets = s.get("private_net") or []
                    ip_private = (
                        private_nets[0].get("ip")
                        if private_nets and isinstance(private_nets[0], dict)
                        else None
                    )
                    created = None
                    if s.get("created"):
                        try:
                            created = datetime.fromisoformat(
                                s["created"].replace("Z", "+00:00")
                            )
                        except (ValueError, TypeError):
                            pass
                    status_map = {
                        "running": "running",
                        "off": "off",
                        "initializing": "running",
                    }
                    specs = type_specs.get(server_type_name, {})

                    dc = s.get("datacenter", {})
                    dc_location = dc.get("location", {})

                    included_traffic_bytes = s.get("included_traffic")
                    outgoing_traffic_bytes = s.get("outgoing_traffic")
                    included_traffic_gb = (
                        round(included_traffic_bytes / (1024**3))
                        if included_traffic_bytes
                        else None
                    )
                    outgoing_traffic_gb = (
                        round(outgoing_traffic_bytes / (1024**3), 2)
                        if outgoing_traffic_bytes
                        else None
                    )

                    price_info = pricing.get(server_type_name, {})
                    cost_monthly = price_info.get("monthly")

                    # Current billing usage: hourly_rate * hours elapsed this month
                    current_usage = None
                    hourly_rate = price_info.get("hourly")
                    if hourly_rate:
                        now_utc = datetime.now(timezone.utc)
                        billing_start = now_utc.replace(
                            day=1, hour=0, minute=0, second=0, microsecond=0
                        )
                        effective_start = (
                            max(billing_start, created)
                            if created and created > billing_start
                            else billing_start
                        )
                        hours_elapsed = (now_utc - effective_start).total_seconds() / 3600
                        current_usage = round(hourly_rate * hours_elapsed, 2)

                    servers.append(
                        DiscoveredServer(
                            hostname=s["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            status=status_map.get(s.get("status", ""), "unknown"),
                            ip_public=ip_public,
                            ip_private=ip_private,
                            server_type=server_type_name,
                            location=dc.get("name"),
                            location_city=dc_location.get("city"),
                            location_country=dc_location.get("country"),
                            network_zone=dc_location.get("network_zone"),
                            provider_id=str(s["id"]),
                            cpu_cores=specs.get("cpu_cores"),
                            ram_gb=specs.get("ram_gb"),
                            disk_gb=specs.get("disk_gb"),
                            included_traffic_gb=included_traffic_gb,
                            outgoing_traffic_gb=outgoing_traffic_gb,
                            current_usage_eur=current_usage,
                            cost_monthly_eur=cost_monthly,
                            created=created,
                        )
                    )
                meta = data.get("meta", {}).get("pagination", {})
                if page >= meta.get("last_page", 1) or page >= _MAX_PAGES:
                    break
                page += 1
        except httpx.HTTPError:
            logger.exception(
                "Failed to discover servers from Hetzner Cloud provider %s",
                self.config.name,
            )
        return servers

    def list_server_types(self) -> list[ServerTypeInfo]:
        if not self._token:
            return []
        result: list[ServerTypeInfo] = []
        try:
            pricing = self._fetch_pricing()
            type_specs = self._fetch_server_types()
            for name, specs in type_specs.items():
                price_info = pricing.get(name, {})
                result.append(
                    ServerTypeInfo(
                        name=name,
                        provider="hetzner_cloud",
                        cpu_cores=specs.get("cpu_cores", 0),
                        ram_gb=specs.get("ram_gb", 0),
                        disk_gb=specs.get("disk_gb"),
                        cpu_type=specs.get("cpu_type", "shared"),
                        cost_monthly=price_info.get("monthly"),
                        cost_currency="EUR",
                    )
                )
        except (httpx.HTTPError, KeyError, ValueError):
            logger.exception("Failed to list server types for %s", self.config.name)
        return result

    def discover_resources(self) -> list[DiscoveredResource]:
        if not self._token:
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
            # Volumes
            try:
                resp = client.get(f"{HETZNER_CLOUD_API}/volumes")
                resp.raise_for_status()
                for v in resp.json().get("volumes", []):
                    server_id = v.get("server")
                    attached_to = str(server_id) if server_id else None
                    resources.append(
                        DiscoveredResource(
                            type="volume",
                            name=v["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={
                                "size_gb": v.get("size"),
                                "location": v.get("location", {}).get("name"),
                            },
                            attached_to=attached_to,
                        )
                    )
            except httpx.HTTPError:
                logger.exception("Failed to fetch volumes for %s", self.config.name)

            # Floating IPs
            try:
                resp = client.get(f"{HETZNER_CLOUD_API}/floating_ips")
                resp.raise_for_status()
                for fip in resp.json().get("floating_ips", []):
                    attached_to = str(fip["server"]) if fip.get("server") else None
                    resources.append(
                        DiscoveredResource(
                            type="floating_ip",
                            name=fip.get("description") or fip.get("ip", "unknown"),
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={"ip": fip.get("ip"), "type": fip.get("type")},
                            attached_to=attached_to,
                        )
                    )
            except httpx.HTTPError:
                logger.exception(
                    "Failed to fetch floating IPs for %s", self.config.name
                )

            # Networks
            try:
                resp = client.get(f"{HETZNER_CLOUD_API}/networks")
                resp.raise_for_status()
                for n in resp.json().get("networks", []):
                    resources.append(
                        DiscoveredResource(
                            type="network",
                            name=n["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={"ip_range": n.get("ip_range")},
                        )
                    )
            except httpx.HTTPError:
                logger.exception("Failed to fetch networks for %s", self.config.name)

        except httpx.HTTPError:
            logger.exception(
                "Failed to discover resources from Hetzner Cloud provider %s",
                self.config.name,
            )
        return resources
