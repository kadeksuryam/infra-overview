"""Sync smoke tests for providers.hetzner_robot.

Covers the critical paths the live scheduler depends on: no-credentials
guard, discover_servers happy path with DC-prefix → location lookup, the
storage_box resource path, and graceful handling when /order/server/product
is unavailable (which is the common case for read-only Robot accounts).
"""
import httpx
import pytest
import respx

from core.app_config import ProviderConfig
from providers.hetzner_robot import HETZNER_ROBOT_API, HetznerRobotProvider


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setenv("TEST_HR_USER", "u1")
    monkeypatch.setenv("TEST_HR_PASS", "p1")
    return HetznerRobotProvider(
        ProviderConfig(
            type="hetzner_robot",
            name="test-robot",
            extras={"username_env": "TEST_HR_USER", "password_env": "TEST_HR_PASS"},
        )
    )


def test_discover_servers_no_credentials():
    p = HetznerRobotProvider(
        ProviderConfig(type="hetzner_robot", name="empty", extras={})
    )
    assert p.discover_servers() == []
    assert p.discover_resources() == []


@respx.mock
def test_discover_servers_happy_path(provider):
    # Pricing endpoint typically 404s for read-only accounts — we test that path.
    respx.get(f"{HETZNER_ROBOT_API}/order/server/product").mock(
        return_value=httpx.Response(404, json={"error": {"status": 404}})
    )
    respx.get(f"{HETZNER_ROBOT_API}/server").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "server": {
                        "server_name": "robot-1",
                        "server_ip": "88.99.1.1",
                        "ip": ["88.99.1.1"],
                        "status": "ready",
                        "dc": "FSN1-DC14",
                        "product": "AX41-NVMe",
                    }
                },
                {
                    "server": {
                        "server_name": "robot-2",
                        "ip": "88.99.1.2",  # legacy single-string variant
                        "status": "down",
                        "dc": "NBG1-DC3",
                        "product": "EX44",
                    }
                },
            ],
        )
    )

    servers = provider.discover_servers()
    assert len(servers) == 2

    s1 = servers[0]
    assert s1.hostname == "robot-1"
    assert s1.provider == "hetzner_robot"
    assert s1.provider_name == "test-robot"
    assert s1.project == "test-robot"
    assert s1.status == "running"
    assert s1.ip_public == "88.99.1.1"
    assert s1.server_type == "AX41-NVMe"
    assert s1.location == "FSN1-DC14"
    assert s1.location_city == "Falkenstein"
    assert s1.location_country == "DE"
    assert s1.network_zone == "eu-central"

    s2 = servers[1]
    assert s2.hostname == "robot-2"
    assert s2.status == "unknown"  # not "ready"
    assert s2.ip_public == "88.99.1.2"
    assert s2.location_city == "Nuremberg"


@respx.mock
def test_discover_resources_storage_boxes(provider):
    respx.get(f"{HETZNER_ROBOT_API}/storagebox").mock(
        return_value=httpx.Response(
            200,
            json=[
                {
                    "storagebox": {
                        "id": 12345,
                        "name": "backup-1",
                        "disk_quota": 5120,  # MB
                        "disk_usage": 2400,
                        "location": "FSN1",
                    }
                }
            ],
        )
    )
    resources = provider.discover_resources()
    assert len(resources) == 1
    r = resources[0]
    assert r.type == "storage_box"
    assert r.name == "backup-1"
    assert r.details["disk_quota_tb"] == 5  # 5120 / 1024
    assert r.details["disk_usage_gb"] == 2400
    assert r.details["location"] == "FSN1"
