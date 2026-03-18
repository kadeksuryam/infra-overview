from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

from app.db._schema import _utc_now
from app.models import OptimizationSuggestion, TrendResult, UtilizationSummary

logger = logging.getLogger(__name__)


class CacheMixin:
    async def store_utilization(self, utilization: dict[str, UtilizationSummary]) -> None:
        """Cache utilization summaries (upsert by hostname)."""
        if not self._pool:
            return
        now = _utc_now()
        queries = []
        for hostname, summary in utilization.items():
            if isinstance(summary, UtilizationSummary):
                queries.append((
                    "INSERT INTO cached_utilization (hostname, data, updated_at) VALUES ($1, $2, $3) "
                    "ON CONFLICT (hostname) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                    (hostname, summary.model_dump_json(), now),
                ))
        if queries:
            await self._execute_many_in_transaction(queries)

    async def load_utilization(self, hostname: str | None = None) -> dict[str, UtilizationSummary]:
        """Load cached utilization summaries."""
        if not self._pool:
            return {}
        if hostname:
            rows = await self._fetch(
                "SELECT hostname, data FROM cached_utilization WHERE hostname = $1", hostname,
            )
        else:
            rows = await self._fetch("SELECT hostname, data FROM cached_utilization")
        result = {}
        for row in rows:
            try:
                result[row["hostname"]] = UtilizationSummary.model_validate_json(row["data"])
            except (ValueError, ValidationError) as e:
                logger.warning("Failed to deserialize utilization for %s: %s", row["hostname"], e)
        return result

    async def store_optimizations(self, suggestions: list[OptimizationSuggestion]) -> None:
        """Cache optimization suggestions (replace all)."""
        if not self._pool:
            return
        now = _utc_now()
        queries: list[tuple[str, tuple]] = [("DELETE FROM cached_optimizations", ())]
        for s in suggestions:
            if isinstance(s, OptimizationSuggestion):
                queries.append((
                    "INSERT INTO cached_optimizations (server_hostname, data, updated_at) VALUES ($1, $2, $3) "
                    "ON CONFLICT (server_hostname) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                    (s.server_hostname, s.model_dump_json(), now),
                ))
        await self._execute_many_in_transaction(queries)

    async def load_optimizations(self, hostname: str | None = None) -> list[OptimizationSuggestion]:
        """Load cached optimization suggestions."""
        if not self._pool:
            return []
        if hostname:
            rows = await self._fetch(
                "SELECT data FROM cached_optimizations WHERE server_hostname = $1", hostname,
            )
        else:
            rows = await self._fetch("SELECT data FROM cached_optimizations")
        result = []
        for row in rows:
            try:
                result.append(OptimizationSuggestion.model_validate_json(row["data"]))
            except (ValueError, ValidationError) as e:
                logger.warning("Failed to deserialize optimization suggestion: %s", e)
        return result

    async def store_trends(self, trends: list[TrendResult]) -> None:
        """Cache trend results (upsert by hostname + metric)."""
        if not self._pool:
            return
        now = _utc_now()
        queries = []
        for t in trends:
            if isinstance(t, TrendResult):
                queries.append((
                    "INSERT INTO cached_trends (hostname, metric, data, updated_at) VALUES ($1, $2, $3, $4) "
                    "ON CONFLICT (hostname, metric) DO UPDATE SET data = EXCLUDED.data, updated_at = EXCLUDED.updated_at",
                    (t.hostname, t.metric, t.model_dump_json(), now),
                ))
        if queries:
            await self._execute_many_in_transaction(queries)

    async def load_trends(self, hostname: str | None = None) -> list[TrendResult]:
        """Load cached trend results."""
        if not self._pool:
            return []
        if hostname:
            rows = await self._fetch(
                "SELECT data FROM cached_trends WHERE hostname = $1", hostname,
            )
        else:
            rows = await self._fetch("SELECT data FROM cached_trends")
        result = []
        for row in rows:
            try:
                result.append(TrendResult.model_validate_json(row["data"]))
            except (ValueError, ValidationError) as e:
                logger.warning("Failed to deserialize trend result: %s", e)
        return result

    async def get_trends_updated_at(self, hostname: str | None = None) -> str | None:
        """Return the most recent updated_at from cached_trends."""
        if not self._pool:
            return None
        if hostname:
            return await self._fetchval(
                "SELECT MAX(updated_at) FROM cached_trends WHERE hostname = $1", hostname,
            )
        else:
            return await self._fetchval("SELECT MAX(updated_at) FROM cached_trends")

    async def prune_stale_cache(self, max_age_hours: int = 48) -> None:
        """Remove cached utilization, optimization, and trend data older than max_age_hours."""
        if not self._pool:
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).isoformat()
        queries = [
            ("DELETE FROM cached_utilization WHERE updated_at < $1", (cutoff,)),
            ("DELETE FROM cached_optimizations WHERE updated_at < $1", (cutoff,)),
            ("DELETE FROM cached_trends WHERE updated_at < $1", (cutoff,)),
        ]
        await self._execute_many_in_transaction(queries)
        await self.prune_revoked_sessions(max_age_hours)

    # --- Server cost overrides ---

    async def list_cost_overrides(self) -> list[dict]:
        if not self._pool:
            return []
        return await self._fetch("SELECT * FROM server_cost_overrides ORDER BY hostname")

    async def get_cost_override(self, hostname: str) -> dict | None:
        if not self._pool:
            return None
        return await self._fetchrow(
            "SELECT * FROM server_cost_overrides WHERE hostname = $1", hostname,
        )

    async def upsert_cost_override(self, hostname: str, cost_monthly_eur: float, note: str | None = None) -> None:
        if not self._pool:
            return
        now = _utc_now()
        await self._execute(
            "INSERT INTO server_cost_overrides (hostname, cost_monthly_eur, note, updated_at) "
            "VALUES ($1, $2, $3, $4) "
            "ON CONFLICT (hostname) DO UPDATE SET cost_monthly_eur = $2, note = $3, updated_at = $4",
            hostname, cost_monthly_eur, note, now,
        )

    async def delete_cost_override(self, hostname: str) -> None:
        if not self._pool:
            return
        await self._execute("DELETE FROM server_cost_overrides WHERE hostname = $1", hostname)

    async def load_cost_overrides_map(self) -> dict[str, float]:
        """Return {hostname: cost_monthly_eur} for all overrides."""
        if not self._pool:
            return {}
        rows = await self._fetch("SELECT hostname, cost_monthly_eur FROM server_cost_overrides")
        return {r["hostname"]: r["cost_monthly_eur"] for r in rows}

    async def cleanup_cache_ttl(self, ttl_days: int = 7) -> None:
        """Delete cached metrics, optimizations, and trends older than ttl_days."""
        if not self._pool:
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(days=ttl_days)).isoformat()
        queries = [
            ("DELETE FROM cached_utilization WHERE updated_at < $1", (cutoff,)),
            ("DELETE FROM cached_optimizations WHERE updated_at < $1", (cutoff,)),
            ("DELETE FROM cached_trends WHERE updated_at < $1", (cutoff,)),
        ]
        await self._execute_many_in_transaction(queries)
        logger.info("Cache TTL cleanup: removed entries older than %d days", ttl_days)
