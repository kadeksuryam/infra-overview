from __future__ import annotations

from app.db._schema import _utc_now


class StaticHostMixin:
    async def list_admin_static_hosts(self) -> list[dict]:
        if not self._pool and not self._db:
            return []
        return await self._fetch(
            "SELECT id, hostname, customer_slug, project, environment, provider, ip, cost_monthly, created_at, updated_at "
            "FROM admin_static_hosts ORDER BY hostname"
        )

    async def get_admin_static_host(self, host_id: int) -> dict | None:
        if not self._pool and not self._db:
            return None
        return await self._fetchrow(
            "SELECT * FROM admin_static_hosts WHERE id = $1", host_id,
        )

    async def create_admin_static_host(self, hostname: str, project: str,
                                        environment: str, provider: str, ip: str | None,
                                        customer_slug: str | None = None,
                                        cost_monthly: float | None = None) -> int:
        if not self._pool and not self._db:
            return 0
        now = _utc_now()
        return await self._execute_returning_id(
            "INSERT INTO admin_static_hosts (hostname, customer_slug, project, environment, provider, ip, cost_monthly, created_at, updated_at) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id",
            hostname, customer_slug, project, environment, provider, ip, cost_monthly, now, now,
        )

    async def update_admin_static_host(self, host_id: int, hostname: str, project: str,
                                        environment: str, provider: str, ip: str | None,
                                        customer_slug: str | None = None,
                                        cost_monthly: float | None = None) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        await self._execute(
            "UPDATE admin_static_hosts SET hostname = $1, customer_slug = $2, project = $3, environment = $4, "
            "provider = $5, ip = $6, cost_monthly = $7, updated_at = $8 WHERE id = $9",
            hostname, customer_slug, project, environment, provider, ip, cost_monthly, now, host_id,
        )

    async def delete_admin_static_host(self, host_id: int) -> None:
        if not self._pool and not self._db:
            return
        await self._execute("DELETE FROM admin_static_hosts WHERE id = $1", host_id)
