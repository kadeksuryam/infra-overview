from __future__ import annotations

import logging
import re
from pathlib import Path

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

logger = logging.getLogger(__name__)

# Regex to translate $1, $2, ... → ? for SQLite
_PG_PLACEHOLDER = re.compile(r"\$\d+")

# SQLite schema adjustments
_SQLITE_SCHEMA_REPLACEMENTS = [
    ("SERIAL PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT"),
    ("BOOLEAN NOT NULL DEFAULT TRUE", "INTEGER NOT NULL DEFAULT 1"),
    ("DOUBLE PRECISION", "REAL"),
]

# SQL translations for SQLite compatibility
_SQLITE_SQL_PATTERNS = [
    # INSERT ... ON CONFLICT (...) DO UPDATE SET ... → INSERT OR REPLACE
    (re.compile(
        r"INSERT\s+INTO\s+(\S+)\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)\s*"
        r"ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+UPDATE\s+SET\s+.+",
        re.IGNORECASE | re.DOTALL,
    ), None),  # handled by custom function
    # INSERT ... ON CONFLICT ... DO NOTHING → INSERT OR IGNORE
    (re.compile(
        r"INSERT\s+INTO\s+(\S+)\s*\(([^)]+)\)\s*VALUES\s*\(([^)]+)\)\s*"
        r"ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+NOTHING",
        re.IGNORECASE | re.DOTALL,
    ), None),  # handled by custom function
]


def _translate_sql_for_sqlite(sql: str) -> str:
    """Translate PostgreSQL SQL to SQLite-compatible SQL."""
    # ON CONFLICT ... DO NOTHING → INSERT OR IGNORE
    if re.search(r"ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+NOTHING", sql, re.IGNORECASE):
        sql = re.sub(r"INSERT\s+INTO", "INSERT OR IGNORE INTO", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\s*ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+NOTHING", "", sql, flags=re.IGNORECASE)
    # ON CONFLICT ... DO UPDATE SET ... → INSERT OR REPLACE
    elif re.search(r"ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+UPDATE", sql, re.IGNORECASE):
        sql = re.sub(r"INSERT\s+INTO", "INSERT OR REPLACE INTO", sql, flags=re.IGNORECASE)
        sql = re.sub(r"\s*ON\s+CONFLICT\s*\([^)]+\)\s*DO\s+UPDATE\s+SET\s+.+", "", sql, flags=re.IGNORECASE | re.DOTALL)
    # RETURNING id → strip it (handled by lastrowid)
    sql = re.sub(r"\s+RETURNING\s+id\s*$", "", sql, flags=re.IGNORECASE)
    # TRUE/FALSE → 1/0
    sql = re.sub(r"\bTRUE\b", "1", sql)
    sql = re.sub(r"\bFALSE\b", "0", sql)
    # $1, $2, ... → ?
    sql = _PG_PLACEHOLDER.sub("?", sql)
    return sql


def _split_schema(schema: str) -> list[str]:
    """Split schema DDL into individual statements."""
    return [s.strip() for s in schema.split(";") if s.strip()]


def _sqlite_schema(schema: str) -> str:
    """Convert PostgreSQL schema DDL to SQLite-compatible DDL."""
    result = schema
    for pg, sqlite in _SQLITE_SCHEMA_REPLACEMENTS:
        result = result.replace(pg, sqlite)
    return result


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
):
    def __init__(self, dsn: str | Path) -> None:
        self.dsn = str(dsn)
        self._is_pg = self.dsn.startswith("postgresql://") or self.dsn.startswith("postgres://")
        self._pool = None  # asyncpg.Pool (PostgreSQL)
        self._db = None    # aiosqlite.Connection (SQLite, for tests)

    async def connect(self) -> None:
        if self._is_pg:
            import asyncpg
            self._pool = await asyncpg.create_pool(self.dsn, min_size=2, max_size=10)
            async with self._pool.acquire() as conn:
                for stmt in _split_schema(SCHEMA):
                    await conn.execute(stmt)
        else:
            import aiosqlite
            # SQLite path — strip sqlite:// prefix if present
            path = self.dsn.replace("sqlite://", "") if self.dsn.startswith("sqlite://") else self.dsn
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self._db = await aiosqlite.connect(path)
            self._db.row_factory = aiosqlite.Row
            await self._db.executescript(_sqlite_schema(SCHEMA))
            await self._db.execute("PRAGMA foreign_keys = ON")
            await self._db.commit()

    async def close(self) -> None:
        if self._pool:
            await self._pool.close()
            self._pool = None
        if self._db:
            await self._db.close()
            self._db = None

    # --- Unified query interface ---
    # All mixin code calls these methods. They dispatch to asyncpg or aiosqlite.

    async def _fetch(self, sql: str, *args) -> list[dict]:
        """Fetch all rows as list of dicts."""
        if self._is_pg:
            rows = await self._pool.fetch(sql, *args)
            return [dict(r) for r in rows]
        else:
            sql_t = _translate_sql_for_sqlite(sql)
            cursor = await self._db.execute(sql_t, args if args else None)
            rows = await cursor.fetchall()
            return [dict(r) for r in rows]

    async def _fetchrow(self, sql: str, *args) -> dict | None:
        """Fetch a single row as dict, or None."""
        if self._is_pg:
            row = await self._pool.fetchrow(sql, *args)
            return dict(row) if row else None
        else:
            sql_t = _translate_sql_for_sqlite(sql)
            cursor = await self._db.execute(sql_t, args if args else None)
            row = await cursor.fetchone()
            return dict(row) if row else None

    async def _fetchval(self, sql: str, *args):
        """Fetch a single scalar value."""
        if self._is_pg:
            return await self._pool.fetchval(sql, *args)
        else:
            sql_t = _translate_sql_for_sqlite(sql)
            cursor = await self._db.execute(sql_t, args if args else None)
            row = await cursor.fetchone()
            return row[0] if row else None

    async def _execute(self, sql: str, *args) -> None:
        """Execute a statement without returning results."""
        if self._is_pg:
            await self._pool.execute(sql, *args)
        else:
            sql_t = _translate_sql_for_sqlite(sql)
            await self._db.execute(sql_t, args if args else None)
            await self._db.commit()

    async def _execute_returning_id(self, sql: str, *args) -> int:
        """Execute an INSERT ... RETURNING id and return the id."""
        if self._is_pg:
            row = await self._pool.fetchrow(sql, *args)
            return row["id"] if row else 0
        else:
            # Strip RETURNING id — use lastrowid instead
            sql_t = _translate_sql_for_sqlite(sql)
            cursor = await self._db.execute(sql_t, args if args else None)
            await self._db.commit()
            return cursor.lastrowid or 0

    async def _execute_many_in_transaction(self, queries: list[tuple[str, tuple]]) -> None:
        """Execute multiple statements atomically."""
        if self._is_pg:
            async with self._pool.acquire() as conn:
                async with conn.transaction():
                    for sql, args in queries:
                        await conn.execute(sql, *args)
        else:
            for sql, args in queries:
                sql_t = _translate_sql_for_sqlite(sql)
                await self._db.execute(sql_t, args if args else None)
            await self._db.commit()

    async def acquire_advisory_lock(self, lock_id: int = 42) -> bool:
        """Try to acquire a PostgreSQL advisory lock. Returns True if acquired.
        Always returns True for SQLite (single-process)."""
        if self._is_pg:
            return await self._pool.fetchval("SELECT pg_try_advisory_lock($1)", lock_id)
        return True

    async def release_advisory_lock(self, lock_id: int = 42) -> None:
        """Release a PostgreSQL advisory lock. No-op for SQLite."""
        if self._is_pg:
            await self._pool.fetchval("SELECT pg_advisory_unlock($1)", lock_id)
