import pytest
import httpx
import respx

from app.config import ProviderConfig
from app.providers.hetzner_robot import HetznerRobotProvider, HETZNER_ROBOT_API


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("TEST_ROBOT_U", "robot-user")
    monkeypatch.setenv("TEST_ROBOT_P", "robot-pass")
    config = ProviderConfig(
        type="hetzner_robot", name="test-robot",
        extras={"username_env": "TEST_ROBOT_U", "password_env": "TEST_ROBOT_P"},
    )
    return HetznerRobotProvider(config)


def _mock_pricing(products=None):
    """Mock the Robot pricing endpoint."""
    if products is None:
        products = []
    respx.get(f"{HETZNER_ROBOT_API}/order/server/product").mock(
        return_value=httpx.Response(200, json=products)
    )


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers(provider):
    _mock_pricing([
        {"product": {"id": "EX44", "prices": [{"price": {"net": "51.00"}}]}},
    ])
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(200, json=[
            {
                "server": {
                    "server_ip": "88.99.1.1",
                    "server_name": "dedicated-01",
                    "product": "EX44",
                    "dc": "FSN1-DC14",
                    "status": "ready",
                    "ip": ["88.99.1.1"],
                }
            },
        ])
    )

    servers = await provider.discover_servers()
    assert len(servers) == 1
    s = servers[0]
    assert s.hostname == "dedicated-01"
    assert s.provider == "hetzner_robot"
    assert s.project == "test-robot"
    assert s.status == "running"
    assert s.ip_public == "88.99.1.1"
    assert s.server_type == "EX44"
    assert s.location == "FSN1-DC14"
    assert s.location_city == "Falkenstein"
    assert s.location_country == "DE"
    assert s.network_zone == "eu-central"
    assert s.cost_monthly_eur == 51.0  # live API overrides static


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_static_pricing_fallback(provider):
    """When /order/server/product returns 401, fall back to static pricing table."""
    respx.get(f"{HETZNER_ROBOT_API}/order/server/product").mock(
        return_value=httpx.Response(401, json={"error": {"status": 401}})
    )
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(200, json=[
            {
                "server": {
                    "server_ip": "88.99.1.1",
                    "server_name": "dedicated-01",
                    "product": "EX44",
                    "dc": "FSN1-DC14",
                    "status": "ready",
                    "ip": ["88.99.1.1"],
                }
            },
        ])
    )

    servers = await provider.discover_servers()
    assert len(servers) == 1
    assert servers[0].cost_monthly_eur is None  # no static prices; use cost overrides


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_basic_auth(provider):
    """Verify basic auth header is sent."""
    _mock_pricing()
    route = respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(200, json=[])
    )
    await provider.discover_servers()
    assert route.called
    req = route.calls[0].request
    assert "authorization" in {k.lower() for k in req.headers.keys()}


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_no_credentials():
    config = ProviderConfig(
        type="hetzner_robot", name="no-creds",
        extras={"username_env": "NOPE_USER", "password_env": "NOPE_PASS"},
    )
    p = HetznerRobotProvider(config)
    servers = await p.discover_servers()
    assert servers == []


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_auth_failure(provider):
    _mock_pricing()
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(401, json={"error": {"status": 401, "code": "UNAUTHORIZED"}})
    )
    servers = await provider.discover_servers()
    assert servers == []


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_timeout(provider):
    _mock_pricing()
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(side_effect=httpx.ConnectTimeout("timeout"))
    servers = await provider.discover_servers()
    assert servers == []


@pytest.mark.asyncio
@respx.mock
async def test_discover_resources_storage_boxes(provider):
    respx.get(f"{HETZNER_ROBOT_API}/storagebox").mock(
        return_value=httpx.Response(200, json=[
            {
                "storagebox": {
                    "id": 123,
                    "name": "backup-box",
                    "disk_quota": 1024,
                    "disk_usage": 512,
                    "location": "FSN1",
                }
            },
        ])
    )

    resources = await provider.discover_resources()
    assert len(resources) == 1
    r = resources[0]
    assert r.type == "storage_box"
    assert r.name == "backup-box"
    assert r.provider == "hetzner_robot"
    assert r.project == "test-robot"
    assert r.details["disk_quota_tb"] == 1.0
    assert r.details["disk_usage_gb"] == 512


@pytest.mark.asyncio
@respx.mock
async def test_discover_resources_no_credentials():
    config = ProviderConfig(
        type="hetzner_robot", name="no-creds",
        extras={"username_env": "NOPE", "password_env": "NOPE"},
    )
    p = HetznerRobotProvider(config)
    resources = await p.discover_resources()
    assert resources == []


@pytest.mark.asyncio
@respx.mock
async def test_discover_resources_api_error(provider):
    respx.get(f"{HETZNER_ROBOT_API}/storagebox").mock(
        return_value=httpx.Response(500, text="Internal Server Error")
    )
    resources = await provider.discover_resources()
    assert resources == []


@pytest.mark.asyncio
@respx.mock
async def test_discover_servers_string_ip(provider):
    """Robot API sometimes returns ip as a string instead of list."""
    _mock_pricing()
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(200, json=[
            {
                "server": {
                    "server_ip": "88.99.2.2",
                    "server_name": "ded-02",
                    "product": "AX51",
                    "dc": "NBG1",
                    "status": "ready",
                    "ip": "88.99.2.2",
                }
            },
        ])
    )

    servers = await provider.discover_servers()
    assert len(servers) == 1
    assert servers[0].ip_public == "88.99.2.2"
    assert servers[0].location_city == "Nuremberg"
    assert servers[0].location_country == "DE"
