from __future__ import annotations

import json

from app.db._schema import _utc_now


class CollectionRunsMixin:
    async def log_collection_run(self, status: str = "running") -> int:
        if not self._pool and not self._db:
            return 0
        now = _utc_now()
        return await self._execute_returning_id(
            "INSERT INTO collection_runs (started_at, status) VALUES ($1, $2) RETURNING id",
            now, status,
        )

    async def finish_collection_run(self, run_id: int, status: str, errors: list[str] | None = None) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        await self._execute(
            "UPDATE collection_runs SET finished_at = $1, status = $2, errors = $3 WHERE id = $4",
            now, status, json.dumps(errors) if errors else None, run_id,
        )

    async def prune_collection_runs(self, keep: int = 100) -> None:
        if not self._pool and not self._db:
            return
        await self._execute(
            "DELETE FROM collection_runs WHERE id NOT IN "
            "(SELECT id FROM collection_runs ORDER BY id DESC LIMIT $1)",
            keep,
        )
