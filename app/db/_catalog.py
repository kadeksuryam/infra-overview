from __future__ import annotations

from app.db._schema import _utc_now
from app.models import ServerTypeInfo


class CatalogMixin:
    async def store_server_types(self, server_types: list[ServerTypeInfo]) -> None:
        """Store server type catalog entries (upsert)."""
        if not self._pool and not self._db:
            return
        now = _utc_now()
        queries = []
        for st in server_types:
            if isinstance(st, ServerTypeInfo):
                queries.append((
                    "INSERT INTO server_type_catalog "
                    "(name, provider, cpu_cores, ram_gb, disk_gb, cpu_type, cost_monthly, cost_currency, location, updated_at) "
                    "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10) "
                    "ON CONFLICT (name, provider) DO UPDATE SET "
                    "cpu_cores = EXCLUDED.cpu_cores, ram_gb = EXCLUDED.ram_gb, disk_gb = EXCLUDED.disk_gb, "
                    "cpu_type = EXCLUDED.cpu_type, cost_monthly = EXCLUDED.cost_monthly, "
                    "cost_currency = EXCLUDED.cost_currency, location = EXCLUDED.location, updated_at = EXCLUDED.updated_at",
                    (st.name, st.provider, st.cpu_cores, st.ram_gb, st.disk_gb,
                     st.cpu_type, st.cost_monthly, st.cost_currency, st.location, now),
                ))
        if queries:
            await self._execute_many_in_transaction(queries)

    async def load_server_types(self, provider: str | None = None) -> list[ServerTypeInfo]:
        """Load server type catalog, optionally filtered by provider."""
        if not self._pool and not self._db:
            return []
        if provider:
            rows = await self._fetch(
                "SELECT * FROM server_type_catalog WHERE provider = $1 ORDER BY cost_monthly",
                provider,
            )
        else:
            rows = await self._fetch(
                "SELECT * FROM server_type_catalog ORDER BY provider, cost_monthly"
            )
        return [
            ServerTypeInfo(
                name=row["name"],
                provider=row["provider"],
                cpu_cores=row["cpu_cores"],
                ram_gb=row["ram_gb"],
                disk_gb=row["disk_gb"],
                cpu_type=row["cpu_type"] or "shared",
                cost_monthly=row["cost_monthly"],
                cost_currency=row["cost_currency"] or "EUR",
                location=row["location"],
            )
            for row in rows
        ]
