"""Database layer — PostgreSQL only.

Uses asyncpg connection pool for all operations. Advisory locks prevent
concurrent scheduler runs in multi-replica Kubernetes deployments.
"""
from __future__ import annotations

import logging

from app.db._schema import SCHEMA
from app.db._customers import CustomerMixin
from app.db._collection_runs import CollectionRunsMixin
from app.db._providers import ProviderMixin
from app.db._admin_customers import AdminCustomerMixin
from app.db._static_hosts import StaticHostMixin
from app.db._external_services import ExternalServiceMixin
from app.db._seeding import SeedingMixin
from app.db._catalog import CatalogMixin
from app.db._cache import CacheMixin
from app.db._sessions import SessionMixin
from app.db._migrations import MigrationMixin
from app.db._health_history import HealthHistoryMixin

logger = logging.getLogger(__name__)


def _split_schema(schema: str) -> list[str]:
    """Split schema DDL into individual statements."""
    return [s.strip() for s in schema.split(";") if s.strip()]


class Database(
    CustomerMixin,
    CollectionRunsMixin,
    ProviderMixin,
    AdminCustomerMixin,
    StaticHostMixin,
    ExternalServiceMixin,
    SeedingMixin,
    CatalogMixin,
    CacheMixin,
    SessionMixin,
    MigrationMixin,
    HealthHistoryMixin,
):
    def __init__(self, dsn: str) -> None:
        self.dsn = str(dsn)
        self._pool = None  # asyncpg.Pool

    async def connect(self) -> None:
        import asyncpg
        self._pool = await asyncpg.create_pool(self.dsn, min_size=2, max_size=20)
        async with self._pool.acquire() as conn:
            for stmt in _split_schema(SCHEMA):
                await conn.execute(stmt)
        await self.run_migrations()

    async def close(self) -> None:
        if self._pool:
            await self._pool.close()
            self._pool = None

    # --- Unified query interface ---

    async def _fetch(self, sql: str, *args) -> list[dict]:
        """Fetch all rows as list of dicts."""
        rows = await self._pool.fetch(sql, *args)
        return [dict(r) for r in rows]

    async def _fetchrow(self, sql: str, *args) -> dict | None:
        """Fetch a single row as dict, or None."""
        row = await self._pool.fetchrow(sql, *args)
        return dict(row) if row else None

    async def _fetchval(self, sql: str, *args):
        """Fetch a single scalar value."""
        return await self._pool.fetchval(sql, *args)

    async def _execute(self, sql: str, *args) -> None:
        """Execute a statement without returning results."""
        await self._pool.execute(sql, *args)

    async def _execute_returning_id(self, sql: str, *args) -> int:
        """Execute an INSERT ... RETURNING id and return the id."""
        row = await self._pool.fetchrow(sql, *args)
        return row["id"] if row else 0

    async def _execute_many_in_transaction(self, queries: list[tuple[str, tuple]]) -> None:
        """Execute multiple statements atomically."""
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                for sql, args in queries:
                    await conn.execute(sql, *args)

    async def acquire_advisory_lock(self, lock_id: int = 42) -> bool:
        """Try to acquire a PostgreSQL advisory lock. Returns True if acquired.

        Advisory locks are session-level — bound to the database connection.
        We acquire a dedicated connection from the pool and hold it until
        release, otherwise acquire and release would run on different
        connections and the lock would never be freed.
        """
        conn = await self._pool.acquire()
        result = await conn.fetchval("SELECT pg_try_advisory_lock($1)", lock_id)
        if result:
            self._advisory_lock_conn = conn
            return True
        else:
            await self._pool.release(conn)
            return False

    async def release_advisory_lock(self, lock_id: int = 42) -> None:
        """Release a PostgreSQL advisory lock."""
        conn = getattr(self, "_advisory_lock_conn", None)
        if conn:
            try:
                await conn.fetchval("SELECT pg_advisory_unlock($1)", lock_id)
            finally:
                await self._pool.release(conn)
                self._advisory_lock_conn = None
