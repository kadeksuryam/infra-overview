from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.db import Database
from app.helpers import compute_summary, country_flag, find_customer, find_server, get_client_ip
from app.reconciler import group_by_provider, reconcile

logger = logging.getLogger(__name__)

_TEMPLATES_DIR = str(Path(__file__).resolve().parent / "templates")
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


def _file_hash(filename: str) -> str:
    """Return short hash of a static file for cache busting."""
    import hashlib
    try:
        data = (_STATIC_DIR / filename).read_bytes()
        return hashlib.md5(data).hexdigest()[:8]
    except FileNotFoundError:
        return "0"


_ASSET_VERSIONS = {
    "css": _file_hash("style.css"),
    "js": _file_hash("main.js"),
}


def _is_auth_enabled() -> bool:
    return bool(os.environ.get("OVERVIEW_AUTH_PASSWORD"))


def _get_csrf_token(request: Request) -> str:
    """Generate a CSRF token for form protection."""
    crypto = getattr(request.app.state, "crypto", None)
    if crypto:
        return crypto.generate_csrf_token()
    return ""


router = APIRouter()
templates = Jinja2Templates(directory=_TEMPLATES_DIR)


templates.env.filters["country_flag"] = country_flag
templates.env.globals["asset_v"] = _ASSET_VERSIONS


def get_db(request: Request) -> Database:
    return request.app.state.db


async def _load_customers(db: Database, request: Request) -> list:
    """Load customers from cache, supplementing with admin DB for any missing customers.

    The scheduler periodically builds rich customer data (with servers, metrics, etc.)
    and caches it. But if a customer was just created via the admin UI, it won't be in
    cache until the next scheduler run. This helper fills that gap by adding skeleton
    entries from the admin DB for any customers not yet in cache.
    """
    customers = await db.load_customers()
    try:
        crypto = getattr(request.app.state, "crypto", None)
        config = getattr(request.app.state, "config", None)
        if crypto and config:
            merged = await db.build_app_config_from_db(crypto, config)
            admin_customers = reconcile(merged, [], [], [], {}, [])
            if not customers:
                customers = admin_customers
            else:
                # Add any admin customers not yet in cache
                cached_slugs = {c.slug for c in customers}
                for ac in admin_customers:
                    if ac.slug not in cached_slugs:
                        customers.append(ac)
    except Exception:  # graceful degradation: DB, crypto, or reconcile errors should not block page load
        logger.debug("Failed to build fallback from admin DB", exc_info=True)
    return customers


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {
        "csrf_token": _get_csrf_token(request),
    })


@router.post("/login")
async def login_submit(request: Request):
    form = await request.form()
    password_input = str(form.get("password", ""))
    expected = os.environ.get("OVERVIEW_AUTH_PASSWORD", "")
    client_ip = get_client_ip(request)

    if not expected or not secrets.compare_digest(password_input, expected):
        logger.warning("auth.login_failed ip=%s", client_ip)
        return templates.TemplateResponse(request, "login.html", {
            "error": "Invalid password",
            "csrf_token": _get_csrf_token(request),
        }, status_code=401)

    crypto = getattr(request.app.state, "crypto", None)
    if not crypto:
        return templates.TemplateResponse(request, "login.html", {
            "error": "Server configuration error",
            "csrf_token": "",
        }, status_code=500)

    logger.info("auth.login_success ip=%s", client_ip)
    token = crypto.create_session_token()
    response = RedirectResponse(url="/", status_code=302)
    response.set_cookie(
        key="session",
        value=token,
        httponly=True,
        samesite="strict",
        path="/",
        max_age=86400,
        secure=request.url.scheme == "https",
    )
    return response


@router.post("/logout")
async def logout(request: Request):
    # Revoke the session token server-side so it can't be replayed
    session_cookie = request.cookies.get("session")
    if session_cookie:
        crypto = getattr(request.app.state, "crypto", None)
        db = getattr(request.app.state, "db", None)
        if crypto and db:
            token_hash = crypto.session_token_hash(session_cookie)
            await db.revoke_session(token_hash)
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("session", path="/")
    return response


@router.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    group: str = Query("customer", pattern="^(customer|provider)$"),
    db: Database = Depends(get_db),
):
    customers = await _load_customers(db, request)
    last_updated = await db.get_last_updated()

    summary = compute_summary(customers)

    # Down servers for alert banner
    down_servers = []
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                if s.status == "off":
                    down_servers.append({"hostname": s.hostname, "customer": c.name})

    # Optimization summary
    opt_count = 0
    opt_savings = 0.0
    try:
        suggestions = await db.load_optimizations()
        opt_count = len(suggestions)
        opt_savings = sum(
            s.savings_monthly for s in suggestions
            if s.savings_monthly and s.savings_monthly > 0
        )
    except Exception:  # non-critical: optimization summary is supplementary
        logger.warning("Failed to load optimization summary for dashboard", exc_info=True)

    # Capacity warning hostnames for trend indicators
    capacity_warning_hostnames: set[str] = set()
    capacity_by_customer: dict[str, int] = {}
    try:
        all_trends = await db.load_trends()
        capacity_warning_hostnames = {t.hostname for t in all_trends if t.alert == "capacity_warning"}
        if capacity_warning_hostnames:
            for c in customers:
                count = sum(
                    1 for p in c.projects for s in p.servers
                    if s.hostname in capacity_warning_hostnames
                )
                if count > 0:
                    capacity_by_customer[c.slug] = count
    except Exception:  # non-critical: capacity warnings are supplementary
        logger.warning("Failed to load capacity warnings for dashboard", exc_info=True)

    context = {
        "group": group,
        "customers": customers,
        "last_updated": last_updated,
        "summary": summary,
        "down_servers": down_servers,
        "opt_count": opt_count,
        "opt_savings": opt_savings,
        "capacity_warning_hostnames": capacity_warning_hostnames,
        "capacity_by_customer": capacity_by_customer,
        "auth_enabled": _is_auth_enabled(),
        "csrf_token": _get_csrf_token(request),
    }

    if group == "provider":
        context["providers"] = group_by_provider(customers)

    # Support HTMX partial rendering
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(request, "_dashboard_content.html", context)
    return templates.TemplateResponse(request, "dashboard.html", context)


@router.get("/customer/{slug}", response_class=HTMLResponse)
async def customer_detail(
    request: Request,
    slug: str,
    db: Database = Depends(get_db),
):
    customers = await _load_customers(db, request)
    last_updated = await db.get_last_updated()
    customer = find_customer(customers, slug)

    if not customer:
        return templates.TemplateResponse(request, "404.html", {
            "message": "Customer not found",
            "last_updated": last_updated,
            "auth_enabled": _is_auth_enabled(),
            "csrf_token": _get_csrf_token(request),
        }, status_code=404)

    providers = set()
    for p in customer.projects:
        for s in p.servers:
            providers.add(s.provider)
        for es in p.external_services:
            providers.add(es.platform)

    context = {
        "customer": customer,
        "providers": sorted(providers),
        "last_updated": last_updated,
        "auth_enabled": _is_auth_enabled(),
        "csrf_token": _get_csrf_token(request),
    }
    return templates.TemplateResponse(request, "customer.html", context)


@router.get("/server/{hostname}", response_class=HTMLResponse)
async def server_detail(
    request: Request,
    hostname: str,
    db: Database = Depends(get_db),
):
    customers = await _load_customers(db, request)
    last_updated = await db.get_last_updated()
    server, customer, project = find_server(customers, hostname)

    if not server:
        return templates.TemplateResponse(request, "404.html", {
            "message": "Server not found",
            "last_updated": last_updated,
            "auth_enabled": _is_auth_enabled(),
            "csrf_token": _get_csrf_token(request),
        }, status_code=404)

    # Load Grafana config from the customer's settings
    grafana_url = None
    grafana_dashboard_uid = "node-exporter"
    if customer:
        try:
            crypto = getattr(request.app.state, "crypto", None)
            if crypto:
                cmap = await db.load_customer_connectors_map(crypto)
                ccfg = cmap.get(customer.slug)
                if ccfg and ccfg.grafana.url:
                    grafana_url = ccfg.grafana.url
                    grafana_dashboard_uid = ccfg.grafana.dashboard_uid
        except Exception:  # graceful degradation: Grafana link is optional
            logger.debug("Failed to load Grafana config for %s", customer.slug, exc_info=True)

    # Load cached optimization, utilization, and trends
    optimization = None
    utilization = None
    trends = []
    trends_updated_at = None
    try:
        cached_opts = await db.load_optimizations(hostname=hostname)
        if cached_opts:
            optimization = cached_opts[0]
        util_map = await db.load_utilization(hostname=hostname)
        utilization = util_map.get(hostname)
        trends = await db.load_trends(hostname=hostname)
        if trends:
            raw_ts = await db.get_trends_updated_at(hostname=hostname)
            if raw_ts:
                try:
                    dt = datetime.fromisoformat(raw_ts)
                    trends_updated_at = dt.strftime("%b %d, %H:%M UTC")
                except ValueError:
                    trends_updated_at = raw_ts
    except Exception:  # non-critical: optimization/utilization/trends are supplementary
        logger.debug("Failed to load cached data for %s", hostname, exc_info=True)

    # Load uptime cache and recent incidents
    uptime_data = []
    recent_incidents = []
    try:
        uptime_data = await db.load_uptime_cache(hostname)
        recent_incidents = await db.get_recent_incidents(hostname, limit=5)
    except Exception:
        logger.debug("Failed to load health data for %s", hostname, exc_info=True)

    context = {
        "server": server,
        "customer": customer,
        "project": project,
        "last_updated": last_updated,
        "grafana_url": grafana_url,
        "grafana_dashboard_uid": grafana_dashboard_uid,
        "optimization": optimization,
        "utilization": utilization,
        "trends": trends,
        "trends_updated_at": trends_updated_at,
        "uptime_data": uptime_data,
        "recent_incidents": recent_incidents,
        "auth_enabled": _is_auth_enabled(),
        "csrf_token": _get_csrf_token(request),
    }
    return templates.TemplateResponse(request, "server.html", context)


@router.get("/optimizations", response_class=HTMLResponse)
async def optimizations_page(
    request: Request,
    db: Database = Depends(get_db),
):
    last_updated = await db.get_last_updated()

    # Load cached suggestions
    suggestions = await db.load_optimizations()

    # Sort by savings (highest first)
    suggestions.sort(key=lambda s: s.savings_monthly or 0, reverse=True)
    total_savings = sum(s.savings_monthly for s in suggestions if s.savings_monthly and s.savings_monthly > 0)

    # Load capacity forecast warnings
    all_trends = await db.load_trends()
    capacity_warnings = [t for t in all_trends if t.alert == "capacity_warning"]

    context = {
        "suggestions": suggestions,
        "total_savings": total_savings,
        "capacity_warnings": capacity_warnings,
        "last_updated": last_updated,
        "auth_enabled": _is_auth_enabled(),
        "csrf_token": _get_csrf_token(request),
    }
    return templates.TemplateResponse(request, "optimizations.html", context)
