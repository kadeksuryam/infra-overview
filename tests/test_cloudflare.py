import pytest
import httpx
import respx

from app.config import ProviderConfig
from app.providers.cloudflare import (
    CloudflareProvider,
    CLOUDFLARE_API,
    FRANKFURTER_API,
    _FALLBACK_USD_TO_EUR,
    _R2_FREE_CLASS_A,
    _R2_FREE_CLASS_B,
    _R2_FREE_STORAGE_GB,
)


@pytest.fixture
def provider():
    config = ProviderConfig(
        type="cloudflare",
        name="test-cf",
        extras={"api_token": "cf-test-token", "account_id": "acc-123"},
    )
    return CloudflareProvider(config)


@pytest.fixture
def mock_zones_response():
    return {
        "success": True,
        "result": [
            {"id": "z1", "name": "example.com", "status": "active", "plan": {"legacy_id": "pro"}},
            {"id": "z2", "name": "free-site.org", "status": "active", "plan": {"legacy_id": "free"}},
        ],
        "result_info": {"page": 1, "total_pages": 1, "total_count": 2},
    }


@pytest.fixture
def mock_workers_response():
    return {
        "success": True,
        "result": [
            {"id": "api-worker", "created_on": "2024-01-01T00:00:00Z"},
            {"id": "cron-worker", "created_on": "2024-02-01T00:00:00Z"},
        ],
    }


@pytest.fixture
def mock_pages_response():
    return {
        "success": True,
        "result": [
            {"name": "my-site", "subdomain": "my-site.pages.dev"},
        ],
    }


@pytest.fixture
def mock_analytics_response():
    """R2: 50GB storage, 2M class A, 15M class B + worker requests."""
    return {
        "data": {
            "viewer": {
                "accounts": [
                    {
                        "r2Storage": [
                            {"max": {"payloadSize": 50 * 1024**3, "metadataSize": 1024}},
                        ],
                        "r2Operations": [
                            {"dimensions": {"actionType": "PutObject"}, "sum": {"requests": 1_500_000}},
                            {"dimensions": {"actionType": "ListObjects"}, "sum": {"requests": 500_000}},
                            {"dimensions": {"actionType": "GetObject"}, "sum": {"requests": 12_000_000}},
                            {"dimensions": {"actionType": "HeadObject"}, "sum": {"requests": 3_000_000}},
                            {"dimensions": {"actionType": "DeleteObject"}, "sum": {"requests": 100_000}},
                        ],
                        "workersInvocations": [
                            {"dimensions": {"scriptName": "api-worker"}, "sum": {"requests": 15_000_000}},
                        ],
                    }
                ]
            }
        }
    }


@pytest.fixture
def mock_exchange_rate():
    return {"rates": {"EUR": 0.90}}


def _mock_frankfurter(rate_response):
    respx.get(FRANKFURTER_API).mock(
        return_value=httpx.Response(200, json=rate_response)
    )


def _mock_graphql(analytics_response):
    respx.post(f"{CLOUDFLARE_API}/graphql").mock(
        return_value=httpx.Response(200, json=analytics_response)
    )


def _mock_other_services_403():
    """Mock workers, pages, domains, and r2 buckets as 403 (not used in focused tests)."""
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/workers/scripts").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/pages/projects").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(200, json={"result": []})
    )


# --- credential_fields ---

def test_credential_fields():
    fields = CloudflareProvider.credential_fields()
    names = [f["name"] for f in fields]
    assert "api_token" in names
    assert "account_id" in names
    required = {f["name"] for f in fields if f["required"]}
    assert required == {"api_token", "account_id"}


# --- test_connection ---

@pytest.mark.asyncio
@respx.mock
async def test_connection_success():
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={
            "success": True, "result": [],
            "result_info": {"total_count": 3},
        })
    )
    result = await CloudflareProvider.test_connection({"api_token": "good-token"})
    assert result["ok"] is True
    assert "3 zones" in result["message"]


@pytest.mark.asyncio
@respx.mock
async def test_connection_invalid_token():
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    result = await CloudflareProvider.test_connection({"api_token": "bad-token"})
    assert result["ok"] is False
    assert "Invalid" in result["error"]


@pytest.mark.asyncio
async def test_connection_no_token():
    result = await CloudflareProvider.test_connection({})
    assert result["ok"] is False
    assert "No API token" in result["error"]


# --- discover_servers (always empty) ---

@pytest.mark.asyncio
async def test_discover_servers_empty(provider):
    servers = await provider.discover_servers()
    assert servers == []


# --- discover_resources: R2 usage & cost ---

@pytest.mark.asyncio
@respx.mock
async def test_discover_r2_usage(provider, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    r2 = [r for r in resources if r.type == "r2"]
    assert len(r2) == 1

    r = r2[0]
    assert r.name == "R2 Object Storage"

    d = r.details
    # Storage: 50GB + tiny metadata
    assert d["storage_gb"] > 49
    # Class A: PutObject(1.5M) + ListObjects(500K) = 2M
    assert d["class_a_ops"] == 2_000_000
    # Class B: GetObject(12M) + HeadObject(3M) = 15M
    assert d["class_b_ops"] == 15_000_000
    # DeleteObject is free, not counted

    # Cost calculation (USD):
    # Storage: (50 - 10 free) * $0.015 = $0.60
    assert d["storage_cost_usd"] == 0.6
    # Class A: (2M - 1M free) / 1M * $4.50 = $4.50
    assert d["class_a_cost_usd"] == 4.5
    # Class B: (15M - 10M free) / 1M * $0.36 = $1.80
    assert d["class_b_cost_usd"] == 1.8
    # Total: $6.90
    assert d["total_cost_usd"] == 6.9

    # EUR: $6.90 * 0.90 = €6.21
    assert r.cost_monthly_eur == 6.21


@pytest.mark.asyncio
@respx.mock
async def test_r2_within_free_tier(provider, mock_exchange_rate):
    """R2 usage within free tier → cost is $0."""
    analytics = {
        "data": {"viewer": {"accounts": [{
            "r2Storage": [{"max": {"payloadSize": 5 * 1024**3, "metadataSize": 0}}],
            "r2Operations": [
                {"dimensions": {"actionType": "PutObject"}, "sum": {"requests": 500_000}},
                {"dimensions": {"actionType": "GetObject"}, "sum": {"requests": 5_000_000}},
            ],
            "workersInvocations": [],
        }]}}
    }
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(analytics)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    r2 = [r for r in resources if r.type == "r2"]
    assert len(r2) == 1
    assert r2[0].details["total_cost_usd"] == 0.0
    assert r2[0].cost_monthly_eur is None  # free


@pytest.mark.asyncio
@respx.mock
async def test_r2_no_usage(provider, mock_exchange_rate):
    """No R2 usage at all → no R2 resource created."""
    analytics = {
        "data": {"viewer": {"accounts": [{
            "r2Storage": [],
            "r2Operations": [],
            "workersInvocations": [],
        }]}}
    }
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(analytics)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    r2 = [r for r in resources if r.type == "r2"]
    assert len(r2) == 0


# --- discover_resources: zones ---

@pytest.mark.asyncio
@respx.mock
async def test_discover_zones(provider, mock_zones_response, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json=mock_zones_response)
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    zones = [r for r in resources if r.type == "zone"]
    assert len(zones) == 2

    pro_zone = next(z for z in zones if z.name == "example.com")
    assert pro_zone.details["plan"] == "pro"
    assert pro_zone.details["cost_usd"] == 20.0
    assert pro_zone.cost_monthly_eur == 18.0

    free_zone = next(z for z in zones if z.name == "free-site.org")
    assert free_zone.cost_monthly_eur is None


# --- discover_resources: Workers ---

@pytest.mark.asyncio
@respx.mock
async def test_discover_workers(provider, mock_workers_response, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(200, json={"result": []})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/workers/scripts").mock(
        return_value=httpx.Response(200, json=mock_workers_response)
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/pages/projects").mock(
        return_value=httpx.Response(403, json={"success": False})
    )

    resources = await provider.discover_resources()
    workers = [r for r in resources if r.type == "worker"]
    assert len(workers) == 2

    api_worker = next(w for w in workers if w.name == "api-worker")
    assert api_worker.details["requests_current_month"] == 15_000_000
    # Cost: $5 base + (15M - 10M) / 1M * $0.50 = $7.50
    assert api_worker.details["cost_usd"] == 7.50
    assert api_worker.cost_monthly_eur == 6.75

    cron_worker = next(w for w in workers if w.name == "cron-worker")
    assert cron_worker.cost_monthly_eur is None  # no analytics data


# --- discover_resources: Pages ---

@pytest.mark.asyncio
@respx.mock
async def test_discover_pages(provider, mock_pages_response, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(200, json={"result": []})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/workers/scripts").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/pages/projects").mock(
        return_value=httpx.Response(200, json=mock_pages_response)
    )

    resources = await provider.discover_resources()
    pages = [r for r in resources if r.type == "pages_project"]
    assert len(pages) == 1
    assert pages[0].name == "my-site"
    assert pages[0].cost_monthly_eur is None


# --- Graceful 403 handling ---

@pytest.mark.asyncio
@respx.mock
async def test_graceful_403_handling(provider, mock_zones_response, mock_exchange_rate):
    """One service 403s, others still work."""
    _mock_frankfurter(mock_exchange_rate)
    respx.post(f"{CLOUDFLARE_API}/graphql").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json=mock_zones_response)
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    assert len(resources) == 2
    assert all(r.type == "zone" for r in resources)


# --- Pagination ---

@pytest.mark.asyncio
@respx.mock
async def test_zone_pagination(provider, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)

    page1 = {
        "result": [{"id": "z1", "name": "page1.com", "status": "active", "plan": {"legacy_id": "free"}}],
        "result_info": {"page": 1, "total_pages": 2, "total_count": 2},
    }
    page2 = {
        "result": [{"id": "z2", "name": "page2.com", "status": "active", "plan": {"legacy_id": "free"}}],
        "result_info": {"page": 2, "total_pages": 2, "total_count": 2},
    }

    call_count = 0

    def zone_side_effect(request):
        nonlocal call_count
        call_count += 1
        page = int(request.url.params.get("page", "1"))
        if page == 1:
            return httpx.Response(200, json=page1)
        return httpx.Response(200, json=page2)

    respx.get(f"{CLOUDFLARE_API}/zones").mock(side_effect=zone_side_effect)
    _mock_other_services_403()

    resources = await provider.discover_resources()
    zones = [r for r in resources if r.type == "zone"]
    assert len(zones) == 2
    assert {z.name for z in zones} == {"page1.com", "page2.com"}
    assert call_count == 2


# --- No credentials ---

@pytest.mark.asyncio
async def test_no_credentials():
    config = ProviderConfig(type="cloudflare", name="no-creds", extras={})
    p = CloudflareProvider(config)
    resources = await p.discover_resources()
    assert resources == []


# --- Exchange rate fallback ---

@pytest.mark.asyncio
@respx.mock
async def test_exchange_rate_fallback(provider, mock_zones_response, mock_analytics_response):
    """When frankfurter API fails, fallback rate is used."""
    respx.get(FRANKFURTER_API).mock(side_effect=httpx.ConnectError("unreachable"))
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json=mock_zones_response)
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    pro_zone = next(r for r in resources if r.name == "example.com")
    assert pro_zone.details["exchange_rate"] == _FALLBACK_USD_TO_EUR
    assert pro_zone.cost_monthly_eur == round(20.0 * _FALLBACK_USD_TO_EUR, 2)


# --- All services together ---

@pytest.mark.asyncio
@respx.mock
async def test_full_discovery(
    provider, mock_zones_response, mock_workers_response,
    mock_pages_response, mock_exchange_rate, mock_analytics_response,
):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json=mock_zones_response)
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(200, json={
            "result": [{"name": "example.com", "last_known_status": "active", "auto_renew": True, "locked": True}],
        })
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains/example.com/check").mock(
        return_value=httpx.Response(200, json={"result": {"fees": {"renewal_fee": 9.15}}})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/workers/scripts").mock(
        return_value=httpx.Response(200, json=mock_workers_response)
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/pages/projects").mock(
        return_value=httpx.Response(200, json=mock_pages_response)
    )

    resources = await provider.discover_resources()
    types = [r.type for r in resources]
    assert types.count("zone") == 2
    assert types.count("domain") == 1
    assert types.count("r2") == 1
    assert types.count("worker") == 2
    assert types.count("pages_project") == 1

    for r in resources:
        assert r.provider == "cloudflare"
        assert r.provider_name == "test-cf"
        assert r.project == "test-cf"


# --- discover_resources: Domains ---

@pytest.mark.asyncio
@respx.mock
async def test_discover_domains(provider, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(200, json={
            "result": [
                {
                    "name": "example.com",
                    "last_known_status": "active",
                    "auto_renew": True,
                    "locked": True,
                    "expires_at": "2027-01-15T00:00:00Z",
                },
                {
                    "name": "cheap.org",
                    "last_known_status": "active",
                    "auto_renew": False,
                    "locked": False,
                },
            ],
        })
    )
    # Pricing comes from the /check endpoint — one per TLD
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains/example.com/check").mock(
        return_value=httpx.Response(200, json={
            "result": {"fees": {"renewal_fee": 9.15}},
        })
    )
    # cheap.org is a different TLD, so it gets its own check
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains/cheap.org/check").mock(
        return_value=httpx.Response(200, json={
            "result": {"fees": {"renewal_fee": 10.11}},
        })
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/workers/scripts").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/pages/projects").mock(
        return_value=httpx.Response(403, json={"success": False})
    )

    resources = await provider.discover_resources()
    domains = [r for r in resources if r.type == "domain"]
    assert len(domains) == 2

    d1 = next(d for d in domains if d.name == "example.com")
    assert d1.details["renewal_fee_usd"] == 9.15
    # Monthly: $9.15 / 12 = $0.76
    assert d1.details["monthly_cost_usd"] == 0.76
    # EUR: $0.76 * 0.90 = €0.68
    assert d1.cost_monthly_eur == 0.68
    assert d1.details["auto_renew"] is True
    assert d1.details["expires_at"] == "2027-01-15T00:00:00Z"

    d2 = next(d for d in domains if d.name == "cheap.org")
    assert d2.details["renewal_fee_usd"] == 10.11
    assert d2.cost_monthly_eur is not None


@pytest.mark.asyncio
@respx.mock
async def test_discover_domains_403(provider, mock_exchange_rate, mock_analytics_response):
    """Registrar API 403 should be handled gracefully."""
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acc-123/registrar/domains").mock(
        return_value=httpx.Response(403, json={"success": False})
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    domains = [r for r in resources if r.type == "domain"]
    assert len(domains) == 0


# --- Zone plan cost mapping ---

@pytest.mark.asyncio
@respx.mock
async def test_zone_plan_types(provider, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    _mock_graphql(mock_analytics_response)

    zones_data = {
        "result": [
            {"id": "z1", "name": "free.com", "status": "active", "plan": {"legacy_id": "free"}},
            {"id": "z2", "name": "pro.com", "status": "active", "plan": {"legacy_id": "pro"}},
            {"id": "z3", "name": "biz.com", "status": "active", "plan": {"legacy_id": "business"}},
            {"id": "z4", "name": "ent.com", "status": "active", "plan": {"legacy_id": "enterprise"}},
        ],
        "result_info": {"page": 1, "total_pages": 1},
    }
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json=zones_data)
    )
    _mock_other_services_403()

    resources = await provider.discover_resources()
    by_name = {r.name: r for r in resources if r.type == "zone"}

    assert by_name["free.com"].cost_monthly_eur is None
    assert by_name["pro.com"].details["cost_usd"] == 20.0
    assert by_name["biz.com"].details["cost_usd"] == 200.0
    assert by_name["ent.com"].cost_monthly_eur is None


# --- Analytics cache ---

@pytest.mark.asyncio
@respx.mock
async def test_analytics_cached(provider, mock_exchange_rate, mock_analytics_response):
    _mock_frankfurter(mock_exchange_rate)
    graphql_route = respx.post(f"{CLOUDFLARE_API}/graphql").mock(
        return_value=httpx.Response(200, json=mock_analytics_response)
    )
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(200, json={"result": [], "result_info": {"page": 1, "total_pages": 1}})
    )
    _mock_other_services_403()

    await provider.discover_resources()
    await provider.discover_resources()
    assert graphql_route.call_count == 1
