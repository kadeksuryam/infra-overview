# Plan 07: Cloudflare Provider

## Context

Cloudflare zones are currently tracked as manual `external_services` entries. Cloudflare has a comprehensive REST API that can auto-discover DNS zones, page rules, Workers, R2 buckets, and WAF settings per account. This provider would replace manual tracking with automatic discovery and reduce the risk of forgetting to register new zones.

## Goal

A new provider that discovers Cloudflare resources (DNS zones, Workers, R2 buckets, Page Rules) and maps them to customers. Since Cloudflare doesn't host "servers", this provider only implements `discover_resources()`.

## Design

### Cloudflare API Overview

- Auth: API Token (scoped) or Global API Key + Email
- Base URL: `https://api.cloudflare.com/client/v4`
- Key endpoints:
  - `GET /zones` — list all zones (domains)
  - `GET /zones/{id}/dns_records` — DNS records for a zone
  - `GET /accounts/{id}/workers/scripts` — Worker scripts
  - `GET /accounts/{id}/r2/buckets` — R2 storage buckets
  - `GET /zones/{id}/pagerules` — page rules
  - `GET /zones/{id}/settings` — zone settings (SSL mode, etc.)

### New Provider: `app/providers/cloudflare.py`

```python
class CloudflareProvider(CloudProvider):
    def __init__(self, config: ProviderConfig):
        # config.extras: {"api_token"} or {"api_key", "email"}
        # Prefer API token (scoped, more secure)

    async def discover_servers(self) -> list[DiscoveredServer]:
        return []  # Cloudflare doesn't host servers

    async def discover_resources(self) -> list[DiscoveredResource]:
        resources = []

        # 1. Discover zones
        zones = await self._list_zones()
        for zone in zones:
            resources.append(DiscoveredResource(
                name=zone["name"],               # e.g. "planville.de"
                resource_type="dns_zone",
                provider_name=self.config.name,
                provider_id=zone["id"],
                details={
                    "status": zone["status"],     # "active", "pending", etc.
                    "plan": zone["plan"]["name"],  # "Free", "Pro", etc.
                    "ssl_mode": zone.get("ssl", {}).get("mode"),
                    "name_servers": zone.get("name_servers", []),
                    "record_count": await self._count_records(zone["id"]),
                },
            ))

        # 2. Discover Workers (if account_id available)
        workers = await self._list_workers()
        for w in workers:
            resources.append(DiscoveredResource(
                name=w["id"],
                resource_type="worker",
                provider_name=self.config.name,
                provider_id=f"worker/{w['id']}",
                details={"created_on": w.get("created_on")},
            ))

        # 3. Discover R2 buckets
        buckets = await self._list_r2_buckets()
        for b in buckets:
            resources.append(DiscoveredResource(
                name=b["name"],
                resource_type="r2_bucket",
                provider_name=self.config.name,
                provider_id=f"r2/{b['name']}",
            ))

        return resources

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        # GET /user/tokens/verify or /user
        # Return {"ok": True, "message": "Token valid, account: ..."} or error

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "api_token", "label": "API Token", "type": "password", "required": True,
             "placeholder": "Scoped API token"},
            {"name": "account_id", "label": "Account ID", "type": "text", "required": False,
             "placeholder": "For Workers/R2 discovery (optional)"},
        ]
```

### Customer Mapping

Cloudflare zones need to be mapped to customers. Two approaches:

**Option A: Config-based mapping** — Map zone names to customer slugs in config:
```yaml
providers:
  - type: cloudflare
    name: cloudflare-main
    customer_map:
      planville.de: planville
      energie-impuls.de: energie-impuls
```

**Option B: Auto-detect from existing external_services** — Match zone names against existing external_service entries.

**Recommendation:** Option A is explicit and reliable. The `customer_map` lives in `config.extras`.

### Reconciler Changes

In `app/reconciler.py`, Cloudflare resources (type `dns_zone`, `worker`, `r2_bucket`) won't attach to servers (no `attached_to`). They'll appear as unattached project-level resources, grouped by customer via the customer_map.

This may require extending the reconciler to handle provider-level customer mapping for resources that don't attach to servers.

### Dashboard Display

Resources already display on customer detail page. DNS zones, Workers, and R2 buckets will appear in the resources table with their type and details.

### Registration

In `app/providers/__init__.py`:
```python
from app.providers.cloudflare import CloudflareProvider

_PROVIDER_TYPES = {
    "hetzner_cloud": HetznerCloudProvider,
    "hetzner_robot": HetznerRobotProvider,
    "cloudflare": CloudflareProvider,
}
```

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/providers/cloudflare.py` | **Create** — new provider |
| `app/providers/__init__.py` | **Modify** — register in `_PROVIDER_TYPES` |
| `app/reconciler.py` | **Modify** — handle customer mapping for non-server resources |
| `tests/test_cloudflare.py` | **Create** — unit tests |

## Testing

1. **Unit tests** (mock httpx via respx):
   - Zone discovery with plan and SSL details
   - Worker and R2 bucket discovery
   - Pagination handling (Cloudflare uses page-based pagination)
   - Customer mapping from config.extras
   - `test_connection` with valid/invalid token
   - Empty account (no zones) → empty list
   - API rate limiting handling (429 responses)
2. **Integration:** Add cloudflare provider to scheduler test, verify resources flow through reconciler to customer
3. **Manual:** Connect with real API token, verify zones appear on customer detail page
