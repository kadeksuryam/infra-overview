from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

import httpx

from app.config import ProviderConfig
from app.models import DiscoveredResource, DiscoveredServer
from app.providers.base import CloudProvider
from app.retry import retry_async

logger = logging.getLogger(__name__)

CLOUDFLARE_API = "https://api.cloudflare.com/client/v4"
FRANKFURTER_API = "https://api.frankfurter.app/latest"
_MAX_PAGES = 100
_RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError)
_ANALYTICS_CACHE_TTL = 3600  # 1 hour
_FALLBACK_USD_TO_EUR = 0.92

# Plan-based pricing (USD/month)
_ZONE_PLAN_PRICES: dict[str, float] = {
    "free": 0.0,
    "pro": 20.0,
    "business": 200.0,
    "enterprise": 0.0,  # custom pricing, show as 0
}

# R2 pricing (USD) — https://developers.cloudflare.com/r2/pricing/
_R2_STORAGE_PER_GB = 0.015       # $/GB/month
_R2_CLASS_A_PER_MILLION = 4.50   # $/million (write/list ops)
_R2_CLASS_B_PER_MILLION = 0.36   # $/million (read/get ops)
_R2_FREE_STORAGE_GB = 10
_R2_FREE_CLASS_A = 1_000_000
_R2_FREE_CLASS_B = 10_000_000

# Mapping actionType → operation class
_R2_CLASS_A_ACTIONS = {
    "ListBuckets", "PutBucket", "ListObjects", "PutObject", "CopyObject",
    "CompleteMultipartUpload", "CreateMultipartUpload", "ListMultipartUploads",
    "UploadPart", "UploadPartCopy", "ListParts",
    "PutBucketEncryption", "PutBucketCors", "PutBucketLifecycleConfiguration",
    "LifecycleStorageTierTransition",
}
_R2_CLASS_B_ACTIONS = {
    "HeadBucket", "HeadObject", "GetObject", "UsageSummary",
    "GetBucketEncryption", "GetBucketLocation", "GetBucketCors",
    "GetBucketLifecycleConfiguration",
}


class CloudflareProvider(CloudProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._api_token = config.extras.get("api_token") or config.resolve_env("api_token_env")
        self._account_id = config.extras.get("account_id") or config.resolve_env("account_id_env")
        self._client: httpx.AsyncClient | None = None
        self._usd_to_eur: float | None = None
        self._analytics_cache: dict | None = None
        self._analytics_cache_time: float = 0

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "api_token", "label": "API Token", "type": "password", "required": True},
            {"name": "account_id", "label": "Account ID", "type": "text", "required": True},
        ]

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        token = credentials.get("api_token", "")
        if not token:
            return {"ok": False, "error": "No API token provided"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{CLOUDFLARE_API}/zones",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"per_page": 1},
                )
                resp.raise_for_status()
                data = resp.json()
                total = data.get("result_info", {}).get("total_count", 0)
                return {"ok": True, "message": f"Connected. Found {total} zone{'s' if total != 1 else ''}."}
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (401, 403):
                return {"ok": False, "error": "Invalid API token"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._api_token}"}

    def _ensure_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30, headers=self._headers())
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _cf_get(self, url: str, **kwargs) -> dict | None:
        """GET a Cloudflare API endpoint. Returns None on 403/404 (service not available)."""
        client = self._ensure_client()
        resp = await client.get(url, **kwargs)
        if resp.status_code in (403, 404):
            return None
        resp.raise_for_status()
        return resp.json()

    async def _fetch_usd_to_eur(self) -> float:
        """Fetch current USD→EUR exchange rate. Cached for the sync duration."""
        if self._usd_to_eur is not None:
            return self._usd_to_eur
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(FRANKFURTER_API, params={"from": "USD", "to": "EUR"})
                resp.raise_for_status()
                rate = resp.json()["rates"]["EUR"]
                self._usd_to_eur = float(rate)
        except Exception:
            logger.warning("Failed to fetch USD→EUR rate, using fallback %.2f", _FALLBACK_USD_TO_EUR)
            self._usd_to_eur = _FALLBACK_USD_TO_EUR
        return self._usd_to_eur

    def _usd_to_eur_amount(self, usd: float, rate: float) -> float:
        return round(usd * rate, 2)

    async def _fetch_analytics(self) -> dict:
        """Fetch R2 storage + operations + Worker requests via GraphQL. Cached for 1 hour."""
        now_mono = time.monotonic()
        if self._analytics_cache is not None and (now_mono - self._analytics_cache_time) < _ANALYTICS_CACHE_TTL:
            return self._analytics_cache

        analytics: dict = {
            "r2_storage_bytes": 0,
            "r2_class_a_ops": 0,
            "r2_class_b_ops": 0,
            "worker_requests": {},
        }
        try:
            client = self._ensure_client()
            now = datetime.now(timezone.utc)
            since = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            query = """
            query ($accountTag: String!, $since: Date!, $sinceDt: Time!, $untilDt: Time!) {
                viewer {
                    accounts(filter: {accountTag: $accountTag}) {
                        r2Storage: r2StorageAdaptiveGroups(
                            filter: {date_geq: $since, date_leq: $since}
                            limit: 10000
                        ) {
                            max { payloadSize metadataSize }
                        }
                        r2Operations: r2OperationsAdaptiveGroups(
                            filter: {datetime_geq: $sinceDt, datetime_leq: $untilDt}
                            limit: 10000
                        ) {
                            dimensions { actionType }
                            sum { requests }
                        }
                        workersInvocations: workersInvocationsAdaptive(
                            filter: {date_geq: $since, date_leq: $since}
                            limit: 1000
                        ) {
                            dimensions { scriptName }
                            sum { requests }
                        }
                    }
                }
            }
            """
            resp = await client.post(
                f"{CLOUDFLARE_API}/graphql",
                json={
                    "query": query,
                    "variables": {
                        "accountTag": self._account_id,
                        "since": since.strftime("%Y-%m-%d"),
                        "sinceDt": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
                        "untilDt": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                },
            )
            if resp.status_code in (403, 404):
                self._analytics_cache = analytics
                self._analytics_cache_time = now_mono
                return analytics
            resp.raise_for_status()
            data = resp.json()
            accounts = data.get("data", {}).get("viewer", {}).get("accounts", [])
            if accounts:
                account = accounts[0]
                # R2 storage: sum all payloadSize + metadataSize across buckets
                total_storage = 0
                for entry in account.get("r2Storage", []):
                    total_storage += entry.get("max", {}).get("payloadSize", 0)
                    total_storage += entry.get("max", {}).get("metadataSize", 0)
                analytics["r2_storage_bytes"] = total_storage

                # R2 operations: classify by actionType
                class_a = 0
                class_b = 0
                for entry in account.get("r2Operations", []):
                    action = entry.get("dimensions", {}).get("actionType", "")
                    count = entry.get("sum", {}).get("requests", 0)
                    if action in _R2_CLASS_A_ACTIONS:
                        class_a += count
                    elif action in _R2_CLASS_B_ACTIONS:
                        class_b += count
                    # Free ops (Delete etc.) are ignored for cost
                analytics["r2_class_a_ops"] = class_a
                analytics["r2_class_b_ops"] = class_b

                # Worker invocations
                for entry in account.get("workersInvocations", []):
                    script = entry.get("dimensions", {}).get("scriptName", "")
                    requests = entry.get("sum", {}).get("requests", 0)
                    if script:
                        analytics["worker_requests"][script] = requests
        except Exception:
            logger.warning("Failed to fetch Cloudflare analytics for %s", self.config.name)

        self._analytics_cache = analytics
        self._analytics_cache_time = now_mono
        return analytics

    async def _discover_zones(self, rate: float) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        page = 1
        while True:
            data = await self._cf_get(f"{CLOUDFLARE_API}/zones", params={"page": page, "per_page": 50})
            if data is None:
                break
            for zone in data.get("result", []):
                plan_name = zone.get("plan", {}).get("legacy_id", "free").lower()
                cost_usd = _ZONE_PLAN_PRICES.get(plan_name, 0.0)
                cost_eur = self._usd_to_eur_amount(cost_usd, rate)
                resources.append(DiscoveredResource(
                    type="zone",
                    name=zone.get("name", "unknown"),
                    provider="cloudflare",
                    provider_name=self.config.name,
                    project=self.config.name,
                    details={
                        "plan": plan_name,
                        "status": zone.get("status"),
                        "cost_usd": cost_usd,
                        "exchange_rate": rate,
                    },
                    cost_monthly_eur=cost_eur if cost_usd > 0 else None,
                ))
            result_info = data.get("result_info", {})
            total_pages = result_info.get("total_pages", 1)
            if page >= total_pages or page >= _MAX_PAGES:
                break
            page += 1
        return resources

    async def _discover_r2(self, rate: float, analytics: dict) -> list[DiscoveredResource]:
        """Single R2 resource with total storage + Class A/B operations + cost."""
        storage_bytes = analytics.get("r2_storage_bytes", 0)
        class_a = analytics.get("r2_class_a_ops", 0)
        class_b = analytics.get("r2_class_b_ops", 0)

        # If no R2 data at all, skip
        if storage_bytes == 0 and class_a == 0 and class_b == 0:
            return []

        storage_gb = storage_bytes / (1024 ** 3)

        # Cost after free tier
        storage_cost = max(0, storage_gb - _R2_FREE_STORAGE_GB) * _R2_STORAGE_PER_GB
        class_a_cost = max(0, class_a - _R2_FREE_CLASS_A) / 1_000_000 * _R2_CLASS_A_PER_MILLION
        class_b_cost = max(0, class_b - _R2_FREE_CLASS_B) / 1_000_000 * _R2_CLASS_B_PER_MILLION
        total_cost_usd = round(storage_cost + class_a_cost + class_b_cost, 2)
        total_cost_eur = self._usd_to_eur_amount(total_cost_usd, rate)

        return [DiscoveredResource(
            type="r2",
            name="R2 Object Storage",
            provider="cloudflare",
            provider_name=self.config.name,
            project=self.config.name,
            details={
                "storage_gb": round(storage_gb, 3),
                "storage_bytes": storage_bytes,
                "class_a_ops": class_a,
                "class_b_ops": class_b,
                "storage_cost_usd": round(storage_cost, 2),
                "class_a_cost_usd": round(class_a_cost, 2),
                "class_b_cost_usd": round(class_b_cost, 2),
                "total_cost_usd": total_cost_usd,
                "exchange_rate": rate,
                "free_tier": f"{_R2_FREE_STORAGE_GB}GB / {_R2_FREE_CLASS_A // 1_000_000}M class A / {_R2_FREE_CLASS_B // 1_000_000}M class B",
            },
            cost_monthly_eur=total_cost_eur if total_cost_usd > 0 else None,
        )]

    async def _discover_workers(self, rate: float, analytics: dict) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        data = await self._cf_get(f"{CLOUDFLARE_API}/accounts/{self._account_id}/workers/scripts")
        if data is None:
            return resources
        worker_requests = analytics.get("worker_requests", {})
        for script in data.get("result", []):
            name = script.get("id", "unknown")
            requests = worker_requests.get(name, 0)
            # Workers paid plan: $5/mo base + $0.50 per million requests beyond 10M
            cost_usd = 5.0
            if requests > 10_000_000:
                excess_millions = (requests - 10_000_000) / 1_000_000
                cost_usd += round(excess_millions * 0.50, 2)
            cost_eur = self._usd_to_eur_amount(cost_usd, rate)
            has_analytics = name in worker_requests
            resources.append(DiscoveredResource(
                type="worker",
                name=name,
                provider="cloudflare",
                provider_name=self.config.name,
                project=self.config.name,
                details={
                    "requests_current_month": requests,
                    "cost_usd": cost_usd,
                    "exchange_rate": rate,
                },
                cost_monthly_eur=cost_eur if has_analytics else None,
            ))
        return resources

    async def _discover_domains(self, rate: float) -> list[DiscoveredResource]:
        """Discover domains registered via Cloudflare Registrar with renewal costs."""
        resources: list[DiscoveredResource] = []

        # Fetch without pagination params first — the registrar API may not support them
        data = await self._cf_get(
            f"{CLOUDFLARE_API}/accounts/{self._account_id}/registrar/domains",
        )
        if data is None:
            logger.info("Registrar API returned None (403/404) for %s", self.config.name)
            return resources

        results = data.get("result", [])

        # Fetch pricing via the "check" endpoint (registrar list/detail don't include fees)
        domain_pricing: dict[str, float] = {}  # domain -> renewal_fee USD
        tld_cache: dict[str, float] = {}  # tld -> price (avoid duplicate lookups)
        for domain in results:
            dname = domain.get("name") or ""
            if not dname:
                continue
            tld = dname.split(".", 1)[1] if "." in dname else ""
            if tld in tld_cache:
                domain_pricing[dname] = tld_cache[tld]
                continue
            try:
                check = await self._cf_get(
                    f"{CLOUDFLARE_API}/accounts/{self._account_id}/registrar/domains/{dname}/check",
                )
                if check and check.get("result"):
                    cr = check["result"]
                    # Try multiple fee field locations
                    fee = (cr.get("fees", {}).get("renewal_fee")
                           or cr.get("renewal_fee")
                           or cr.get("fees", {}).get("registration_fee")
                           or 0)
                    try:
                        fee_val = float(fee)
                    except (TypeError, ValueError):
                        fee_val = 0.0
                    domain_pricing[dname] = fee_val
                    tld_cache[tld] = fee_val
            except Exception:
                logger.debug("Failed to fetch pricing for %s", dname)

        for domain in results:
                name = (domain.get("name")
                        or domain.get("domain_name")
                        or domain.get("id", "unknown"))

                status = domain.get("registry_statuses", domain.get("last_known_status", "unknown"))
                renewal_usd = domain_pricing.get(name, 0.0)

                # Registrar fees are annual → divide by 12 for monthly cost
                monthly_usd = round(renewal_usd / 12, 2)
                monthly_eur = self._usd_to_eur_amount(monthly_usd, rate)

                expires_at = (domain.get("expires_at")
                              or domain.get("current_registrar", {}).get("expires_at"))

                resources.append(DiscoveredResource(
                    type="domain",
                    name=name,
                    provider="cloudflare",
                    provider_name=self.config.name,
                    project=self.config.name,
                    details={
                        "status": status,
                        "renewal_fee_usd": renewal_usd,
                        "monthly_cost_usd": monthly_usd,
                        "expires_at": expires_at,
                        "auto_renew": domain.get("auto_renew", False),
                        "locked": domain.get("locked", False),
                        "exchange_rate": rate,
                    },
                    cost_monthly_eur=monthly_eur if monthly_usd > 0 else None,
                ))
        if resources:
            logger.info("Discovered %d registrar domains for %s", len(resources), self.config.name)
        return resources

    async def _discover_pages(self) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        data = await self._cf_get(f"{CLOUDFLARE_API}/accounts/{self._account_id}/pages/projects")
        if data is None:
            return resources
        for project in data.get("result", []):
            name = project.get("name", "unknown")
            subdomain = project.get("subdomain")
            resources.append(DiscoveredResource(
                type="pages_project",
                name=name,
                provider="cloudflare",
                provider_name=self.config.name,
                project=self.config.name,
                details={
                    "subdomain": subdomain,
                    "cost_usd": 0.0,
                },
                cost_monthly_eur=None,  # Free
            ))
        return resources

    async def discover_servers(self) -> list[DiscoveredServer]:
        return []  # Cloudflare has no servers

    async def discover_resources(self) -> list[DiscoveredResource]:
        if not self._api_token:
            logger.warning("No API token for Cloudflare provider %s", self.config.name)
            return []
        return await retry_async(
            self._discover_resources_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    async def _discover_resources_inner(self) -> list[DiscoveredResource]:
        resources: list[DiscoveredResource] = []
        rate = await self._fetch_usd_to_eur()
        analytics = await self._fetch_analytics()

        for discover_fn in [
            lambda: self._discover_zones(rate),
            lambda: self._discover_domains(rate),
            lambda: self._discover_r2(rate, analytics),
            lambda: self._discover_workers(rate, analytics),
            lambda: self._discover_pages(),
        ]:
            try:
                resources.extend(await discover_fn())
            except httpx.HTTPError:
                logger.exception("Cloudflare discovery error in %s for %s", discover_fn, self.config.name)

        return resources
