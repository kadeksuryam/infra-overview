from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.db._schema import _utc_now


class SessionMixin:
    async def revoke_session(self, token_hash: str) -> None:
        """Revoke a session token by storing its hash."""
        if not self._pool:
            return
        now = _utc_now()
        await self._execute(
            "INSERT INTO revoked_sessions (token_hash, revoked_at) VALUES ($1, $2) "
            "ON CONFLICT (token_hash) DO NOTHING",
            token_hash, now,
        )

    async def is_session_revoked(self, token_hash: str) -> bool:
        """Check if a session token has been revoked.

        Fails closed: returns True (revoked) when the database is unavailable.
        """
        if not self._pool:
            return True
        row = await self._fetchval(
            "SELECT 1 FROM revoked_sessions WHERE token_hash = $1", token_hash,
        )
        return row is not None

    async def prune_revoked_sessions(self, max_age_hours: int = 48) -> None:
        """Remove old revoked session entries (tokens already expired by TTL)."""
        if not self._pool:
            return
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=max_age_hours)).isoformat()
        await self._execute(
            "DELETE FROM revoked_sessions WHERE revoked_at < $1", cutoff,
        )
