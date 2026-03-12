from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from app.db._schema import _utc_now

if TYPE_CHECKING:
    from app.config import ConnectorsConfig

logger = logging.getLogger(__name__)

# All connector-related columns on admin_customers
_CONNECTOR_COLS = (
    "prometheus_url", "prometheus_token",
    "node_exporter_port", "cadvisor_port",
    "grafana_url", "grafana_dashboard_uid",
    "uptime_kuma_url", "uptime_kuma_api_key",
    "healthcheck_endpoints", "healthcheck_timeout",
)


class AdminCustomerMixin:
    async def list_admin_customers(self) -> list[dict]:
        if not self._pool and not self._db:
            return []
        return await self._fetch("SELECT * FROM admin_customers ORDER BY name")

    async def get_admin_customer(self, customer_id: int) -> dict | None:
        if not self._pool and not self._db:
            return None
        return await self._fetchrow(
            "SELECT * FROM admin_customers WHERE id = $1", customer_id,
        )

    async def create_admin_customer(self, name: str, slug: str, **kwargs) -> int:
        if not self._pool and not self._db:
            return 0
        now = _utc_now()
        cols = ["name", "slug", "created_at", "updated_at"]
        vals: list = [name, slug, now, now]
        for col in _CONNECTOR_COLS:
            if col in kwargs:
                cols.append(col)
                vals.append(kwargs[col])
        placeholders = ", ".join(f"${i+1}" for i in range(len(cols)))
        col_names = ", ".join(cols)
        return await self._execute_returning_id(
            f"INSERT INTO admin_customers ({col_names}) VALUES ({placeholders}) RETURNING id",
            *vals,
        )

    async def update_admin_customer(self, customer_id: int, name: str, slug: str, **kwargs) -> None:
        if not self._pool and not self._db:
            return
        now = _utc_now()
        sets = ["name = $1", "slug = $2", "updated_at = $3"]
        vals: list = [name, slug, now]
        idx = 4
        for col in _CONNECTOR_COLS:
            if col in kwargs:
                sets.append(f"{col} = ${idx}")
                vals.append(kwargs[col])
                idx += 1
        vals.append(customer_id)
        await self._execute(
            f"UPDATE admin_customers SET {', '.join(sets)} WHERE id = ${idx}",
            *vals,
        )

    async def delete_admin_customer(self, customer_id: int) -> None:
        if not self._pool and not self._db:
            return
        await self._execute("DELETE FROM admin_customers WHERE id = $1", customer_id)

    async def load_customer_connectors_map(self, crypto) -> dict[str, ConnectorsConfig]:
        """Return {customer_slug: ConnectorsConfig} built from per-customer DB columns."""
        from app.config import (
            ConnectorsConfig, GrafanaConfig, HealthcheckConfig,
            HealthcheckEndpoint, NodeMetricsConfig, PrometheusConfig,
            UptimeKumaConfig,
        )

        if not self._pool and not self._db:
            return {}
        rows = await self._fetch("SELECT * FROM admin_customers")
        result: dict[str, ConnectorsConfig] = {}
        for row in rows:
            slug = row["slug"]

            # Prometheus
            prom_url = row.get("prometheus_url")
            prom_token = row.get("prometheus_token")
            if prom_token:
                try:
                    prom_token = crypto.decrypt(prom_token)
                except Exception:
                    pass
            prom = PrometheusConfig(
                enabled=bool(prom_url),
                url=prom_url,
                token=prom_token,
            )

            # Node metrics
            node = NodeMetricsConfig(
                enabled=True,
                node_exporter_port=row.get("node_exporter_port") or 9100,
                cadvisor_port=row.get("cadvisor_port") or 8080,
            )

            # Grafana
            grafana = GrafanaConfig(
                url=row.get("grafana_url"),
                dashboard_uid=row.get("grafana_dashboard_uid") or "node-exporter",
            )

            # Uptime Kuma
            uk_url = row.get("uptime_kuma_url")
            uk_key = row.get("uptime_kuma_api_key")
            if uk_key:
                try:
                    uk_key = crypto.decrypt(uk_key)
                except Exception:
                    pass
            uptime_kuma = UptimeKumaConfig(
                enabled=bool(uk_url),
                url=uk_url,
                api_key=uk_key,
            )

            # Healthchecks
            hc_endpoints_raw = row.get("healthcheck_endpoints")
            hc_endpoints: list[HealthcheckEndpoint] = []
            if hc_endpoints_raw:
                try:
                    decrypted = hc_endpoints_raw
                    try:
                        decrypted = crypto.decrypt(hc_endpoints_raw)
                    except Exception:
                        pass
                    for ep in json.loads(decrypted):
                        hc_endpoints.append(HealthcheckEndpoint(
                            hostname=ep["hostname"], url=ep["url"],
                            expected_status=ep.get("expected_status", 200),
                        ))
                except (json.JSONDecodeError, KeyError, TypeError):
                    logger.warning("Failed to parse healthcheck endpoints for %s", slug)
            healthchecks = HealthcheckConfig(
                enabled=bool(hc_endpoints),
                timeout_seconds=row.get("healthcheck_timeout") or 5,
                endpoints=hc_endpoints,
            )

            result[slug] = ConnectorsConfig(
                prometheus=prom,
                node_metrics=node,
                grafana=grafana,
                uptime_kuma=uptime_kuma,
                healthchecks=healthchecks,
            )
        return result
