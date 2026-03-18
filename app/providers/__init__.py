from __future__ import annotations

from app.config import ProviderConfig
from app.providers.base import CloudProvider
from app.providers.cloudflare import CloudflareProvider
from app.providers.hetzner_cloud import HetznerCloudProvider
from app.providers.hetzner_robot import HetznerRobotProvider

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
