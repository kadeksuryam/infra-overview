"""Tests for server type catalog and credential_fields."""
import pytest
import httpx
import respx
from cryptography.fernet import Fernet

from app.config import ProviderConfig
from app.crypto import Crypto
from app.db import Database
from app.models import ServerTypeInfo
from app.providers.hetzner_cloud import HetznerCloudProvider, HETZNER_CLOUD_API
from app.providers.hetzner_robot import HetznerRobotProvider
from app.providers import _PROVIDER_TYPES


# --- credential_fields ---

def test_hetzner_cloud_credential_fields():
    fields = HetznerCloudProvider.credential_fields()
    assert len(fields) == 1
    assert fields[0]["name"] == "token"
    assert fields[0]["type"] == "password"
    assert fields[0]["required"] is True


def test_hetzner_robot_credential_fields():
    fields = HetznerRobotProvider.credential_fields()
    assert len(fields) == 2
    names = {f["name"] for f in fields}
    assert "username" in names
    assert "password" in names


def test_all_providers_have_credential_fields():
    for ptype, cls in _PROVIDER_TYPES.items():
        fields = cls.credential_fields()
        assert isinstance(fields, list)
        for f in fields:
            assert "name" in f
            assert "label" in f
            assert "type" in f


# --- list_server_types ---

@pytest.mark.asyncio
@respx.mock
async def test_list_server_types(monkeypatch):
    monkeypatch.setenv("TEST_TOKEN", "test-123")
    config = ProviderConfig(type="hetzner_cloud", name="test", extras={"token_env": "TEST_TOKEN"})
    provider = HetznerCloudProvider(config)

    respx.get(f"{HETZNER_CLOUD_API}/pricing").mock(
        return_value=httpx.Response(200, json={
            "pricing": {
                "server_types": [
                    {"name": "cx22", "prices": [{"price_monthly": {"net": "4.00"}}]},
                    {"name": "ccx13", "prices": [{"price_monthly": {"net": "12.00"}}]},
                ]
            }
        })
    )
    respx.get(f"{HETZNER_CLOUD_API}/server_types").mock(
        return_value=httpx.Response(200, json={
            "server_types": [
                {"name": "cx22", "cores": 2, "memory": 4.0, "disk": 40, "cpu_type": "shared"},
                {"name": "ccx13", "cores": 2, "memory": 8.0, "disk": 80, "cpu_type": "dedicated"},
            ],
            "meta": {"pagination": {"page": 1, "last_page": 1}},
        })
    )

    types = await provider.list_server_types()
    assert len(types) == 2
    cx22 = next(t for t in types if t.name == "cx22")
    assert cx22.cpu_cores == 2
    assert cx22.ram_gb == 4.0
    assert cx22.disk_gb == 40
    assert cx22.cost_monthly == 4.0
    assert cx22.provider == "hetzner_cloud"

    ccx13 = next(t for t in types if t.name == "ccx13")
    assert ccx13.cpu_type == "dedicated"
    assert ccx13.cost_monthly == 12.0


# --- DB: server type catalog ---

@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "types_test.db")
    await database.connect()
    yield database
    await database.close()


@pytest.mark.asyncio
async def test_store_and_load_server_types(db):
    types = [
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0,
                       disk_gb=40, cpu_type="shared", cost_monthly=4.0),
        ServerTypeInfo(name="ccx13", provider="hetzner_cloud", cpu_cores=2, ram_gb=8.0,
                       disk_gb=80, cpu_type="dedicated", cost_monthly=12.0),
    ]
    await db.store_server_types(types)

    loaded = await db.load_server_types()
    assert len(loaded) == 2
    assert loaded[0].name == "cx22"
    assert loaded[1].name == "ccx13"


@pytest.mark.asyncio
async def test_load_server_types_by_provider(db):
    types = [
        ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0),
        ServerTypeInfo(name="ax41", provider="hetzner_robot", cpu_cores=6, ram_gb=64.0),
    ]
    await db.store_server_types(types)

    cloud_types = await db.load_server_types(provider="hetzner_cloud")
    assert len(cloud_types) == 1
    assert cloud_types[0].name == "cx22"


@pytest.mark.asyncio
async def test_server_type_upsert(db):
    types1 = [ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, cost_monthly=4.0)]
    await db.store_server_types(types1)

    # Update the cost
    types2 = [ServerTypeInfo(name="cx22", provider="hetzner_cloud", cpu_cores=2, ram_gb=4.0, cost_monthly=5.0)]
    await db.store_server_types(types2)

    loaded = await db.load_server_types()
    assert len(loaded) == 1
    assert loaded[0].cost_monthly == 5.0


# --- Static host cost ---

@pytest.mark.asyncio
async def test_static_host_cost_monthly(db):
    hid = await db.create_admin_static_host("host-1", "proj", "prod", "manual", "10.0.0.1",
                                             cost_monthly=25.0)
    host = await db.get_admin_static_host(hid)
    assert host["cost_monthly"] == 25.0

    await db.update_admin_static_host(hid, "host-1", "proj", "prod", "manual", "10.0.0.1",
                                       cost_monthly=30.0)
    host = await db.get_admin_static_host(hid)
    assert host["cost_monthly"] == 30.0
