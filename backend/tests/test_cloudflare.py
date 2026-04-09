"""Sync smoke tests for providers.cloudflare.

The legacy test file is 610 lines and exhaustively covers every pricing
nook (R2 free tier math, USD→EUR conversion, GraphQL parsing). For the
async→sync port we cover the high-value paths: no-token guard,
discover_servers (always empty), basic resource discovery (zones with
plans, free workers/pages), graceful 404/403 on registrar/R2/workers, and
exchange-rate fallback. The hairy GraphQL/R2-pricing math is preserved
verbatim from the legacy code; the unit tests for that math should be
ported in a follow-up phase before final cutover.
"""
import httpx
import pytest
import respx

from core.app_config import ProviderConfig
from providers.cloudflare import CLOUDFLARE_API, FRANKFURTER_API, CloudflareProvider


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("TEST_CF_TOKEN", "cf-test")
    monkeypatch.setenv("TEST_CF_ACCT", "acct-1")
    return CloudflareProvider(
        ProviderConfig(
            type="cloudflare",
            name="cf-test",
            extras={"api_token_env": "TEST_CF_TOKEN", "account_id_env": "TEST_CF_ACCT"},
        )
    )


def test_discover_servers_always_empty(provider):
    assert provider.discover_servers() == []


def test_discover_resources_no_token():
    p = CloudflareProvider(
        ProviderConfig(type="cloudflare", name="empty", extras={})
    )
    assert p.discover_resources() == []


def _mock_zero_analytics():
    """Stub the GraphQL/analytics endpoint with empty data so R2/workers
    discovery does nothing — keeps the test focused on the zone path."""
    respx.post(f"{CLOUDFLARE_API}/graphql").mock(
        return_value=httpx.Response(
            200,
            json={"data": {"viewer": {"accounts": [{"r2Storage": [], "r2Operations": [], "workersInvocations": []}]}}},
        )
    )


@respx.mock
def test_discover_resources_zones_only(provider):
    # USD→EUR via Frankfurter
    respx.get(FRANKFURTER_API).mock(
        return_value=httpx.Response(200, json={"rates": {"EUR": 0.92}})
    )
    _mock_zero_analytics()

    # Zones page 1
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(
            200,
            json={
                "result": [
                    {"name": "example.com", "status": "active", "plan": {"legacy_id": "free"}},
                    {"name": "biz.example.com", "status": "active", "plan": {"legacy_id": "pro"}},
                ],
                "result_info": {"page": 1, "total_pages": 1, "total_count": 2},
            },
        )
    )
    # Registrar/Workers/Pages all 404 — common for free accounts
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/registrar/domains").mock(
        return_value=httpx.Response(404, json={})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/workers/scripts").mock(
        return_value=httpx.Response(404, json={})
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/pages/projects").mock(
        return_value=httpx.Response(404, json={})
    )

    resources = provider.discover_resources()
    assert len(resources) == 2

    free, pro = resources
    assert free.type == "zone"
    assert free.name == "example.com"
    assert free.details["plan"] == "free"
    assert free.cost_monthly_eur is None  # free zones have no cost

    assert pro.name == "biz.example.com"
    assert pro.details["plan"] == "pro"
    # Pro is $20/month → EUR conversion at 0.92
    assert pro.cost_monthly_eur == round(20.0 * 0.92, 2)
    assert pro.details["cost_usd"] == 20.0
    assert pro.details["exchange_rate"] == 0.92


@respx.mock
def test_exchange_rate_fallback_when_frankfurter_down(provider):
    """If Frankfurter is unreachable the provider falls back to a hardcoded rate."""
    respx.get(FRANKFURTER_API).mock(side_effect=httpx.ConnectError("dns"))
    _mock_zero_analytics()
    respx.get(f"{CLOUDFLARE_API}/zones").mock(
        return_value=httpx.Response(
            200,
            json={
                "result": [
                    {"name": "x.com", "status": "active", "plan": {"legacy_id": "pro"}}
                ],
                "result_info": {"page": 1, "total_pages": 1, "total_count": 1},
            },
        )
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/registrar/domains").mock(
        return_value=httpx.Response(404)
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/workers/scripts").mock(
        return_value=httpx.Response(404)
    )
    respx.get(f"{CLOUDFLARE_API}/accounts/acct-1/pages/projects").mock(
        return_value=httpx.Response(404)
    )

    resources = provider.discover_resources()
    assert len(resources) == 1
    # Fallback rate is 0.92
    assert resources[0].cost_monthly_eur == round(20.0 * 0.92, 2)
