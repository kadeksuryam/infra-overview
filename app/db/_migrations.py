from __future__ import annotations

import logging
from typing import Callable, Awaitable

logger = logging.getLogger(__name__)

# Each migration is an async function taking the Database instance.
# Migrations are indexed by version number (1-based).
# Version 1 = baseline (initial schema already applied by _schema.py).

Migration = Callable[..., Awaitable[None]]


async def _migration_001_baseline(db) -> None:
    """Baseline migration — schema already created by _schema.py, nothing to do."""
    pass


async def _migration_002_drop_node_metrics_columns(db) -> None:
    """Remove node_exporter_port and cadvisor_port from admin_customers (direct scraper removed)."""
    for col in ("node_exporter_port", "cadvisor_port"):
        try:
            await db._execute(f"ALTER TABLE admin_customers DROP COLUMN IF EXISTS {col}")
        except Exception:
            logger.warning("Could not drop column %s (may not exist)", col)


async def _migration_003_health_monitoring(db) -> None:
    """Add health_check_history, health_incidents, and cached_uptime tables."""
    # Tables and indexes are created by SCHEMA in _schema.py on connect(),
    # so they already exist by the time migrations run. This migration exists
    # to record the version bump.
    pass


async def _migration_004_server_cost_overrides(db) -> None:
    """Add server_cost_overrides table for manual pricing."""
    pass


# Register migrations in order. The list index + 1 = version number.
MIGRATIONS: list[Migration] = [
    _migration_001_baseline,
    _migration_002_drop_node_metrics_columns,
    _migration_003_health_monitoring,
    _migration_004_server_cost_overrides,
]


class MigrationMixin:
    """Mixin that adds schema versioning and forward-only migrations."""

    async def _ensure_schema_version_table(self) -> None:
        """Create the schema_version table if it doesn't exist."""
        await self._pool.execute(
            "CREATE TABLE IF NOT EXISTS schema_version ("
            "  version INTEGER NOT NULL,"
            "  applied_at TEXT NOT NULL,"
            "  description TEXT"
            ")"
        )

    async def _get_current_version(self) -> int:
        """Return the highest applied migration version, or 0 if none."""
        row = await self._fetchval("SELECT MAX(version) FROM schema_version")
        return row if row is not None else 0

    async def _record_migration(self, version: int, description: str) -> None:
        """Record a migration as applied."""
        from app.db._schema import _utc_now
        await self._execute(
            "INSERT INTO schema_version (version, applied_at, description) "
            "VALUES ($1, $2, $3)",
            version, _utc_now(), description,
        )

    async def run_migrations(self) -> None:
        """Run any pending migrations in order."""
        await self._ensure_schema_version_table()
        current = await self._get_current_version()
        target = len(MIGRATIONS)

        if current >= target:
            logger.debug("Schema is up to date at version %d", current)
            return

        logger.info(
            "Running migrations: current version %d, target version %d",
            current, target,
        )

        for version_idx in range(current, target):
            version = version_idx + 1
            migration = MIGRATIONS[version_idx]
            desc = migration.__doc__ or migration.__name__
            logger.info("Applying migration %d: %s", version, desc)
            await migration(self)
            await self._record_migration(version, desc)
            logger.info("Migration %d applied successfully", version)

        logger.info("All migrations applied. Schema is now at version %d", target)
