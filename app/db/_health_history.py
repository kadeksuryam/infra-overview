from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from app.db._schema import _utc_now

logger = logging.getLogger(__name__)


class HealthHistoryMixin:
    """Database mixin for health check history, incidents, and uptime caching."""

    async def insert_health_checks(
        self, customer_slug: str, checks: list[dict],
    ) -> None:
        """Bulk insert probe results into health_check_history."""
        if not self._pool or not checks:
            return
        queries = []
        for c in checks:
            queries.append((
                "INSERT INTO health_check_history "
                "(customer_slug, hostname, check_name, check_type, status, response_time_ms, checked_at) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7)",
                (
                    customer_slug,
                    c["hostname"],
                    c["check_name"],
                    c["check_type"],
                    c["status"],
                    c.get("response_time_ms"),
                    c.get("checked_at", datetime.now(timezone.utc)),
                ),
            ))
        await self._execute_many_in_transaction(queries)

    async def get_last_status(self, hostname: str, check_name: str) -> str | None:
        """Return the most recent status for a given host+check, or None."""
        if not self._pool:
            return None
        return await self._fetchval(
            "SELECT status FROM health_check_history "
            "WHERE hostname = $1 AND check_name = $2 "
            "ORDER BY checked_at DESC LIMIT 1",
            hostname, check_name,
        )

    async def get_last_status_before(
        self, hostname: str, check_name: str, before: datetime,
    ) -> str | None:
        """Return the most recent status before a given time, for transition detection."""
        if not self._pool:
            return None
        return await self._fetchval(
            "SELECT status FROM health_check_history "
            "WHERE hostname = $1 AND check_name = $2 AND checked_at < $3 "
            "ORDER BY checked_at DESC LIMIT 1",
            hostname, check_name, before,
        )

    async def compute_uptime(self, hostname: str, check_name: str) -> dict:
        """Compute uptime % for 24h, 7d, 30d windows."""
        if not self._pool:
            return {}
        now = datetime.now(timezone.utc)
        result = {}
        for label, delta in [("24h", timedelta(hours=24)),
                             ("7d", timedelta(days=7)),
                             ("30d", timedelta(days=30))]:
            cutoff = now - delta
            row = await self._fetchrow(
                "SELECT COUNT(*) AS total, "
                "COUNT(*) FILTER (WHERE status = 'up') AS up_count "
                "FROM health_check_history "
                "WHERE hostname = $1 AND check_name = $2 AND checked_at >= $3",
                hostname, check_name, cutoff,
            )
            total = row["total"] if row else 0
            up_count = row["up_count"] if row else 0
            result[f"uptime_{label}"] = round(up_count / total * 100, 2) if total > 0 else None
            result[f"total_checks_{label}"] = total
        return result

    async def store_uptime_cache(self, entries: list[dict]) -> None:
        """Upsert pre-computed uptime data into cached_uptime."""
        if not self._pool or not entries:
            return
        now = _utc_now()
        queries = []
        for e in entries:
            queries.append((
                "INSERT INTO cached_uptime "
                "(hostname, check_name, uptime_24h, uptime_7d, uptime_30d, "
                "total_checks_24h, total_checks_7d, total_checks_30d, updated_at) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9) "
                "ON CONFLICT (hostname, check_name) DO UPDATE SET "
                "uptime_24h = EXCLUDED.uptime_24h, uptime_7d = EXCLUDED.uptime_7d, "
                "uptime_30d = EXCLUDED.uptime_30d, "
                "total_checks_24h = EXCLUDED.total_checks_24h, "
                "total_checks_7d = EXCLUDED.total_checks_7d, "
                "total_checks_30d = EXCLUDED.total_checks_30d, "
                "updated_at = EXCLUDED.updated_at",
                (
                    e["hostname"], e["check_name"],
                    e.get("uptime_24h"), e.get("uptime_7d"), e.get("uptime_30d"),
                    e.get("total_checks_24h"), e.get("total_checks_7d"), e.get("total_checks_30d"),
                    now,
                ),
            ))
        await self._execute_many_in_transaction(queries)

    async def load_uptime_cache(self, hostname: str) -> list[dict]:
        """Load cached uptime entries for a hostname."""
        if not self._pool:
            return []
        return await self._fetch(
            "SELECT * FROM cached_uptime WHERE hostname = $1", hostname,
        )

    async def open_incident(
        self,
        customer_slug: str,
        hostname: str,
        check_name: str,
        check_type: str,
        started_at: datetime,
        previous_status: str,
        incident_status: str,
    ) -> int:
        """Open a new incident, return its id."""
        if not self._pool:
            return 0
        return await self._execute_returning_id(
            "INSERT INTO health_incidents "
            "(customer_slug, hostname, check_name, check_type, started_at, "
            "previous_status, incident_status) "
            "VALUES ($1, $2, $3, $4, $5, $6, $7) RETURNING id",
            customer_slug, hostname, check_name, check_type,
            started_at, previous_status, incident_status,
        )

    async def close_incident(self, incident_id: int, ended_at: datetime, duration_seconds: int) -> None:
        """Close an incident by setting ended_at and duration."""
        if not self._pool:
            return
        await self._execute(
            "UPDATE health_incidents SET ended_at = $1, duration_seconds = $2 WHERE id = $3",
            ended_at, duration_seconds, incident_id,
        )

    async def get_open_incidents(self, customer_slug: str) -> list[dict]:
        """Return all currently-open incidents for a customer."""
        if not self._pool:
            return []
        return await self._fetch(
            "SELECT * FROM health_incidents "
            "WHERE customer_slug = $1 AND ended_at IS NULL "
            "ORDER BY started_at DESC",
            customer_slug,
        )

    async def get_open_incident_for_check(self, hostname: str, check_name: str) -> dict | None:
        """Return the open incident for a specific check, if any."""
        if not self._pool:
            return None
        return await self._fetchrow(
            "SELECT * FROM health_incidents "
            "WHERE hostname = $1 AND check_name = $2 AND ended_at IS NULL "
            "ORDER BY started_at DESC LIMIT 1",
            hostname, check_name,
        )

    async def get_recent_incidents(self, hostname: str, limit: int = 10) -> list[dict]:
        """Return recent incidents (open and closed) for a hostname."""
        if not self._pool:
            return []
        return await self._fetch(
            "SELECT * FROM health_incidents "
            "WHERE hostname = $1 ORDER BY started_at DESC LIMIT $2",
            hostname, limit,
        )

    async def prune_health_history(self, max_days: int = 90) -> None:
        """Delete health history and closed incidents older than max_days."""
        if not self._pool:
            return
        cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
        queries = [
            ("DELETE FROM health_check_history WHERE checked_at < $1", (cutoff,)),
            ("DELETE FROM health_incidents WHERE ended_at IS NOT NULL AND ended_at < $1", (cutoff,)),
        ]
        await self._execute_many_in_transaction(queries)
