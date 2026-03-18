from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import ConnectorResult, Server


class Connector(ABC):
    @abstractmethod
    async def collect(self, server: Server) -> ConnectorResult: ...

    @abstractmethod
    def can_handle(self, server: Server) -> bool: ...

    async def collect_all(self, servers: list[Server]) -> list[ConnectorResult]:
        """Collect from all applicable servers. Override for batch-capable connectors."""
        results: list[ConnectorResult] = []
        for server in servers:
            if self.can_handle(server):
                result = await self.collect(server)
                results.append(result)
        return results

    async def close(self) -> None:
        """Release held resources (e.g. HTTP clients). Override in subclasses."""
