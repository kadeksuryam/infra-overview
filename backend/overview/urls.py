"""Root URL configuration.

- `/api/v1/*` — JSON API (mirrors legacy surface)
- `/api/probe-targets/<module>` — Prometheus http_sd (no trailing slash;
  APPEND_SLASH is disabled globally so Prometheus keeps working)
- `/login`, `/logout` — session bootstrap for the SPA
- Everything else — React SPA (served by a catch-all in Phase 12)
"""
from __future__ import annotations

from django.urls import include, path, re_path

from core.views import health as health_views

urlpatterns = [
    path("api/v1/health/", health_views.health, name="health"),
    path("api/v1/health", health_views.health),
    # Future phases register real routers here:
    # path("api/v1/", include("inventory.urls")),
    # path("api/v1/admin/", include("admin_panel.urls")),
    # path("api/probe-targets/", include("scheduler.probe_urls")),
    # path("login", core_auth_views.login_view),
    # path("logout", core_auth_views.logout_view),
]
