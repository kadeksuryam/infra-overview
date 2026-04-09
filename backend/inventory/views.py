"""DRF views for /api/v1/customers, /servers, /resources, /services,
/providers, /search, /server-types, /optimizations, /trends, /health,
/sync-status, /refresh.

These rebuild the legacy `app/api/routes.py` surface verbatim — same
filters, same envelope shape, same field names. The frontend depends on
this contract; the parity smoke script in Phase 13 will diff old vs new.
"""
from __future__ import annotations

import csv
import io
import logging
import threading
from typing import Any

from django.http import StreamingHttpResponse
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from admin_panel import repositories as admin_repo
from analytics import repositories as analytics_repo
from core.crypto import get_crypto
from core.helpers import find_customer, find_server, flatten_servers_with_context
from core.pagination import paginate
from inventory import repositories as inv_repo

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# In-memory customers cache (mirrors the legacy `_get_cached_customers`)
# ---------------------------------------------------------------------------

import time

_CUSTOMER_CACHE_TTL = 60  # seconds
_customer_cache: list | None = None
_customer_cache_time: float = 0.0
_customer_cache_lock = threading.Lock()


def _cached_customers() -> list:
    global _customer_cache, _customer_cache_time
    with _customer_cache_lock:
        now = time.monotonic()
        if (
            _customer_cache is not None
            and (now - _customer_cache_time) < _CUSTOMER_CACHE_TTL
        ):
            return _customer_cache
        _customer_cache = inv_repo.load_customers()
        _customer_cache_time = now
        return _customer_cache


def invalidate_customer_cache() -> None:
    global _customer_cache, _customer_cache_time
    with _customer_cache_lock:
        _customer_cache = None
        _customer_cache_time = 0.0


# ---------------------------------------------------------------------------
# Query helpers
# ---------------------------------------------------------------------------

MAX_FILTER_LENGTH = 100


def _qp(request: Request, name: str, default: Any = None, max_len: int = MAX_FILTER_LENGTH):
    val = request.query_params.get(name, default)
    if isinstance(val, str) and len(val) > max_len:
        val = val[:max_len]
    return val


def _qint(request: Request, name: str, default: int) -> int:
    raw = request.query_params.get(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _qfloat(request: Request, name: str) -> float | None:
    raw = request.query_params.get(name)
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Customers
# ---------------------------------------------------------------------------


@api_view(["GET"])
def list_customers(request: Request) -> Response:
    customers = _cached_customers()
    result = []
    for c in customers:
        server_count = sum(len(p.servers) for p in c.projects)
        running_count = sum(
            1 for p in c.projects for s in p.servers if s.status == "running"
        )
        providers = set()
        for p in c.projects:
            for s in p.servers:
                providers.add(s.provider)
            for es in p.external_services:
                providers.add(es.platform)
        result.append(
            {
                "name": c.name,
                "slug": c.slug,
                "project_count": len(c.projects),
                "server_count": server_count,
                "running_count": running_count,
                "providers": sorted(providers),
                "total_cost_monthly_eur": c.total_cost_monthly_eur,
            }
        )
    return Response(
        paginate(result, _qint(request, "limit", 50), _qint(request, "offset", 0))
    )


@api_view(["GET"])
def get_customer(request: Request, slug: str) -> Response:
    customer = find_customer(_cached_customers(), slug)
    if not customer:
        return Response({"detail": "Customer not found"}, status=404)
    return Response(customer.model_dump(mode="json"))


# ---------------------------------------------------------------------------
# Servers
# ---------------------------------------------------------------------------


@api_view(["GET"])
def list_servers(request: Request) -> Response:
    customer_filter = _qp(request, "customer")
    project_filter = _qp(request, "project")
    env_filter = _qp(request, "env")
    provider_filter = _qp(request, "provider")
    status_filter = _qp(request, "status")

    customers = _cached_customers()
    servers = []
    for c in customers:
        if customer_filter and c.slug != customer_filter:
            continue
        for p in c.projects:
            if project_filter and p.name != project_filter:
                continue
            for s in p.servers:
                if env_filter and s.environment != env_filter:
                    continue
                if provider_filter and s.provider != provider_filter:
                    continue
                if status_filter and s.status != status_filter:
                    continue
                servers.append(
                    {
                        "customer": c.slug,
                        "project": p.name,
                        **s.model_dump(mode="json"),
                    }
                )
    return Response(
        paginate(servers, _qint(request, "limit", 50), _qint(request, "offset", 0))
    )


@api_view(["GET"])
def get_server(request: Request, hostname: str) -> Response:
    """Server detail — same shape as legacy `app/web/routes.py:server_detail`,
    just expressed as JSON. Loads cached optimization, utilization, trends,
    uptime data, recent incidents, and the customer's Grafana deep-link.
    """
    from datetime import datetime as _dt

    from analytics import repositories as analytics_repo
    from health import repositories as health_repo

    customers = _cached_customers()
    s, c, p = find_server(customers, hostname)
    if not s or not c:
        return Response({"detail": "Server not found"}, status=404)

    crypto = get_crypto()

    # Cached analytics
    optimization = None
    cached_opts = analytics_repo.load_optimizations(hostname=hostname)
    if cached_opts:
        optimization = cached_opts[0].model_dump(mode="json")

    util_map = analytics_repo.load_utilization(hostname=hostname)
    util = util_map.get(hostname)
    utilization = util.model_dump(mode="json") if util else None

    trends = [t.model_dump(mode="json") for t in analytics_repo.load_trends(hostname=hostname)]
    trends_updated_at = analytics_repo.get_trends_updated_at(hostname=hostname)

    # Health data (uptime cache + recent incidents)
    uptime_data = health_repo.load_uptime_cache(hostname)
    recent_incidents = health_repo.get_recent_incidents(hostname, limit=5)

    # Grafana deep-link from the customer's connector config
    grafana_url = None
    grafana_dashboard_uid = "node-exporter"
    try:
        from admin_panel import repositories as admin_repo

        cmap = admin_repo.load_customer_connectors_map(crypto)
        ccfg = cmap.get(c.slug)
        if ccfg and ccfg.grafana.url:
            grafana_url = ccfg.grafana.url
            grafana_dashboard_uid = ccfg.grafana.dashboard_uid
    except Exception:  # noqa: BLE001 — Grafana link is optional, never block detail
        logger.debug("Failed to load Grafana config for %s", c.slug, exc_info=True)

    return Response(
        {
            "customer": c.slug,
            "project": p.name,
            **s.model_dump(mode="json"),
            # Extra fields for the detail page
            "optimization": optimization,
            "utilization": utilization,
            "trends": trends,
            "trends_updated_at": trends_updated_at.isoformat()
            if isinstance(trends_updated_at, _dt)
            else trends_updated_at,
            "uptime_data": uptime_data,
            "recent_incidents": recent_incidents,
            "grafana_url": grafana_url,
            "grafana_dashboard_uid": grafana_dashboard_uid,
        }
    )


CSV_COLUMNS = [
    "hostname",
    "provider",
    "customer",
    "project",
    "environment",
    "status",
    "server_type",
    "cpu_cores",
    "ram_gb",
    "disk_gb",
    "ip",
    "location",
    "location_city",
    "location_country",
    "included_traffic_gb",
    "outgoing_traffic_gb",
    "current_usage_eur",
    "monthly_cost",
]


@api_view(["GET"])
def export_servers_csv(request: Request) -> StreamingHttpResponse:
    customers = _cached_customers()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(CSV_COLUMNS)

    for entry in flatten_servers_with_context(customers):
        s = entry["server"]
        writer.writerow(
            [
                s.hostname,
                s.provider,
                entry["customer"],
                entry["project"],
                s.environment or "",
                s.status or "",
                s.server_type or "",
                s.cpu_cores or "",
                s.ram_gb or "",
                s.disk_gb or "",
                s.ip_public or "",
                s.location or "",
                s.location_city or "",
                s.location_country or "",
                "" if s.included_traffic_gb is None else s.included_traffic_gb,
                "" if s.outgoing_traffic_gb is None else s.outgoing_traffic_gb,
                "" if s.current_usage_eur is None else s.current_usage_eur,
                s.cost_monthly_eur or "",
            ]
        )

    response = StreamingHttpResponse(
        iter([output.getvalue()]),
        content_type="text/csv",
    )
    response["Content-Disposition"] = "attachment; filename=servers.csv"
    return response


# ---------------------------------------------------------------------------
# Resources / services / providers
# ---------------------------------------------------------------------------


@api_view(["GET"])
def list_resources(request: Request) -> Response:
    type_filter = _qp(request, "type")
    provider_filter = _qp(request, "provider")
    customer_filter = _qp(request, "customer")

    customers = _cached_customers()
    resources = []
    for c in customers:
        if customer_filter and c.slug != customer_filter:
            continue
        for p in c.projects:
            for r in p.resources:
                if type_filter and r.type != type_filter:
                    continue
                if provider_filter and r.provider != provider_filter:
                    continue
                resources.append(
                    {"customer": c.slug, "project": p.name, **r.model_dump(mode="json")}
                )
            for s in p.servers:
                for r in s.resources:
                    if type_filter and r.type != type_filter:
                        continue
                    if provider_filter and r.provider != provider_filter:
                        continue
                    resources.append(
                        {
                            "customer": c.slug,
                            "project": p.name,
                            "server": s.hostname,
                            **r.model_dump(mode="json"),
                        }
                    )
    return Response(
        paginate(resources, _qint(request, "limit", 50), _qint(request, "offset", 0))
    )


@api_view(["GET"])
def list_services(request: Request) -> Response:
    platform_filter = _qp(request, "platform")
    customer_filter = _qp(request, "customer")

    customers = _cached_customers()
    services = []
    for c in customers:
        if customer_filter and c.slug != customer_filter:
            continue
        for p in c.projects:
            for es in p.external_services:
                if platform_filter and es.platform != platform_filter:
                    continue
                services.append(
                    {"customer": c.slug, "project": p.name, **es.model_dump(mode="json")}
                )
    return Response(
        paginate(services, _qint(request, "limit", 50), _qint(request, "offset", 0))
    )


@api_view(["GET"])
def list_providers(request: Request) -> Response:
    customers = _cached_customers()
    provider_stats: dict[str, dict] = {}
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                provider_stats.setdefault(
                    s.provider, {"server_count": 0, "resource_count": 0}
                )
                provider_stats[s.provider]["server_count"] += 1
                provider_stats[s.provider]["resource_count"] += len(s.resources)
            for r in p.resources:
                provider_stats.setdefault(
                    r.provider, {"server_count": 0, "resource_count": 0}
                )
                provider_stats[r.provider]["resource_count"] += 1
    return Response(
        [
            {"provider": name, **stats}
            for name, stats in sorted(provider_stats.items())
        ]
    )


# ---------------------------------------------------------------------------
# Search / health / sync-status / refresh
# ---------------------------------------------------------------------------


@api_view(["GET"])
def search(request: Request) -> Response:
    q = (request.query_params.get("q") or "")[:200]
    if len(q) < 2:
        return Response([])
    customers = _cached_customers()
    results = []
    query = q.lower()
    for c in customers:
        if query in c.name.lower() or query in c.slug.lower():
            results.append(
                {"type": "customer", "name": c.name, "url": f"/customer/{c.slug}"}
            )
        for p in c.projects:
            for s in p.servers:
                if query in s.hostname.lower() or (
                    s.ip_public and query in s.ip_public
                ):
                    results.append(
                        {
                            "type": "server",
                            "name": s.hostname,
                            "url": f"/server/{s.hostname}",
                            "detail": f"{c.name} / {p.name}",
                            "status": s.status,
                        }
                    )
    return Response(results[:20])


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def health(request: Request) -> Response:
    last_updated = inv_repo.get_last_updated()
    return Response(
        {
            "status": "ok",
            "last_updated": last_updated.isoformat() if last_updated else None,
            "scheduler_running": _scheduler_running(),
        }
    )


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def sync_status(request: Request) -> Response:
    last_updated = inv_repo.get_last_updated()
    return Response(
        {
            "syncing": _scheduler_running(),
            "last_updated": last_updated.isoformat() if last_updated else None,
        }
    )


# Scheduler "is running" indicator — set/cleared by scheduler.run_once()
# launched from /api/v1/refresh in Phase 8.
_scheduler_state = {"running": False}
_scheduler_state_lock = threading.Lock()


def _scheduler_running() -> bool:
    with _scheduler_state_lock:
        return _scheduler_state["running"]


def set_scheduler_running(value: bool) -> None:
    with _scheduler_state_lock:
        _scheduler_state["running"] = value


@api_view(["POST"])
def refresh(request: Request) -> Response:
    """Trigger an immediate scheduler cycle in a background thread.

    Wired up properly in Phase 8; for now this returns 503 if no runner is
    registered so the contract surface exists for the React app to call.
    """
    invalidate_customer_cache()
    try:
        from scheduler.runners.cycle import run_cycle_async
    except ImportError:
        return Response(
            {"detail": "Scheduler not available"},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    run_cycle_async()
    return Response({"status": "refresh triggered"})


# ---------------------------------------------------------------------------
# Server types / optimizations / trends
# ---------------------------------------------------------------------------


@api_view(["GET"])
def list_server_types(request: Request) -> Response:
    provider = _qp(request, "provider")
    return Response([st.model_dump(mode="json") for st in admin_repo.list_server_types(provider)])


@api_view(["GET"])
def list_optimizations(request: Request) -> Response:
    severity = _qp(request, "severity")
    type_ = _qp(request, "type")
    customer_filter = _qp(request, "customer")
    min_savings = _qfloat(request, "min_savings")

    server_customer_map: dict[str, str] = {}
    for c in _cached_customers():
        for p in c.projects:
            for s in p.servers:
                server_customer_map[s.hostname] = c.slug

    suggestions = analytics_repo.load_optimizations()

    if customer_filter:
        suggestions = [
            s for s in suggestions
            if server_customer_map.get(s.server_hostname) == customer_filter
        ]
    if severity:
        suggestions = [s for s in suggestions if s.severity == severity]
    if type_:
        suggestions = [s for s in suggestions if s.type == type_]
    if min_savings is not None:
        suggestions = [
            s for s in suggestions
            if s.savings_monthly is not None and s.savings_monthly >= min_savings
        ]

    suggestions.sort(key=lambda s: s.savings_monthly or 0, reverse=True)

    result = [
        {"customer": server_customer_map.get(s.server_hostname), **s.model_dump(mode="json")}
        for s in suggestions
    ]
    return Response(
        paginate(result, _qint(request, "limit", 50), _qint(request, "offset", 0))
    )


@api_view(["GET"])
def list_trends(request: Request) -> Response:
    hostname = _qp(request, "hostname")
    metric = _qp(request, "metric")
    alert_only = (request.query_params.get("alert_only") or "").lower() in (
        "1",
        "true",
        "yes",
    )

    trends = analytics_repo.load_trends(hostname=hostname)
    if metric:
        trends = [t for t in trends if t.metric == metric]
    if alert_only:
        trends = [t for t in trends if t.alert is not None]

    return Response(
        paginate(
            [t.model_dump(mode="json") for t in trends],
            _qint(request, "limit", 50),
            _qint(request, "offset", 0),
        )
    )
