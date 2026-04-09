"""Sync provider ABC — port of `app/providers/base.py`."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from core.app_config import ProviderConfig
from core.dtos import DiscoveredResource, DiscoveredServer


class CloudProvider(ABC):
    def __init__(self, config: ProviderConfig) -> None:
        self.config = config

    @abstractmethod
    def discover_servers(self) -> list[DiscoveredServer]: ...

    @abstractmethod
    def discover_resources(self) -> list[DiscoveredResource]: ...

    @staticmethod
    def test_connection(credentials: dict) -> dict:
        """Validate the given credentials. Returns {ok: bool, message/error: str}."""
        return {"ok": False, "error": "test_connection not implemented for this provider"}

    @classmethod
    def credential_fields(cls) -> list[dict]:
        """Return [{name, label, type, required}] for admin form generation."""
        return []

    def list_server_types(self) -> list[Any]:
        """Return available server types with specs. Default: not implemented."""
        return []

    def close(self) -> None:
        """Release held resources (e.g. HTTP clients). Override in subclasses."""
