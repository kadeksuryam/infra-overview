from __future__ import annotations

import logging

from pydantic import ValidationError

from app.db._schema import _utc_now
from app.models import Customer

logger = logging.getLogger(__name__)


class CustomerMixin:
    async def store_customers(self, customers: list[Customer]) -> None:
        if not self._pool:
            return
        now = _utc_now()
        queries = []
        for c in customers:
            queries.append((
                "INSERT INTO customers (slug, data, updated_at) VALUES ($1, $2, $3) "
                "ON CONFLICT (slug) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                (c.slug, c.model_dump_json(), now),
            ))
        await self._execute_many_in_transaction(queries)
        # Invalidate the API response cache so consumers see fresh data
        try:
            from app.api.routes import invalidate_customer_cache
            invalidate_customer_cache()
        except ImportError:
            pass

    async def load_customers(self) -> list[Customer]:
        if not self._pool:
            return []
        rows = await self._fetch("SELECT data FROM customers ORDER BY slug")
        customers = []
        for row in rows:
            try:
                customers.append(Customer.model_validate_json(row["data"]))
            except (ValueError, ValidationError) as e:
                logger.warning("Failed to deserialize customer from cache: %s", e)
        return customers

    async def get_last_updated(self) -> str | None:
        if not self._pool:
            return None
        return await self._fetchval("SELECT MAX(updated_at) FROM customers")
