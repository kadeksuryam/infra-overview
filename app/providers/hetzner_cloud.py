from __future__ import annotations

import logging
from datetime import datetime

import httpx

from app.config import ProviderConfig
from app.models import DiscoveredResource, DiscoveredServer, ServerTypeInfo
from app.providers.base import CloudProvider
from app.retry import retry_async

logger = logging.getLogger(__name__)

HETZNER_CLOUD_API = "https://api.hetzner.cloud/v1"
_MAX_PAGES = 100
_RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError)
_CACHE_TTL = 3600  # 1 hour TTL for pricing and server type caches


class HetznerCloudProvider(CloudProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._token = config.extras.get("token") or config.resolve_env("token_env")
        self._pricing_cache: dict[str, float] | None = None
        self._server_types_cache: dict[str, dict] | None = None
        self._pricing_cache_time: float = 0
        self._server_types_cache_time: float = 0

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [{"name": "token", "label": "API Token", "type": "password", "required": True}]

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        token = credentials.get("token", "")
        if not token:
            return {"ok": False, "error": "No token provided"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{HETZNER_CLOUD_API}/servers",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"per_page": 1},
                )
                resp.raise_for_status()
                total = resp.json().get("meta", {}).get("pagination", {}).get("total_entries", 0)
                return {"ok": True, "message": f"Connected. Found {total} server{'s' if total != 1 else ''}."}
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                return {"ok": False, "error": "Invalid API token"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}"}

    async def _fetch_pricing(self, client: httpx.AsyncClient) -> dict[str, float]:
        import time
        now = time.monotonic()
        if self._pricing_cache is not None and (now - self._pricing_cache_time) < _CACHE_TTL:
            return self._pricing_cache
        try:
            resp = await client.get(
                f"{HETZNER_CLOUD_API}/pricing",
                headers=self._headers(),
            )
            resp.raise_for_status()
            data = resp.json()
            pricing: dict[str, float] = {}
            for st in data.get("pricing", {}).get("server_types", []):
                name = st.get("name")
                # Use net price for location-based pricing
                prices = st.get("prices", [])
                if prices:
                    monthly = prices[0].get("price_monthly", {}).get("net")
                    if monthly is not None:
                        pricing[name] = float(monthly)
            self._pricing_cache = pricing
            self._pricing_cache_time = now
            return pricing
        except (httpx.HTTPError, KeyError, ValueError):
            logger.exception("Failed to fetch Hetzner Cloud pricing for %s", self.config.name)
            return {}

    async def _fetch_server_types(self, client: httpx.AsyncClient) -> dict[str, dict]:
        """Fetch server type specs (CPU, RAM, disk) and cache them."""
        import time
        now = time.monotonic()
        if self._server_types_cache is not None and (now - self._server_types_cache_time) < _CACHE_TTL:
            return self._server_types_cache
        try:
            specs: dict[str, dict] = {}
            page = 1
            while True:
                resp = await client.get(
                    f"{HETZNER_CLOUD_API}/server_types",
                    headers=self._headers(),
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

    async def discover_servers(self) -> list[DiscoveredServer]:
        if not self._token:
            logger.warning("No token for Hetzner Cloud provider %s", self.config.name)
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
            async with httpx.AsyncClient(timeout=30) as client:
                pricing = await self._fetch_pricing(client)
                type_specs = await self._fetch_server_types(client)
                page = 1
                while True:
                    resp = await client.get(
                        f"{HETZNER_CLOUD_API}/servers",
                        headers=self._headers(),
                        params={"page": page, "per_page": 50},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    for s in data.get("servers", []):
                        server_type_name = s.get("server_type", {}).get("name")
                        public_net = s.get("public_net", {})
                        ip_public = public_net.get("ipv4", {}).get("ip")
                        private_nets = s.get("private_net") or []
                        ip_private = private_nets[0].get("ip") if private_nets and isinstance(private_nets[0], dict) else None
                        created = None
                        if s.get("created"):
                            try:
                                created = datetime.fromisoformat(s["created"].replace("Z", "+00:00"))
                            except (ValueError, TypeError):
                                pass
                        status_map = {"running": "running", "off": "off", "initializing": "running"}
                        specs = type_specs.get(server_type_name, {})
                        servers.append(DiscoveredServer(
                            hostname=s["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            status=status_map.get(s.get("status", ""), "unknown"),
                            ip_public=ip_public,
                            ip_private=ip_private,
                            server_type=server_type_name,
                            location=s.get("datacenter", {}).get("name"),
                            provider_id=str(s["id"]),
                            cpu_cores=specs.get("cpu_cores"),
                            ram_gb=specs.get("ram_gb"),
                            disk_gb=specs.get("disk_gb"),
                            cost_monthly_eur=pricing.get(server_type_name),
                            created=created,
                        ))
                    meta = data.get("meta", {}).get("pagination", {})
                    if page >= meta.get("last_page", 1) or page >= _MAX_PAGES:
                        break
                    page += 1
        except httpx.HTTPError:
            logger.exception("Failed to discover servers from Hetzner Cloud provider %s", self.config.name)
        return servers

    async def list_server_types(self) -> list[ServerTypeInfo]:
        if not self._token:
            return []
        result: list[ServerTypeInfo] = []
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                pricing = await self._fetch_pricing(client)
                type_specs = await self._fetch_server_types(client)
                for name, specs in type_specs.items():
                    result.append(ServerTypeInfo(
                        name=name,
                        provider="hetzner_cloud",
                        cpu_cores=specs.get("cpu_cores", 0),
                        ram_gb=specs.get("ram_gb", 0),
                        disk_gb=specs.get("disk_gb"),
                        cpu_type=specs.get("cpu_type", "shared"),
                        cost_monthly=pricing.get(name),
                        cost_currency="EUR",
                    ))
        except (httpx.HTTPError, KeyError, ValueError):
            logger.exception("Failed to list server types for %s", self.config.name)
        return result

    async def discover_resources(self) -> list[DiscoveredResource]:
        if not self._token:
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
            async with httpx.AsyncClient(timeout=30) as client:
                # Volumes
                try:
                    resp = await client.get(
                        f"{HETZNER_CLOUD_API}/volumes",
                        headers=self._headers(),
                    )
                    resp.raise_for_status()
                    for v in resp.json().get("volumes", []):
                        server_id = v.get("server")
                        attached_to = None
                        if server_id:
                            # We'll resolve server_id → hostname in reconciler
                            attached_to = str(server_id)
                        resources.append(DiscoveredResource(
                            type="volume",
                            name=v["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={"size_gb": v.get("size"), "location": v.get("location", {}).get("name")},
                            attached_to=attached_to,
                        ))
                except httpx.HTTPError:
                    logger.exception("Failed to fetch volumes for %s", self.config.name)

                # Floating IPs
                try:
                    resp = await client.get(
                        f"{HETZNER_CLOUD_API}/floating_ips",
                        headers=self._headers(),
                    )
                    resp.raise_for_status()
                    for fip in resp.json().get("floating_ips", []):
                        attached_to = str(fip["server"]) if fip.get("server") else None
                        resources.append(DiscoveredResource(
                            type="floating_ip",
                            name=fip.get("description") or fip.get("ip", "unknown"),
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={"ip": fip.get("ip"), "type": fip.get("type")},
                            attached_to=attached_to,
                        ))
                except httpx.HTTPError:
                    logger.exception("Failed to fetch floating IPs for %s", self.config.name)

                # Networks
                try:
                    resp = await client.get(
                        f"{HETZNER_CLOUD_API}/networks",
                        headers=self._headers(),
                    )
                    resp.raise_for_status()
                    for n in resp.json().get("networks", []):
                        resources.append(DiscoveredResource(
                            type="network",
                            name=n["name"],
                            provider="hetzner_cloud",
                            provider_name=self.config.name,
                            project=self.config.name,
                            details={"ip_range": n.get("ip_range")},
                        ))
                except httpx.HTTPError:
                    logger.exception("Failed to fetch networks for %s", self.config.name)

        except httpx.HTTPError:
            logger.exception("Failed to discover resources from Hetzner Cloud provider %s", self.config.name)
        return resources
