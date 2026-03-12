import pytest
import httpx
import respx

from app.config import HealthcheckConfig, HealthcheckEndpoint
from app.connectors.healthcheck import HealthcheckConnector
from app.models import Server


@pytest.fixture
def hc_config():
    return HealthcheckConfig(
        enabled=True,
        timeout_seconds=3,
        endpoints=[
            HealthcheckEndpoint(hostname="app-prod", url="http://10.0.0.1/health", expected_status=200),
            HealthcheckEndpoint(hostname="app-prod", url="http://10.0.0.1/ready", expected_status=200),
            HealthcheckEndpoint(hostname="other-host", url="http://10.0.0.2/health", expected_status=200),
        ],
    )


@pytest.fixture
def connector(hc_config):
    return HealthcheckConnector(hc_config)


def make_server(hostname="app-prod"):
    return Server(hostname=hostname, provider="hetzner_cloud")


def test_can_handle(connector):
    assert connector.can_handle(make_server("app-prod")) is True
    assert connector.can_handle(make_server("other-host")) is True
    assert connector.can_handle(make_server("unknown")) is False


@pytest.mark.asyncio
@respx.mock
async def test_collect_healthy(connector):
    respx.get("http://10.0.0.1/health").mock(return_value=httpx.Response(200))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert len(result.health_checks) == 2
    assert result.health_checks[0].status == "up"
    assert result.health_checks[0].source == "healthcheck"
    assert result.health_checks[0].response_time_ms is not None
    assert result.health_checks[1].status == "up"


@pytest.mark.asyncio
@respx.mock
async def test_collect_server_error(connector):
    respx.get("http://10.0.0.1/health").mock(return_value=httpx.Response(500))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert result.health_checks[0].status == "down"
    assert result.health_checks[1].status == "up"


@pytest.mark.asyncio
@respx.mock
async def test_collect_non_200_degraded(connector):
    respx.get("http://10.0.0.1/health").mock(return_value=httpx.Response(403))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert result.health_checks[0].status == "degraded"


@pytest.mark.asyncio
@respx.mock
async def test_collect_timeout(connector):
    respx.get("http://10.0.0.1/health").mock(side_effect=httpx.TimeoutException("timeout"))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert result.health_checks[0].status == "down"
    assert result.health_checks[0].response_time_ms is None
    assert result.health_checks[1].status == "up"


@pytest.mark.asyncio
@respx.mock
async def test_collect_connection_error(connector):
    respx.get("http://10.0.0.1/health").mock(side_effect=httpx.ConnectError("refused"))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert result.health_checks[0].status == "down"


@pytest.mark.asyncio
async def test_collect_no_endpoints(connector):
    result = await connector.collect(make_server("unknown-host"))
    assert result.health_checks == []


@pytest.mark.asyncio
@respx.mock
async def test_collect_url_recorded(connector):
    respx.get("http://10.0.0.1/health").mock(return_value=httpx.Response(200))
    respx.get("http://10.0.0.1/ready").mock(return_value=httpx.Response(200))

    result = await connector.collect(make_server("app-prod"))
    assert result.health_checks[0].url == "http://10.0.0.1/health"
    assert result.health_checks[1].url == "http://10.0.0.1/ready"


@pytest.mark.asyncio
@respx.mock
async def test_collect_retries_on_timeout():
    """Healthcheck should retry once on timeout before marking down."""
    config = HealthcheckConfig(
        enabled=True, timeout_seconds=1,
        endpoints=[HealthcheckEndpoint(hostname="retry-host", url="http://10.0.0.3/health")],
    )
    connector = HealthcheckConnector(config)

    call_count = 0
    def side_effect(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            raise httpx.TimeoutException("timeout")
        return httpx.Response(200)

    respx.get("http://10.0.0.3/health").mock(side_effect=side_effect)

    result = await connector.collect(Server(hostname="retry-host", provider="test"))
    assert result.health_checks[0].status == "up"
    assert call_count == 2  # retried once


@pytest.mark.asyncio
@respx.mock
async def test_collect_all_timeouts_marks_down():
    """When all retry attempts time out, status should be down."""
    config = HealthcheckConfig(
        enabled=True, timeout_seconds=1,
        endpoints=[HealthcheckEndpoint(hostname="down-host", url="http://10.0.0.4/health")],
    )
    connector = HealthcheckConnector(config)

    respx.get("http://10.0.0.4/health").mock(side_effect=httpx.TimeoutException("timeout"))

    result = await connector.collect(Server(hostname="down-host", provider="test"))
    assert result.health_checks[0].status == "down"
