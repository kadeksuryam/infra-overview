from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from cryptography.fernet import InvalidToken

from app.db._schema import _utc_now

if TYPE_CHECKING:
    from app.crypto import Crypto

logger = logging.getLogger(__name__)

_SENTINEL = object()

_ALLOWED_UPDATE_FIELDS = frozenset({"name", "credentials", "customer_slug", "updated_at"})


class ProviderMixin:
    _SENTINEL = _SENTINEL
    _ALLOWED_UPDATE_FIELDS = _ALLOWED_UPDATE_FIELDS

    async def list_admin_providers(self) -> list[dict]:
        if not self._pool and not self._db:
            return []
        return await self._fetch(
            "SELECT id, type, name, customer_slug, enabled, last_sync_status, last_sync_error, "
            "last_sync_at, server_count, created_at, updated_at "
            "FROM admin_providers ORDER BY name"
        )

    async def get_admin_provider(self, provider_id: int) -> dict | None:
        if not self._pool and not self._db:
            return None
        return await self._fetchrow(
            "SELECT * FROM admin_providers WHERE id = $1", provider_id,
        )

    async def create_admin_provider(self, ptype: str, name: str, encrypted_creds: str,
                                     customer_slug: str | None = None) -> int:
        if not self._pool and not self._db:
            return 0
        now = _utc_now()
        return await self._execute_returning_id(
            "INSERT INTO admin_providers (type, name, customer_slug, credentials, created_at, updated_at) "
            "VALUES ($1, $2, $3, $4, $5, $6) RETURNING id",
            ptype, name, customer_slug, encrypted_creds, now, now,
        )

    async def update_admin_provider(self, provider_id: int, name: str | None = None,
                                     encrypted_creds: str | None = None,
                                     customer_slug: str | None = _SENTINEL) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        field_map: dict[str, object] = {"updated_at": now}
        if name is not None:
            field_map["name"] = name
        if encrypted_creds is not None:
            field_map["credentials"] = encrypted_creds
        if customer_slug is not _SENTINEL:
            field_map["customer_slug"] = customer_slug
        # Only allow whitelisted column names to prevent SQL injection
        for key in field_map:
            if key not in _ALLOWED_UPDATE_FIELDS:
                raise ValueError(f"Invalid field name: {key}")
        keys = list(field_map.keys())
        vals = list(field_map.values())
        set_clause = ", ".join(f"{k} = ${i+1}" for i, k in enumerate(keys))
        vals.append(provider_id)
        await self._execute(
            f"UPDATE admin_providers SET {set_clause} WHERE id = ${len(vals)}",
            *vals,
        )

    async def delete_admin_provider(self, provider_id: int) -> None:
        if not self._pool and not self._db:
            return
        await self._execute("DELETE FROM admin_providers WHERE id = $1", provider_id)

    async def update_admin_provider_sync(self, name: str, server_count: int,
                                          status: str, error: str | None = None) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        await self._execute(
            "UPDATE admin_providers SET server_count = $1, last_sync_status = $2, "
            "last_sync_error = $3, last_sync_at = $4 WHERE name = $5",
            server_count, status, error, now, name,
        )

    async def load_admin_provider_configs(self, crypto: Crypto) -> list:
        from app.config import ProviderConfig
        if not self._pool and not self._db:
            return []
        rows = await self._fetch(
            "SELECT type, name, customer_slug, credentials FROM admin_providers WHERE enabled = TRUE"
        )
        configs = []
        for row in rows:
            try:
                creds = json.loads(crypto.decrypt(row["credentials"]))
                configs.append(ProviderConfig(type=row["type"], name=row["name"], extras=creds))
            except (json.JSONDecodeError, ValueError, TypeError, InvalidToken) as e:
                logger.warning("Failed to decrypt credentials for provider %s: %s", row["name"], type(e).__name__)
        return configs

    async def get_admin_provider_customer_map(self) -> dict[str, str]:
        """Return {provider_name: customer_slug} for providers with a customer set."""
        if not self._pool and not self._db:
            return {}
        rows = await self._fetch(
            "SELECT name, customer_slug FROM admin_providers WHERE customer_slug IS NOT NULL AND customer_slug != ''"
        )
        return {row["name"]: row["customer_slug"] for row in rows}
