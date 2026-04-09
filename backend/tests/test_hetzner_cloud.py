"""Sync port of legacy tests/test_hetzner_cloud.py.

Covers the critical paths: discover_servers happy path, no-token guard, API
error handling, resources (volumes / floating IPs / networks), partial
failures, and pricing-cache hit. Uses respx in sync mode (no asyncio).
"""
import httpx
import pytest
import respx

from core.app_config import ProviderConfig
from providers.hetzner_cloud import HETZNER_CLOUD_API, HetznerCloudProvider


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("TEST_HC_TOKEN", "test-token-123")
    config = ProviderConfig(
        type="hetzner_cloud",
        name="test-proj",
        extras={"token_env": "TEST_HC_TOKEN"},
    )
    return HetznerCloudProvider(config)


@pytest.fixture
def mock_servers_response():
    return {
        "servers": [
            {
                "id": 1,
                "name": "app-prod",
                "status": "running",
                "server_type": {"name": "ccx23"},
                "datacenter": {"name": "fsn1-dc14"},
                "public_net": {
                    "ipv4": {"ip": "1.2.3.4"},
                    "ipv6": {"ip": "2a01::1"},
                },
                "private_net": [{"ip": "10.1.0.2"}],
                "created": "2024-01-15T10:00:00+00:00",
            },
            {
                "id": 2,
                "name": "app-demo",
                "status": "off",
                "server_type": {"name": "cx33"},
                "datacenter": {"name": "nbg1-dc3"},
                "public_net": {"ipv4": {"ip": "5.6.7.8"}},
                "private_net": [],
                "created": "2024-02-20T12:00:00+00:00",
            },
        ],
        "meta": {"pagination": {"page": 1, "last_page": 1}},
    }


@pytest.fixture
def mock_pricing_response():
    return {
        "pricing": {
            "server_types": [
                {"name": "ccx23", "prices": [{"price_monthly": {"net": "30.00"}}]},
                {"name": "cx33", "prices": [{"price_monthly": {"net": "15.50"}}]},
            ]
        }
    }


@pytest.fixture
def mock_server_types_response():
    return {
        "server_types": [
            {"name": "ccx23", "cores": 4, "memory": 16.0, "disk": 80, "cpu_type": "dedicated"},
            {"name": "cx33", "cores": 2, "memory": 8.0, "disk": 80, "cpu_type": "shared"},
        ],
        "meta": {"pagination": {"page": 1, "last_page": 1}},
    }


@respx.mock
def test_discover_servers(
    provider, mock_servers_response, mock_pricing_response, mock_server_types_response
):
    respx.get(f"{HETZNER_CLOUD_API}/pricing").mock(
        return_value=httpx.Response(200, json=mock_pricing_response)
    )
    respx.get(f"{HETZNER_CLOUD_API}/server_types").mock(
        return_value=httpx.Response(200, json=mock_server_types_response)
    )
    respx.get(f"{HETZNER_CLOUD_API}/servers").mock(
        return_value=httpx.Response(200, json=mock_servers_response)
    )

    servers = provider.discover_servers()
    assert len(servers) == 2

    s1 = servers[0]
    assert s1.hostname == "app-prod"
    assert s1.provider == "hetzner_cloud"
    assert s1.provider_name == "test-proj"
    assert s1.project == "test-proj"
    assert s1.status == "running"
    assert s1.ip_public == "1.2.3.4"
    assert s1.ip_private == "10.1.0.2"
    assert s1.server_type == "ccx23"
    assert s1.location == "fsn1-dc14"
    assert s1.cost_monthly_eur == 30.0
    assert s1.cpu_cores == 4
    assert s1.ram_gb == 16.0
    assert s1.disk_gb == 80
    assert s1.created is not None

    s2 = servers[1]
    assert s2.hostname == "app-demo"
    assert s2.status == "off"
    assert s2.ip_private is None
    assert s2.cost_monthly_eur == 15.5
    assert s2.cpu_cores == 2
    assert s2.ram_gb == 8.0


def test_discover_servers_no_token():
    config = ProviderConfig(
        type="hetzner_cloud", name="no-token", extras={"token_env": "NONEXISTENT"}
    )
    p = HetznerCloudProvider(config)
    assert p.discover_servers() == []


@respx.mock
def test_discover_servers_api_error(provider):
    respx.get(f"{HETZNER_CLOUD_API}/pricing").mock(
        return_value=httpx.Response(200, json={"pricing": {"server_types": []}})
    )
    respx.get(f"{HETZNER_CLOUD_API}/server_types").mock(
        return_value=httpx.Response(
            200, json={"server_types": [], "meta": {"pagination": {"page": 1, "last_page": 1}}}
        )
    )
    respx.get(f"{HETZNER_CLOUD_API}/servers").mock(
        return_value=httpx.Response(401, json={"error": {"message": "unauthorized"}})
    )
    assert provider.discover_servers() == []


@respx.mock
def test_discover_resources_volumes(provider):
    respx.get(f"{HETZNER_CLOUD_API}/volumes").mock(
        return_value=httpx.Response(
            200,
            json={
                "volumes": [
                    {
                        "id": 1,
                        "name": "data-vol",
                        "size": 50,
                        "server": 123,
                        "location": {"name": "fsn1"},
                    }
                ]
            },
        )
    )
    respx.get(f"{HETZNER_CLOUD_API}/floating_ips").mock(
        return_value=httpx.Response(200, json={"floating_ips": []})
    )
    respx.get(f"{HETZNER_CLOUD_API}/networks").mock(
        return_value=httpx.Response(200, json={"networks": []})
    )

    resources = provider.discover_resources()
    assert len(resources) == 1
    assert resources[0].type == "volume"
    assert resources[0].name == "data-vol"
    assert resources[0].project == "test-proj"
    assert resources[0].details["size_gb"] == 50
    assert resources[0].attached_to == "123"


@respx.mock
def test_discover_resources_floating_ips(provider):
    respx.get(f"{HETZNER_CLOUD_API}/volumes").mock(
        return_value=httpx.Response(200, json={"volumes": []})
    )
    respx.get(f"{HETZNER_CLOUD_API}/floating_ips").mock(
        return_value=httpx.Response(
            200,
            json={
                "floating_ips": [
                    {
                        "id": 1,
                        "ip": "116.202.1.1",
                        "type": "ipv4",
                        "description": "prod-fip",
                        "server": 42,
                    }
                ]
            },
        )
    )
    respx.get(f"{HETZNER_CLOUD_API}/networks").mock(
        return_value=httpx.Response(200, json={"networks": []})
    )

    resources = provider.discover_resources()
    assert len(resources) == 1
    assert resources[0].type == "floating_ip"
    assert resources[0].name == "prod-fip"
    assert resources[0].details["ip"] == "116.202.1.1"


@respx.mock
def test_discover_resources_networks(provider):
    respx.get(f"{HETZNER_CLOUD_API}/volumes").mock(
        return_value=httpx.Response(200, json={"volumes": []})
    )
    respx.get(f"{HETZNER_CLOUD_API}/floating_ips").mock(
        return_value=httpx.Response(200, json={"floating_ips": []})
    )
    respx.get(f"{HETZNER_CLOUD_API}/networks").mock(
        return_value=httpx.Response(
            200,
            json={"networks": [{"id": 1, "name": "app-net", "ip_range": "10.1.0.0/16"}]},
        )
    )

    resources = provider.discover_resources()
    assert len(resources) == 1
    assert resources[0].type == "network"
    assert resources[0].name == "app-net"


@respx.mock
def test_discover_resources_partial_failure(provider):
    """One resource endpoint fails, others still return data."""
    respx.get(f"{HETZNER_CLOUD_API}/volumes").mock(
        return_value=httpx.Response(500, text="Internal Server Error")
    )
    respx.get(f"{HETZNER_CLOUD_API}/floating_ips").mock(
        return_value=httpx.Response(
            200,
            json={
                "floating_ips": [
                    {
                        "id": 1,
                        "ip": "1.2.3.4",
                        "type": "ipv4",
                        "description": "test",
                        "server": None,
                    }
                ]
            },
        )
    )
    respx.get(f"{HETZNER_CLOUD_API}/networks").mock(
        return_value=httpx.Response(200, json={"networks": []})
    )

    resources = provider.discover_resources()
    assert len(resources) == 1
    assert resources[0].type == "floating_ip"


@respx.mock
def test_pricing_cached(provider, mock_pricing_response):
    route = respx.get(f"{HETZNER_CLOUD_API}/pricing").mock(
        return_value=httpx.Response(200, json=mock_pricing_response)
    )
    respx.get(f"{HETZNER_CLOUD_API}/server_types").mock(
        return_value=httpx.Response(
            200, json={"server_types": [], "meta": {"pagination": {"page": 1, "last_page": 1}}}
        )
    )
    respx.get(f"{HETZNER_CLOUD_API}/servers").mock(
        return_value=httpx.Response(
            200, json={"servers": [], "meta": {"pagination": {"page": 1, "last_page": 1}}}
        )
    )

    provider.discover_servers()
    provider.discover_servers()
    # Pricing endpoint should only be fetched once (in-memory TTL cache hit)
    assert route.call_count == 1
