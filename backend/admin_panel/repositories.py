"""Admin-panel repositories — port of `app/db/_admin_*` and `_providers`,
`_static_hosts`, `_external_services`, `_catalog`, `_cache` (cost overrides).

Each function is a thin wrapper over the Django ORM with crypto applied at
the boundary so callers (DRF serializers, scheduler) get plaintext or
encrypted blobs without leaking either across the rest of the codebase.
"""
from __future__ import annotations

import json
import logging
import os

from cryptography.fernet import InvalidToken

from admin_panel.models import (
    AdminCustomer,
    AdminExternalService,
    AdminProvider,
    AdminStaticHost,
    AppSetting,
    ServerCostOverride,
    ServerTypeCatalog,
)
from core.app_config import (
    ConnectorsConfig,
    GrafanaConfig,
    HealthcheckConfig,
    PrometheusConfig,
    ProviderConfig,
    UptimeKumaConfig,
)
from core.crypto import Crypto
from core.dtos import ServerTypeInfo

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Admin customers
# ---------------------------------------------------------------------------

_CONNECTOR_FIELDS = (
    "prometheus_url",
    "prometheus_token",
    "grafana_url",
    "grafana_dashboard_uid",
    "uptime_kuma_url",
    "uptime_kuma_api_key",
    "healthcheck_endpoints",
    "healthcheck_timeout",
)


def list_admin_customers() -> list[dict]:
    return list(AdminCustomer.objects.order_by("name").values())


def get_admin_customer(customer_id: int) -> dict | None:
    return AdminCustomer.objects.filter(pk=customer_id).values().first()


def create_admin_customer(name: str, slug: str, **kwargs) -> int:
    fields = {k: v for k, v in kwargs.items() if k in _CONNECTOR_FIELDS}
    obj = AdminCustomer.objects.create(name=name, slug=slug, **fields)
    return obj.id


def update_admin_customer(customer_id: int, name: str, slug: str, **kwargs) -> None:
    fields = {k: v for k, v in kwargs.items() if k in _CONNECTOR_FIELDS}
    AdminCustomer.objects.filter(pk=customer_id).update(name=name, slug=slug, **fields)


def delete_admin_customer(customer_id: int) -> None:
    AdminCustomer.objects.filter(pk=customer_id).delete()


def load_customer_connectors_map(crypto: Crypto) -> dict[str, ConnectorsConfig]:
    """Return {customer_slug: ConnectorsConfig} from per-customer DB columns."""
    result: dict[str, ConnectorsConfig] = {}
    for row in AdminCustomer.objects.all():
        prom_token = row.prometheus_token
        if prom_token:
            try:
                prom_token = crypto.decrypt(prom_token)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Failed to decrypt Prometheus token for %s — ignoring stored token",
                    row.slug,
                )
                prom_token = None

        prom = PrometheusConfig(
            enabled=bool(row.prometheus_url),
            url=row.prometheus_url,
            token=prom_token,
        )
        grafana = GrafanaConfig(
            url=row.grafana_url,
            dashboard_uid=row.grafana_dashboard_uid or "node-exporter",
        )

        uk_key = row.uptime_kuma_api_key
        if uk_key:
            try:
                uk_key = crypto.decrypt(uk_key)
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Failed to decrypt Uptime Kuma API key for %s — ignoring stored key",
                    row.slug,
                )
                uk_key = None

        uptime_kuma = UptimeKumaConfig(
            enabled=bool(row.uptime_kuma_url),
            url=row.uptime_kuma_url,
            api_key=uk_key,
        )

        # Healthcheck endpoints are now wired through blackbox_exporter via the
        # probe-targets endpoint, not directly polled here. The DB column is
        # still encrypted JSON; the probe_targets view decrypts it on demand.
        healthchecks = HealthcheckConfig()

        result[row.slug] = ConnectorsConfig(
            prometheus=prom,
            grafana=grafana,
            uptime_kuma=uptime_kuma,
            healthchecks=healthchecks,
        )
    return result


def list_admin_customers_with_decrypted_endpoints(crypto: Crypto) -> list[dict]:
    """Used by the probe-targets endpoint — returns rows with the
    healthcheck_endpoints column decrypted (or the raw value if it's not
    encrypted, matching the legacy fall-through)."""
    rows: list[dict] = []
    for row in AdminCustomer.objects.all():
        rows.append(
            {
                "id": row.id,
                "slug": row.slug,
                "name": row.name,
                "healthcheck_endpoints": _maybe_decrypt(crypto, row.healthcheck_endpoints),
            }
        )
    return rows


def _maybe_decrypt(crypto: Crypto, value: str | None) -> str | None:
    if not value:
        return value
    try:
        return crypto.decrypt(value)
    except Exception:  # noqa: BLE001
        return value  # legacy behaviour: pass-through if not actually encrypted


# ---------------------------------------------------------------------------
# Admin providers
# ---------------------------------------------------------------------------


def list_admin_providers() -> list[dict]:
    return list(
        AdminProvider.objects.order_by("name").values(
            "id",
            "type",
            "name",
            "customer_slug",
            "enabled",
            "last_sync_status",
            "last_sync_error",
            "last_sync_at",
            "server_count",
            "created_at",
            "updated_at",
        )
    )


def get_admin_provider(provider_id: int) -> dict | None:
    return AdminProvider.objects.filter(pk=provider_id).values().first()


def create_admin_provider(
    ptype: str, name: str, encrypted_creds: str, customer_slug: str | None = None
) -> int:
    obj = AdminProvider.objects.create(
        type=ptype,
        name=name,
        customer_slug=customer_slug,
        credentials=encrypted_creds,
    )
    return obj.id


def update_admin_provider(
    provider_id: int,
    name: str | None = None,
    encrypted_creds: str | None = None,
    customer_slug: str | None = ...,  # type: ignore[assignment]
) -> None:
    fields: dict = {}
    if name is not None:
        fields["name"] = name
    if encrypted_creds is not None:
        fields["credentials"] = encrypted_creds
    if customer_slug is not ...:
        fields["customer_slug"] = customer_slug
    if fields:
        AdminProvider.objects.filter(pk=provider_id).update(**fields)


def delete_admin_provider(provider_id: int) -> None:
    AdminProvider.objects.filter(pk=provider_id).delete()


def update_admin_provider_sync(
    name: str, server_count: int, status: str, error: str | None = None
) -> None:
    from django.utils import timezone

    AdminProvider.objects.filter(name=name).update(
        server_count=server_count,
        last_sync_status=status,
        last_sync_error=error,
        last_sync_at=timezone.now(),
    )


def load_admin_provider_configs(crypto: Crypto) -> list[ProviderConfig]:
    configs: list[ProviderConfig] = []
    for row in AdminProvider.objects.filter(enabled=True).only(
        "type", "name", "customer_slug", "credentials"
    ):
        try:
            creds = json.loads(crypto.decrypt(row.credentials))
            configs.append(ProviderConfig(type=row.type, name=row.name, extras=creds))
        except (json.JSONDecodeError, ValueError, TypeError, InvalidToken) as e:
            logger.warning(
                "Failed to decrypt credentials for provider %s: %s",
                row.name,
                type(e).__name__,
            )
    return configs


def get_admin_provider_customer_map() -> dict[str, str]:
    return {
        row.name: row.customer_slug
        for row in AdminProvider.objects.exclude(customer_slug__isnull=True).exclude(
            customer_slug=""
        )
    }


# ---------------------------------------------------------------------------
# Static hosts
# ---------------------------------------------------------------------------


def list_admin_static_hosts() -> list[dict]:
    return list(AdminStaticHost.objects.order_by("hostname").values())


def get_admin_static_host(host_id: int) -> dict | None:
    return AdminStaticHost.objects.filter(pk=host_id).values().first()


def create_admin_static_host(**fields) -> int:
    return AdminStaticHost.objects.create(**fields).id


def update_admin_static_host(host_id: int, **fields) -> None:
    AdminStaticHost.objects.filter(pk=host_id).update(**fields)


def delete_admin_static_host(host_id: int) -> None:
    AdminStaticHost.objects.filter(pk=host_id).delete()


# ---------------------------------------------------------------------------
# External services
# ---------------------------------------------------------------------------


def list_admin_external_services() -> list[dict]:
    return list(AdminExternalService.objects.order_by("name").values())


def get_admin_external_service(service_id: int) -> dict | None:
    return AdminExternalService.objects.filter(pk=service_id).values().first()


def create_admin_external_service(**fields) -> int:
    return AdminExternalService.objects.create(**fields).id


def update_admin_external_service(service_id: int, **fields) -> None:
    AdminExternalService.objects.filter(pk=service_id).update(**fields)


def delete_admin_external_service(service_id: int) -> None:
    AdminExternalService.objects.filter(pk=service_id).delete()


# ---------------------------------------------------------------------------
# Cost overrides (mutations + lookup helpers)
# ---------------------------------------------------------------------------


def list_cost_overrides() -> list[dict]:
    return list(ServerCostOverride.objects.order_by("hostname").values())


def get_cost_override(hostname: str) -> dict | None:
    return ServerCostOverride.objects.filter(hostname=hostname).values().first()


def upsert_cost_override(hostname: str, cost_monthly_eur: float, note: str | None = None) -> None:
    ServerCostOverride.objects.update_or_create(
        hostname=hostname,
        defaults={"cost_monthly_eur": cost_monthly_eur, "note": note},
    )


def delete_cost_override(hostname: str) -> None:
    ServerCostOverride.objects.filter(hostname=hostname).delete()


# ---------------------------------------------------------------------------
# Server type catalog (read-only — written by the scheduler)
# ---------------------------------------------------------------------------


def list_server_types(provider: str | None = None) -> list[ServerTypeInfo]:
    qs = ServerTypeCatalog.objects.all()
    if provider:
        qs = qs.filter(provider=provider)
    return [
        ServerTypeInfo(
            name=row.name,
            provider=row.provider,
            cpu_cores=row.cpu_cores,
            ram_gb=row.ram_gb,
            disk_gb=row.disk_gb,
            cpu_type=row.cpu_type,
            cost_monthly=row.cost_monthly,
            cost_currency=row.cost_currency,
            location=row.location,
        )
        for row in qs.order_by("provider", "cost_monthly", "name")
    ]


def upsert_server_type(info: ServerTypeInfo) -> None:
    ServerTypeCatalog.objects.update_or_create(
        name=info.name,
        provider=info.provider,
        defaults={
            "cpu_cores": info.cpu_cores,
            "ram_gb": info.ram_gb,
            "disk_gb": info.disk_gb,
            "cpu_type": info.cpu_type,
            "cost_monthly": info.cost_monthly,
            "cost_currency": info.cost_currency,
            "location": info.location,
        },
    )


# ---------------------------------------------------------------------------
# App settings (key-value store)
# ---------------------------------------------------------------------------

# Optimization threshold defaults (env var → hardcoded fallback)
OPTIMIZATION_DEFAULTS: dict[str, str] = {
    "opt_cpu_under": os.environ.get("OPT_CPU_UNDER", "20"),
    "opt_ram_under": os.environ.get("OPT_RAM_UNDER", "50"),
    "opt_cpu_over": os.environ.get("OPT_CPU_OVER", "80"),
    "opt_ram_over": os.environ.get("OPT_RAM_OVER", "85"),
    "opt_headroom": os.environ.get("OPT_HEADROOM", "1.5"),
    "opt_disk_waste_threshold": os.environ.get("OPT_DISK_WASTE_THRESHOLD", "30"),
    "opt_disk_waste_min_gb": os.environ.get("OPT_DISK_WASTE_MIN_GB", "50"),
}


def get_all_settings() -> dict[str, str]:
    """Return all settings, overlaying DB values on top of defaults."""
    result = dict(OPTIMIZATION_DEFAULTS)
    for row in AppSetting.objects.all():
        result[row.key] = row.value
    return result


def get_setting(key: str) -> str | None:
    try:
        return AppSetting.objects.get(key=key).value
    except AppSetting.DoesNotExist:
        return OPTIMIZATION_DEFAULTS.get(key)


def save_settings(data: dict[str, str]) -> None:
    for key, value in data.items():
        AppSetting.objects.update_or_create(key=key, defaults={"value": str(value)})
