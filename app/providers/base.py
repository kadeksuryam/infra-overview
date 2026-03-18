from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.config import ProviderConfig
from app.models import DiscoveredResource, DiscoveredServer


class CloudProvider(ABC):
    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @abstractmethod
    async def discover_servers(self) -> list[DiscoveredServer]: ...

    @abstractmethod
    async def discover_resources(self) -> list[DiscoveredResource]: ...

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        """Test connectivity with the given credentials.
        Returns {ok: bool, message/error: str}."""
        return {"ok": False, "error": "test_connection not implemented for this provider"}

    @classmethod
    def credential_fields(cls) -> list[dict]:
        """Return [{name, label, type, required}] for admin form generation."""
        return []

    async def list_server_types(self) -> list[Any]:
        """Return available server types with specs. Default: not implemented."""
        return []

    async def close(self) -> None:
        """Release held resources (e.g. HTTP clients). Override in subclasses."""
