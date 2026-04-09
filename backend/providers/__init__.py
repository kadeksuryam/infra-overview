"""Provider factory — port of `app/providers/__init__.py`."""
from __future__ import annotations

from core.app_config import ProviderConfig
from providers.base import CloudProvider
from providers.cloudflare import CloudflareProvider
from providers.hetzner_cloud import HetznerCloudProvider
from providers.hetzner_robot import HetznerRobotProvider

_PROVIDER_TYPES: dict[str, type[CloudProvider]] = {
    "hetzner_cloud": HetznerCloudProvider,
    "hetzner_robot": HetznerRobotProvider,
    "cloudflare": CloudflareProvider,
}


def create_provider(config: ProviderConfig) -> CloudProvider:
    cls = _PROVIDER_TYPES.get(config.type)
    if cls is None:
        raise ValueError(f"Unknown provider type: {config.type}")
    return cls(config)
