import pytest
import httpx
import respx

from app.config import UptimeKumaConfig
from app.connectors.uptime_kuma import UptimeKumaConnector
from app.models import Server


@pytest.fixture
def uk_config():
    return UptimeKumaConfig(enabled=True, url="https://status.example.com", api_key="test-key")


@pytest.fixture
def connector(uk_config):
    return UptimeKumaConnector(uk_config)


def make_server(hostname="app-prod"):
    return Server(hostname=hostname, provider="hetzner_cloud")


@pytest.mark.asyncio
@respx.mock
async def test_fetch_monitors(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [
                {
                    "monitorList": [
                        {
                            "name": "app-prod",
                            "status": 1,
                            "url": "https://app.example.com",
                            "avgPing": 42,
                            "tags": [{"name": "hostname", "value": "app-prod"}],
                        },
                        {
                            "name": "db-prod",
                            "status": 0,
                            "url": "https://db.example.com",
                            "avgPing": None,
                            "tags": [{"name": "hostname", "value": "db-prod"}],
                        },
                    ]
                }
            ]
        })
    )

    monitors = await connector.fetch_monitors()
    assert "app-prod" in monitors
    assert "db-prod" in monitors
    assert monitors["app-prod"][0].status == "up"
    assert monitors["app-prod"][0].response_time_ms == 42
    assert monitors["db-prod"][0].status == "down"


@pytest.mark.asyncio
@respx.mock
async def test_fetch_monitors_fallback_to_name(connector):
    """When no hostname tag, use monitor name as hostname."""
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [
                {
                    "monitorList": [
                        {
                            "name": "web-server",
                            "status": 1,
                            "tags": [],
                        },
                    ]
                }
            ]
        })
    )

    monitors = await connector.fetch_monitors()
    assert "web-server" in monitors


@pytest.mark.asyncio
@respx.mock
async def test_collect_with_monitors(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [
                {
                    "monitorList": [
                        {
                            "name": "app-prod",
                            "status": 1,
                            "url": "https://app.example.com",
                            "avgPing": 42,
                            "tags": [{"name": "hostname", "value": "app-prod"}],
                        },
                    ]
                }
            ]
        })
    )

    server = make_server("app-prod")
    result = await connector.collect(server)
    assert len(result.health_checks) == 1
    assert result.health_checks[0].source == "uptime_kuma"
    assert result.health_checks[0].status == "up"


@pytest.mark.asyncio
@respx.mock
async def test_collect_no_matching_monitor(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={"publicGroupList": []})
    )

    server = make_server("unknown-host")
    result = await connector.collect(server)
    assert result.health_checks == []


@pytest.mark.asyncio
@respx.mock
async def test_fetch_monitors_api_error(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(500, text="Server Error")
    )

    monitors = await connector.fetch_monitors()
    assert monitors == {}


@pytest.mark.asyncio
@respx.mock
async def test_fetch_monitors_timeout(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        side_effect=httpx.ConnectTimeout("timeout")
    )

    monitors = await connector.fetch_monitors()
    assert monitors == {}


def test_can_handle(connector):
    server = make_server()
    assert connector.can_handle(server) is True


def test_can_handle_disabled():
    cfg = UptimeKumaConfig(enabled=False)
    c = UptimeKumaConnector(cfg)
    assert c.can_handle(make_server()) is False


def test_can_handle_no_url():
    cfg = UptimeKumaConfig(enabled=True, url=None)
    c = UptimeKumaConnector(cfg)
    assert c.can_handle(make_server()) is False


@pytest.mark.asyncio
@respx.mock
async def test_empty_hostname_skipped(connector):
    """Monitors with no hostname tag and empty name should be skipped."""
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [
                {
                    "monitorList": [
                        {
                            "name": "",
                            "status": 1,
                            "tags": [],
                        },
                        {
                            "name": "valid-host",
                            "status": 1,
                            "tags": [],
                        },
                    ]
                }
            ]
        })
    )

    monitors = await connector.fetch_monitors()
    assert "" not in monitors
    assert "valid-host" in monitors


@pytest.mark.asyncio
@respx.mock
async def test_maintenance_status(connector):
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [
                {
                    "monitorList": [
                        {
                            "name": "maint-host",
                            "status": 3,
                            "tags": [{"name": "hostname", "value": "maint-host"}],
                        },
                    ]
                }
            ]
        })
    )

    monitors = await connector.fetch_monitors()
    assert monitors["maint-host"][0].status == "maintenance"


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_invalidates_cache(connector):
    """collect_all should refetch monitors, not reuse stale cache."""
    # First call populates cache
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [{
                "monitorList": [{
                    "name": "host-a", "status": 1, "tags": [{"name": "hostname", "value": "host-a"}],
                }]
            }]
        })
    )
    await connector.fetch_monitors()
    assert "host-a" in connector._monitors_cache

    # Second call via collect_all should refetch (cache invalidated)
    respx.get("https://status.example.com/api/status-page/default").mock(
        return_value=httpx.Response(200, json={
            "publicGroupList": [{
                "monitorList": [{
                    "name": "host-b", "status": 1, "tags": [{"name": "hostname", "value": "host-b"}],
                }]
            }]
        })
    )
    results = await connector.collect_all([make_server("host-b")])
    assert len(results) == 1
    assert results[0].hostname == "host-b"
    # Old cache entry should be gone
    assert "host-a" not in connector._monitors_cache


def test_invalidate_cache(connector):
    connector._monitors_cache = {"old": []}
    connector.invalidate_cache()
    assert connector._monitors_cache is None
