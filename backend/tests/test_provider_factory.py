"""Sync port of legacy tests/test_provider_factory.py."""
import pytest

from core.app_config import ProviderConfig
from providers import create_provider
from providers.cloudflare import CloudflareProvider
from providers.hetzner_cloud import HetznerCloudProvider
from providers.hetzner_robot import HetznerRobotProvider


def test_create_hetzner_cloud():
    cfg = ProviderConfig(type="hetzner_cloud", name="test", extras={"token": "tok"})
    assert isinstance(create_provider(cfg), HetznerCloudProvider)


def test_create_hetzner_robot():
    cfg = ProviderConfig(
        type="hetzner_robot", name="test", extras={"username": "u", "password": "p"}
    )
    assert isinstance(create_provider(cfg), HetznerRobotProvider)


def test_create_cloudflare():
    cfg = ProviderConfig(
        type="cloudflare",
        name="test",
        extras={"api_token": "tok", "account_id": "acct"},
    )
    assert isinstance(create_provider(cfg), CloudflareProvider)


def test_create_unknown_type_raises():
    cfg = ProviderConfig(type="aws", name="test", extras={})
    with pytest.raises(ValueError, match="Unknown provider type"):
        create_provider(cfg)
