"""Root URL configuration.

- `/api/v1/*` — JSON API (mirrors legacy surface)
- `/api/probe-targets/<module>` — Prometheus http_sd (no trailing slash;
  APPEND_SLASH is disabled globally so Prometheus keeps working)
- `/login`, `/logout` — session bootstrap for the SPA
- Everything else — React SPA (served by a catch-all in Phase 12)
"""
from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import FileResponse, HttpResponse
from django.urls import path, re_path

from admin_panel import views as admin_views
from core.views import auth as core_auth_views
from inventory import views as inventory_views
from scheduler import probe_targets as probe_views


def _spa_index(_request, *_args, **_kwargs) -> HttpResponse:
    """Serve the React SPA's index.html for any non-API path so client-side
    routing keeps working when the user reloads a deep link."""
    spa_root = Path(settings.BASE_DIR) / "static" / "spa"
    index = spa_root / "index.html"
    if index.exists():
        return FileResponse(open(index, "rb"), content_type="text/html")
    return HttpResponse(
        "SPA build not found. Run `cd frontend && npm run build` first.",
        status=503,
        content_type="text/plain",
    )


def _spa_asset(_request, asset_path: str) -> HttpResponse:
    """Serve any file under static/spa/assets/ — Vite's hashed bundle path."""
    spa_root = Path(settings.BASE_DIR) / "static" / "spa"
    full = (spa_root / "assets" / asset_path).resolve()
    if not str(full).startswith(str((spa_root / "assets").resolve())):
        return HttpResponse("Forbidden", status=403)
    if not full.is_file():
        return HttpResponse("Not found", status=404)
    ct = "application/javascript" if full.suffix == ".js" else (
        "text/css" if full.suffix == ".css" else "application/octet-stream"
    )
    return FileResponse(open(full, "rb"), content_type=ct)

# Platform K8s health probe (liveness/readiness) — must match service.yaml
platform_health = [
    path("api/health", inventory_views.health),
    path("api/health/", inventory_views.health),
]

# /api/v1/* — JSON API
api_v1_patterns = [
    # Public (no auth, no throttle)
    path("api/v1/health", inventory_views.health),
    path("api/v1/health/", inventory_views.health),
    path("api/v1/sync-status", inventory_views.sync_status),
    path("api/v1/sync-status/", inventory_views.sync_status),
    path("api/v1/auth/csrf", core_auth_views.csrf_view),
    path("api/v1/auth/csrf/", core_auth_views.csrf_view),

    # Customers
    path("api/v1/customers", inventory_views.list_customers),
    path("api/v1/customers/", inventory_views.list_customers),
    path("api/v1/customers/<slug:slug>", inventory_views.get_customer),
    path("api/v1/customers/<slug:slug>/", inventory_views.get_customer),

    # Servers (NB: /export must come before /<hostname>)
    path("api/v1/servers", inventory_views.list_servers),
    path("api/v1/servers/", inventory_views.list_servers),
    path("api/v1/servers/export", inventory_views.export_servers_csv),
    path("api/v1/servers/export/", inventory_views.export_servers_csv),
    path("api/v1/servers/<str:hostname>", inventory_views.get_server),
    path("api/v1/servers/<str:hostname>/", inventory_views.get_server),

    # Resources / services / providers
    path("api/v1/resources", inventory_views.list_resources),
    path("api/v1/resources/", inventory_views.list_resources),
    path("api/v1/services", inventory_views.list_services),
    path("api/v1/services/", inventory_views.list_services),
    path("api/v1/providers", inventory_views.list_providers),
    path("api/v1/providers/", inventory_views.list_providers),

    # Search
    path("api/v1/search", inventory_views.search),
    path("api/v1/search/", inventory_views.search),

    # Refresh trigger
    path("api/v1/refresh", inventory_views.refresh),
    path("api/v1/refresh/", inventory_views.refresh),

    # Server types / optimizations / trends
    path("api/v1/server-types", inventory_views.list_server_types),
    path("api/v1/server-types/", inventory_views.list_server_types),
    path("api/v1/optimizations", inventory_views.list_optimizations),
    path("api/v1/optimizations/", inventory_views.list_optimizations),
    path("api/v1/trends", inventory_views.list_trends),
    path("api/v1/trends/", inventory_views.list_trends),
]

# /api/probe-targets/<module> — Prometheus contract (no trailing slash, no auth)
probe_patterns = [
    path("api/probe-targets/<str:module>", probe_views.probe_targets),
    path("api/probe-targets/<str:module>/", probe_views.probe_targets),
]

# Auth (SPA bootstrap)
auth_patterns = [
    path("login", core_auth_views.login_view),
    path("login/", core_auth_views.login_view),
    path("logout", core_auth_views.logout_view),
    path("logout/", core_auth_views.logout_view),
]

# Admin CRUD JSON API for the React settings UI
admin_patterns = [
    path("api/v1/admin/customers", admin_views.customer_list_or_create),
    path("api/v1/admin/customers/", admin_views.customer_list_or_create),
    path("api/v1/admin/customers/<int:customer_id>", admin_views.customer_detail),
    path("api/v1/admin/customers/<int:customer_id>/", admin_views.customer_detail),

    path("api/v1/admin/providers", admin_views.provider_list_or_create),
    path("api/v1/admin/providers/", admin_views.provider_list_or_create),
    path("api/v1/admin/providers/test", admin_views.provider_test),
    path("api/v1/admin/providers/test/", admin_views.provider_test),
    path("api/v1/admin/providers/<int:provider_id>", admin_views.provider_detail),
    path("api/v1/admin/providers/<int:provider_id>/", admin_views.provider_detail),
    path("api/v1/admin/sync", admin_views.provider_sync),
    path("api/v1/admin/sync/", admin_views.provider_sync),

    path("api/v1/admin/static-hosts", admin_views.static_host_list_or_create),
    path("api/v1/admin/static-hosts/", admin_views.static_host_list_or_create),
    path("api/v1/admin/static-hosts/<int:host_id>", admin_views.static_host_detail),
    path("api/v1/admin/static-hosts/<int:host_id>/", admin_views.static_host_detail),

    path("api/v1/admin/external-services", admin_views.external_service_list_or_create),
    path("api/v1/admin/external-services/", admin_views.external_service_list_or_create),
    path("api/v1/admin/external-services/<int:service_id>", admin_views.external_service_detail),
    path("api/v1/admin/external-services/<int:service_id>/", admin_views.external_service_detail),

    path("api/v1/admin/cost-overrides", admin_views.cost_override_list_or_create),
    path("api/v1/admin/cost-overrides/", admin_views.cost_override_list_or_create),
    path("api/v1/admin/cost-overrides/<str:hostname>", admin_views.cost_override_detail),
    path("api/v1/admin/cost-overrides/<str:hostname>/", admin_views.cost_override_detail),

    path("api/v1/admin/server-types", admin_views.server_type_list),
    path("api/v1/admin/server-types/", admin_views.server_type_list),
]

# SPA fallback — must be registered LAST so it doesn't shadow API routes
spa_patterns = [
    re_path(r"^assets/(?P<asset_path>.+)$", _spa_asset),
    re_path(r"^.*$", _spa_index),
]

urlpatterns = (
    platform_health
    + api_v1_patterns
    + probe_patterns
    + auth_patterns
    + admin_patterns
    + spa_patterns
)
