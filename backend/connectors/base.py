"""Sync Connector ABC — port of `app/connectors/base.py`."""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.dtos import ConnectorResult, Server


class Connector(ABC):
    @abstractmethod
    def collect(self, server: Server) -> ConnectorResult: ...

    @abstractmethod
    def can_handle(self, server: Server) -> bool: ...

    def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Collect from all applicable servers. Override for batch-capable connectors."""
        results: list[ConnectorResult] = []
        for server in servers:
            if self.can_handle(server):
                results.append(self.collect(server))
        return results

    def close(self) -> None:
        """Release held resources (e.g. HTTP clients). Override in subclasses."""
