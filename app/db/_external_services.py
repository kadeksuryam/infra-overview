from __future__ import annotations

from app.db._schema import _utc_now


class ExternalServiceMixin:
    async def list_admin_external_services(self) -> list[dict]:
        if not self._pool and not self._db:
            return []
        return await self._fetch(
            "SELECT id, customer_slug, project, platform, name, description, url, cost_monthly_eur, "
            "created_at, updated_at FROM admin_external_services ORDER BY name"
        )

    async def get_admin_external_service(self, service_id: int) -> dict | None:
        if not self._pool and not self._db:
            return None
        return await self._fetchrow(
            "SELECT * FROM admin_external_services WHERE id = $1", service_id,
        )

    async def create_admin_external_service(self, project: str, platform: str, name: str,
                                             description: str | None, url: str | None,
                                             cost: float | None,
                                             customer_slug: str | None = None) -> int:
        if not self._pool and not self._db:
            return 0
        now = _utc_now()
        return await self._execute_returning_id(
            "INSERT INTO admin_external_services "
            "(customer_slug, project, platform, name, description, url, cost_monthly_eur, created_at, updated_at) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) RETURNING id",
            customer_slug, project, platform, name, description, url, cost, now, now,
        )

    async def update_admin_external_service(self, service_id: int, project: str, platform: str,
                                             name: str, description: str | None,
                                             url: str | None, cost: float | None,
                                             customer_slug: str | None = None) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        await self._execute(
            "UPDATE admin_external_services SET customer_slug = $1, project = $2, platform = $3, name = $4, "
            "description = $5, url = $6, cost_monthly_eur = $7, updated_at = $8 WHERE id = $9",
            customer_slug, project, platform, name, description, url, cost, now, service_id,
        )

    async def delete_admin_external_service(self, service_id: int) -> None:
        if not self._pool and not self._db:
            return
        await self._execute("DELETE FROM admin_external_services WHERE id = $1", service_id)
