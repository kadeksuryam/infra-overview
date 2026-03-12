import pytest

from app.config import ProviderConfig
from app.providers import create_provider
from app.providers.hetzner_cloud import HetznerCloudProvider
from app.providers.hetzner_robot import HetznerRobotProvider


def test_create_hetzner_cloud():
    config = ProviderConfig(type="hetzner_cloud", name="test", extras={"token": "tok"})
    provider = create_provider(config)
    assert isinstance(provider, HetznerCloudProvider)


def test_create_hetzner_robot():
    config = ProviderConfig(type="hetzner_robot", name="test", extras={"username": "u", "password": "p"})
    provider = create_provider(config)
    assert isinstance(provider, HetznerRobotProvider)


def test_create_unknown_type_raises():
    config = ProviderConfig(type="aws", name="test", extras={})
    with pytest.raises(ValueError, match="Unknown provider type"):
        create_provider(config)
