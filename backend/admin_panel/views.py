"""Admin DRF views — return JSON for the React settings UI.

The legacy `app/admin/*.py` returned HTMX HTML partials. The React port
talks JSON: every endpoint here lists/creates/updates/deletes one entity
type from `admin_panel.repositories` and returns a JSON envelope.

Validation reuses `admin_panel.validation` (a port of `app/admin/validation.py`).
Encryption happens at this boundary — secrets are encrypted before being
passed to the repository so the ORM stays dumb.
"""
from __future__ import annotations

import json
import logging

from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.request import Request
from rest_framework.response import Response

from admin_panel import repositories as repo
from admin_panel.validation import (
    KNOWN_PROVIDER_TYPES,
    validate_customer,
    validate_external_service,
    validate_probe_endpoints,
    validate_provider,
    validate_static_host,
)
from core.crypto import get_crypto
from core.throttling import AdminRateThrottle

logger = logging.getLogger(__name__)

# Every admin view in this module is decorated with
#   @api_view([...])
#   @throttle_classes([AdminRateThrottle])
# so admin endpoints honour ADMIN_RATE_LIMIT (default 30/min) instead of
# the global ApiRateThrottle (default 60/min).


def _err(errors: list[str], status_code: int = 400) -> Response:
    return Response({"errors": errors}, status=status_code)


def _trigger_background_sync() -> None:
    """Fire-and-forget a full collection cycle. Mirrors the legacy
    `app/admin/helpers.py:_trigger_background_sync` — every admin mutation
    invalidates the customer cache and kicks the scheduler so the dashboard
    reflects the change without waiting for the next 5-minute tick."""
    try:
        from inventory.views import invalidate_customer_cache
        from scheduler.runners.cycle import run_cycle_async

        invalidate_customer_cache()
        run_cycle_async()
    except Exception:  # noqa: BLE001 — never fail an admin write because of bg sync
        logger.warning("Background sync trigger failed", exc_info=True)


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@throttle_classes([AdminRateThrottle])
def customer_list_or_create(request: Request) -> Response:
    if request.method == "GET":
        return Response({"items": repo.list_admin_customers()})

    crypto = get_crypto()
    data = request.data or {}
    name = (data.get("name") or "").strip()
    slug = (data.get("slug") or "").strip()
    errors = validate_customer(name, slug)
    if errors:
        return _err(errors)

    fields: dict = {
        "prometheus_url": data.get("prometheus_url") or None,
        "grafana_url": data.get("grafana_url") or None,
        "grafana_dashboard_uid": data.get("grafana_dashboard_uid") or "node-exporter",
        "uptime_kuma_url": data.get("uptime_kuma_url") or None,
        "healthcheck_timeout": int(data.get("healthcheck_timeout") or 5),
    }

    if data.get("prometheus_token"):
        fields["prometheus_token"] = crypto.encrypt(data["prometheus_token"])
    if data.get("uptime_kuma_api_key"):
        fields["uptime_kuma_api_key"] = crypto.encrypt(data["uptime_kuma_api_key"])

    endpoints = data.get("healthcheck_endpoints") or []
    if endpoints:
        ep_errors = validate_probe_endpoints(endpoints)
        if ep_errors:
            return _err(ep_errors)
        fields["healthcheck_endpoints"] = crypto.encrypt(json.dumps(endpoints))

    cid = repo.create_admin_customer(name=name, slug=slug, **fields)
    _trigger_background_sync()
    return Response({"id": cid}, status=status.HTTP_201_CREATED)


@api_view(["GET", "PUT", "DELETE"])
@throttle_classes([AdminRateThrottle])
def customer_detail(request: Request, customer_id: int) -> Response:
    row = repo.get_admin_customer(customer_id)
    if row is None:
        return Response({"detail": "Not found"}, status=404)

    if request.method == "GET":
        return Response(row)

    if request.method == "DELETE":
        repo.delete_admin_customer(customer_id)
        _trigger_background_sync()
        return Response(status=204)

    # PUT
    crypto = get_crypto()
    data = request.data or {}
    name = (data.get("name") or row["name"]).strip()
    slug = (data.get("slug") or row["slug"]).strip()
    errors = validate_customer(name, slug)
    if errors:
        return _err(errors)

    fields: dict = {}
    for key in (
        "prometheus_url",
        "grafana_url",
        "grafana_dashboard_uid",
        "uptime_kuma_url",
    ):
        if key in data:
            fields[key] = data[key] or None
    if "healthcheck_timeout" in data:
        fields["healthcheck_timeout"] = int(data["healthcheck_timeout"] or 5)
    if data.get("prometheus_token"):
        fields["prometheus_token"] = crypto.encrypt(data["prometheus_token"])
    if data.get("uptime_kuma_api_key"):
        fields["uptime_kuma_api_key"] = crypto.encrypt(data["uptime_kuma_api_key"])
    if "healthcheck_endpoints" in data:
        endpoints = data["healthcheck_endpoints"] or []
        ep_errors = validate_probe_endpoints(endpoints)
        if ep_errors:
            return _err(ep_errors)
        fields["healthcheck_endpoints"] = (
            crypto.encrypt(json.dumps(endpoints)) if endpoints else None
        )

    repo.update_admin_customer(customer_id, name=name, slug=slug, **fields)
    _trigger_background_sync()
    return Response(repo.get_admin_customer(customer_id))


# ---------------------------------------------------------------------------
# Providers
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@throttle_classes([AdminRateThrottle])
def provider_list_or_create(request: Request) -> Response:
    if request.method == "GET":
        return Response({"items": repo.list_admin_providers()})

    crypto = get_crypto()
    data = request.data or {}
    ptype = (data.get("type") or "").strip()
    name = (data.get("name") or "").strip()
    creds = data.get("credentials") or {}
    customer_slug = data.get("customer_slug") or None

    errors = validate_provider(ptype, name, creds)
    if errors:
        return _err(errors)

    encrypted = crypto.encrypt(json.dumps(creds))
    pid = repo.create_admin_provider(
        ptype=ptype,
        name=name,
        encrypted_creds=encrypted,
        customer_slug=customer_slug,
    )
    _trigger_background_sync()
    return Response({"id": pid}, status=status.HTTP_201_CREATED)


@api_view(["GET", "PUT", "DELETE"])
@throttle_classes([AdminRateThrottle])
def provider_detail(request: Request, provider_id: int) -> Response:
    row = repo.get_admin_provider(provider_id)
    if row is None:
        return Response({"detail": "Not found"}, status=404)

    if request.method == "GET":
        # Strip raw credentials blob from the response
        out = {k: v for k, v in row.items() if k != "credentials"}
        return Response(out)

    if request.method == "DELETE":
        repo.delete_admin_provider(provider_id)
        _trigger_background_sync()
        return Response(status=204)

    # PUT
    crypto = get_crypto()
    data = request.data or {}
    name = (data.get("name") or row["name"]).strip()
    creds = data.get("credentials")
    customer_slug = data.get("customer_slug", row.get("customer_slug"))

    # Validate without re-checking creds if they weren't sent
    errors = validate_provider(row["type"], name, creds or {}, skip_creds=creds is None)
    if errors:
        return _err(errors)

    encrypted = crypto.encrypt(json.dumps(creds)) if creds is not None else None
    repo.update_admin_provider(
        provider_id,
        name=name,
        encrypted_creds=encrypted,
        customer_slug=customer_slug,
    )
    _trigger_background_sync()
    return Response({"id": provider_id})


@api_view(["POST"])
@throttle_classes([AdminRateThrottle])
def provider_test(request: Request) -> Response:
    """Smoke-test the credentials for a provider type without persisting."""
    data = request.data or {}
    ptype = (data.get("type") or "").strip()
    creds = data.get("credentials") or {}
    if ptype not in KNOWN_PROVIDER_TYPES:
        return Response({"ok": False, "error": f"Unknown type: {ptype}"}, status=400)

    from providers import create_provider
    from core.app_config import ProviderConfig

    cls_map = {
        "hetzner_cloud": "providers.hetzner_cloud.HetznerCloudProvider",
        "hetzner_robot": "providers.hetzner_robot.HetznerRobotProvider",
        "cloudflare": "providers.cloudflare.CloudflareProvider",
    }
    # Each provider has a static `test_connection(credentials)` method
    import importlib

    module_name, attr = cls_map[ptype].rsplit(".", 1)
    cls = getattr(importlib.import_module(module_name), attr)
    return Response(cls.test_connection(creds))


@api_view(["POST"])
@throttle_classes([AdminRateThrottle])
def provider_sync(request: Request) -> Response:
    """Trigger a full scheduler cycle in the background."""
    from inventory.views import invalidate_customer_cache
    from scheduler.runners.cycle import run_cycle_async

    invalidate_customer_cache()
    run_cycle_async()
    return Response({"status": "sync triggered"})


# ---------------------------------------------------------------------------
# Static hosts
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@throttle_classes([AdminRateThrottle])
def static_host_list_or_create(request: Request) -> Response:
    if request.method == "GET":
        return Response({"items": repo.list_admin_static_hosts()})
    data = request.data or {}
    errors = validate_static_host(
        hostname=data.get("hostname", ""),
        project=data.get("project", ""),
        environment=data.get("environment", ""),
        provider=data.get("provider", ""),
        ip=data.get("ip"),
        cost=data.get("cost_monthly"),
    )
    if errors:
        return _err(errors)
    hid = repo.create_admin_static_host(
        hostname=data["hostname"],
        customer_slug=data.get("customer_slug"),
        project=data["project"],
        environment=data["environment"],
        provider=data["provider"],
        ip=data.get("ip"),
        cost_monthly=data.get("cost_monthly"),
    )
    _trigger_background_sync()
    return Response({"id": hid}, status=201)


@api_view(["GET", "PUT", "DELETE"])
@throttle_classes([AdminRateThrottle])
def static_host_detail(request: Request, host_id: int) -> Response:
    row = repo.get_admin_static_host(host_id)
    if row is None:
        return Response({"detail": "Not found"}, status=404)

    if request.method == "GET":
        return Response(row)
    if request.method == "DELETE":
        repo.delete_admin_static_host(host_id)
        _trigger_background_sync()
        return Response(status=204)

    data = request.data or {}
    errors = validate_static_host(
        hostname=data.get("hostname", row["hostname"]),
        project=data.get("project", row["project"]),
        environment=data.get("environment", row["environment"]),
        provider=data.get("provider", row["provider"]),
        ip=data.get("ip", row.get("ip")),
        cost=data.get("cost_monthly", row.get("cost_monthly")),
    )
    if errors:
        return _err(errors)
    fields = {k: v for k, v in data.items() if k in {
        "hostname",
        "customer_slug",
        "project",
        "environment",
        "provider",
        "ip",
        "cost_monthly",
    }}
    repo.update_admin_static_host(host_id, **fields)
    _trigger_background_sync()
    return Response(repo.get_admin_static_host(host_id))


# ---------------------------------------------------------------------------
# External services
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@throttle_classes([AdminRateThrottle])
def external_service_list_or_create(request: Request) -> Response:
    if request.method == "GET":
        return Response({"items": repo.list_admin_external_services()})
    data = request.data or {}
    errors = validate_external_service(
        project=data.get("project", ""),
        platform=data.get("platform", ""),
        name=data.get("name", ""),
        url=data.get("url"),
        cost=data.get("cost_monthly_eur"),
    )
    if errors:
        return _err(errors)
    sid = repo.create_admin_external_service(
        customer_slug=data.get("customer_slug"),
        project=data["project"],
        platform=data["platform"],
        name=data["name"],
        description=data.get("description"),
        url=data.get("url"),
        cost_monthly_eur=data.get("cost_monthly_eur"),
    )
    _trigger_background_sync()
    return Response({"id": sid}, status=201)


@api_view(["GET", "PUT", "DELETE"])
@throttle_classes([AdminRateThrottle])
def external_service_detail(request: Request, service_id: int) -> Response:
    row = repo.get_admin_external_service(service_id)
    if row is None:
        return Response({"detail": "Not found"}, status=404)

    if request.method == "GET":
        return Response(row)
    if request.method == "DELETE":
        repo.delete_admin_external_service(service_id)
        _trigger_background_sync()
        return Response(status=204)

    data = request.data or {}
    errors = validate_external_service(
        project=data.get("project", row["project"]),
        platform=data.get("platform", row["platform"]),
        name=data.get("name", row["name"]),
        url=data.get("url", row.get("url")),
        cost=data.get("cost_monthly_eur", row.get("cost_monthly_eur")),
    )
    if errors:
        return _err(errors)
    fields = {k: v for k, v in data.items() if k in {
        "customer_slug",
        "project",
        "platform",
        "name",
        "description",
        "url",
        "cost_monthly_eur",
    }}
    repo.update_admin_external_service(service_id, **fields)
    _trigger_background_sync()
    return Response(repo.get_admin_external_service(service_id))


# ---------------------------------------------------------------------------
# Cost overrides (keyed by hostname, not id)
# ---------------------------------------------------------------------------


@api_view(["GET", "POST"])
@throttle_classes([AdminRateThrottle])
def cost_override_list_or_create(request: Request) -> Response:
    if request.method == "GET":
        return Response({"items": repo.list_cost_overrides()})
    data = request.data or {}
    hostname = (data.get("hostname") or "").strip()
    if not hostname:
        return _err(["Hostname is required"])
    try:
        cost = float(data.get("cost_monthly_eur", 0))
    except (TypeError, ValueError):
        return _err(["cost_monthly_eur must be a number"])
    if cost < 0:
        return _err(["cost_monthly_eur must be >= 0"])
    repo.upsert_cost_override(hostname, cost, data.get("note"))
    _trigger_background_sync()
    return Response({"hostname": hostname}, status=201)


@api_view(["GET", "PUT", "DELETE"])
@throttle_classes([AdminRateThrottle])
def cost_override_detail(request: Request, hostname: str) -> Response:
    row = repo.get_cost_override(hostname)
    if row is None and request.method != "PUT":
        return Response({"detail": "Not found"}, status=404)

    if request.method == "GET":
        return Response(row)
    if request.method == "DELETE":
        repo.delete_cost_override(hostname)
        _trigger_background_sync()
        return Response(status=204)

    # PUT — upsert
    data = request.data or {}
    try:
        cost = float(data.get("cost_monthly_eur", 0))
    except (TypeError, ValueError):
        return _err(["cost_monthly_eur must be a number"])
    if cost < 0:
        return _err(["cost_monthly_eur must be >= 0"])
    repo.upsert_cost_override(hostname, cost, data.get("note"))
    _trigger_background_sync()
    return Response(repo.get_cost_override(hostname))


# ---------------------------------------------------------------------------
# Server type catalog (read-only)
# ---------------------------------------------------------------------------


@api_view(["GET"])
@throttle_classes([AdminRateThrottle])
def server_type_list(request: Request) -> Response:
    provider = request.query_params.get("provider")
    return Response(
        {"items": [st.model_dump(mode="json") for st in repo.list_server_types(provider)]}
    )


# ---------------------------------------------------------------------------
# App settings (optimization thresholds, etc.)
# ---------------------------------------------------------------------------


@api_view(["GET", "PUT"])
@throttle_classes([AdminRateThrottle])
def app_settings(request: Request) -> Response:
    if request.method == "GET":
        return Response(repo.get_all_settings())
    # PUT — save settings
    data = request.data or {}
    errors = []
    for key, value in data.items():
        try:
            float(value)
        except (TypeError, ValueError):
            errors.append(f"{key} must be a number")
    if errors:
        return _err(errors)
    repo.save_settings(data)
    return Response(repo.get_all_settings())
