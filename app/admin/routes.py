from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.admin.validation import (
    validate_customer,
    validate_external_service,
    validate_provider,
    validate_static_host,
)
from app.config import ProviderConfig
from app.crypto import Crypto
from app.db import Database
from app.providers import create_provider, _PROVIDER_TYPES

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/admin")
templates = Jinja2Templates(directory="app/web/templates")


async def require_admin_auth(request: Request) -> None:
    """Explicit auth check for admin routes — defense in depth.

    This duplicates the global middleware check so that admin routes
    are protected even if middleware ordering changes or a bug is introduced.
    """
    password = os.environ.get("OVERVIEW_AUTH_PASSWORD")
    if not password:
        return  # No auth configured

    # Bearer token
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        if token and secrets.compare_digest(token, password):
            return

    # Session cookie
    session_cookie = request.cookies.get("session")
    if session_cookie:
        crypto = getattr(request.app.state, "crypto", None)
        if crypto and crypto.verify_session_token(session_cookie):
            db = getattr(request.app.state, "db", None)
            if db:
                token_hash = crypto.session_token_hash(session_cookie)
                if not await db.is_session_revoked(token_hash):
                    return
            else:
                return

    raise HTTPException(status_code=401, detail="Authentication required")


def _get_csrf_token(request: Request) -> str:
    """Generate a CSRF token for form protection."""
    crypto = getattr(request.app.state, "crypto", None)
    if crypto:
        return crypto.generate_csrf_token()
    return ""


def _get_db(request: Request) -> Database:
    return request.app.state.db


def _get_crypto(request: Request) -> Crypto:
    crypto = getattr(request.app.state, "crypto", None)
    if not crypto:
        raise HTTPException(status_code=503, detail="Encryption not initialized")
    return crypto


# --- Helpers ---

async def _get_customers_list(db: Database) -> list[dict]:
    return await db.list_admin_customers()


async def _tab_context(request: Request, tab: str, db: Database, **extra) -> dict:
    ctx = {
        "tab": tab,
        "auth_enabled": bool(os.environ.get("OVERVIEW_AUTH_PASSWORD")),
        "csrf_token": _get_csrf_token(request),
        **extra,
    }
    if tab == "providers":
        ctx["providers"] = await db.list_admin_providers()
        ctx["customers"] = await _get_customers_list(db)
    elif tab == "customers":
        ctx["customers"] = await db.list_admin_customers()
    elif tab == "static_hosts":
        ctx["static_hosts"] = await db.list_admin_static_hosts()
        ctx["customers"] = await _get_customers_list(db)
    elif tab == "external_services":
        ctx["external_services"] = await db.list_admin_external_services()
        ctx["customers"] = await _get_customers_list(db)
    elif tab == "server_types":
        ctx["server_types"] = await db.load_server_types()
    return ctx


def _render_tab(request: Request, ctx: dict) -> HTMLResponse:
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(request, "admin/_tab_content.html", ctx)
    return templates.TemplateResponse(request, "admin/settings.html", ctx)


def _escape_html(s: str) -> str:
    return html.escape(s, quote=True)


def _extract_credentials(form: dict, ptype: str) -> dict:
    """Extract credential fields from form data, using provider's credential_fields if available."""
    provider_cls = _PROVIDER_TYPES.get(ptype)
    if provider_cls:
        fields = provider_cls.credential_fields()
        if fields:
            return {f["name"]: form.get(f["name"], "").strip() for f in fields}
    # Fallback for unknown types
    if ptype == "hetzner_cloud":
        return {"token": form.get("token", "").strip()}
    elif ptype == "hetzner_robot":
        return {
            "username": form.get("username", "").strip(),
            "password": form.get("password", "").strip(),
        }
    return {}


async def _sync_single_provider(db: Database, crypto: Crypto, provider_name: str) -> None:
    """Run discovery for a single admin provider and update its sync status."""
    providers = await db.list_admin_providers()
    target = None
    for p in providers:
        if p["name"] == provider_name:
            target = p
            break
    if not target:
        return

    raw = await db.get_admin_provider(target["id"])
    if not raw:
        return

    try:
        creds = json.loads(crypto.decrypt(raw["credentials"]))
        config = ProviderConfig(type=raw["type"], name=raw["name"], extras=creds)
        instance = create_provider(config)
        servers = await instance.discover_servers()
        await db.update_admin_provider_sync(provider_name, len(servers), "ok")
    except Exception:
        logger.error("Failed to sync provider %s", provider_name, exc_info=False)
        await db.update_admin_provider_sync(provider_name, 0, "error", "Discovery failed — check provider credentials and connectivity")


# --- Settings page ---

@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, tab: str = "providers", db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    ctx = await _tab_context(request, tab, db, crypto=crypto)
    return templates.TemplateResponse(request, "admin/settings.html", ctx)


@router.get("/tab/{tab_name}", response_class=HTMLResponse)
async def admin_tab(request: Request, tab_name: str, db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    ctx = await _tab_context(request, tab_name, db, crypto=crypto)
    return templates.TemplateResponse(request, "admin/_tab_content.html", ctx)


# --- Providers ---

@router.get("/providers/new", response_class=HTMLResponse)
async def provider_new_form(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    customers = await _get_customers_list(db)
    provider_types = {k: v.credential_fields() for k, v in _PROVIDER_TYPES.items()}
    return templates.TemplateResponse(request, "admin/_provider_form.html", {
        "provider": None, "editing": False,
        "customers": customers, "provider_types": provider_types,
        "csrf_token": _get_csrf_token(request),
    })


@router.get("/providers/{provider_id}/edit", response_class=HTMLResponse)
async def provider_edit_form(request: Request, provider_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    provider = await db.get_admin_provider(provider_id)
    if not provider:
        return HTMLResponse('<div class="alert alert-error">Provider not found</div>')
    customers = await _get_customers_list(db)
    provider_types = {k: v.credential_fields() for k, v in _PROVIDER_TYPES.items()}
    return templates.TemplateResponse(request, "admin/_provider_form.html", {
        "provider": provider, "editing": True,
        "customers": customers, "provider_types": provider_types,
        "csrf_token": _get_csrf_token(request),
    })


def _render_form_error(request: Request, template: str, error: str, **ctx) -> HTMLResponse:
    """Return a form fragment with an error banner. Used for inline HTMX error display."""
    ctx["error"] = error
    ctx["csrf_token"] = _get_csrf_token(request)
    return templates.TemplateResponse(request, template, ctx)


@router.post("/providers", response_class=HTMLResponse)
async def save_provider(request: Request, db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    form = dict(await request.form())
    provider_id = form.get("id", "").strip()
    ptype = form.get("type", "").strip()
    name = form.get("name", "").strip()
    customer_slug = form.get("customer_slug", "").strip() or None

    creds = _extract_credentials(form, ptype)

    customers = await _get_customers_list(db)
    provider_types = {k: v.credential_fields() for k, v in _PROVIDER_TYPES.items()}

    def _provider_form_error(error_msg: str, provider_data=None, editing=False) -> HTMLResponse:
        resp = _render_form_error(
            request, "admin/_provider_form.html", error_msg,
            provider=provider_data, editing=editing,
            customers=customers, provider_types=provider_types,
        )
        resp.headers["HX-Retarget"] = "#provider-form-area"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp

    if provider_id:
        existing = await db.get_admin_provider(int(provider_id))
        if existing:
            has_new_creds = any(v for v in creds.values())
            validation_errors = validate_provider(ptype, name, creds,
                                                        skip_creds=not has_new_creds)
            if validation_errors:
                return _provider_form_error("; ".join(validation_errors), existing, editing=True)
            if has_new_creds:
                encrypted = crypto.encrypt(json.dumps(creds))
                await db.update_admin_provider(int(provider_id), name=name, encrypted_creds=encrypted, customer_slug=customer_slug)
            else:
                await db.update_admin_provider(int(provider_id), name=name, customer_slug=customer_slug)
    else:
        validation_errors = validate_provider(ptype, name, creds)
        if validation_errors:
            return _provider_form_error("; ".join(validation_errors))
        has_creds = any(v for v in creds.values())
        if not has_creds:
            return _provider_form_error("Credentials are required")
        encrypted = crypto.encrypt(json.dumps(creds))
        await db.create_admin_provider(ptype, name, encrypted, customer_slug=customer_slug)

    await _sync_single_provider(db, crypto, name)

    ctx = await _tab_context(request, "providers", db)
    return _render_tab(request, ctx)


@router.delete("/providers/{provider_id}", response_class=HTMLResponse)
async def delete_provider(request: Request, provider_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_admin_provider(provider_id)
    ctx = await _tab_context(request, "providers", db)
    return _render_tab(request, ctx)


@router.post("/providers/test", response_class=HTMLResponse)
async def test_provider_connection(request: Request, _auth: None = Depends(require_admin_auth)):
    form = dict(await request.form())
    ptype = form.get("type", "").strip()
    creds = _extract_credentials(form, ptype)

    provider_cls = _PROVIDER_TYPES.get(ptype)
    if not provider_cls:
        return HTMLResponse('<div class="alert alert-error">Unknown provider type</div>')

    try:
        result = await provider_cls.test_connection(creds)
    except Exception:
        logger.error("Provider test failed for type=%s", ptype, exc_info=False)
        return HTMLResponse('<div class="alert alert-error">Connection test failed unexpectedly</div>')
    if result.get("ok"):
        msg = _escape_html(result.get("message", ""))
        return HTMLResponse(f'<div class="alert alert-success">{msg}</div>')
    err = _escape_html(result.get("error", "Unknown error"))
    return HTMLResponse(f'<div class="alert alert-error">Error: {err}</div>')


@router.post("/sync", response_class=HTMLResponse)
async def trigger_sync(request: Request, _auth: None = Depends(require_admin_auth)):
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        asyncio.create_task(scheduler.run_once())
        resp = HTMLResponse('<div class="alert alert-success">Sync triggered. Refresh in a few seconds to see results.</div>')
        resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Sync triggered", "type": "success"}})
        return resp
    return HTMLResponse('<div class="alert alert-error">Scheduler not available</div>')


# --- Customers ---

def _safe_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


@router.post("/customers", response_class=HTMLResponse)
async def save_customer(request: Request, db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    form_data = await request.form()
    form = dict(form_data)
    customer_id = form.get("id", "").strip()
    name = form.get("name", "").strip()
    slug = form.get("slug", "").strip()

    # Auto-generate slug from name if empty
    if name and not slug:
        import re
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

    validation_errors = validate_customer(name, slug)
    if validation_errors:
        # Build a customer-like dict to re-populate the form
        customer_data = {"name": name, "slug": slug, **{k: form.get(k, "") for k in (
            "prometheus_url", "grafana_url", "grafana_dashboard_uid",
            "uptime_kuma_url", "node_exporter_port", "cadvisor_port",
            "healthcheck_timeout",
        )}}
        editing = bool(customer_id)
        if customer_id:
            customer_data["id"] = customer_id
        resp = _render_form_error(
            request, "admin/_customer_form.html", "; ".join(validation_errors),
            customer=customer_data, editing=editing,
        )
        resp.headers["HX-Retarget"] = "#customer-form-area"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp

    # Build connector kwargs
    existing = None
    if customer_id:
        existing = await db.get_admin_customer(int(customer_id))

    connector_kwargs: dict = {}

    # Prometheus
    connector_kwargs["prometheus_url"] = form.get("prometheus_url", "").strip() or None
    prom_token_raw = form.get("prometheus_token", "").strip()
    if prom_token_raw:
        connector_kwargs["prometheus_token"] = crypto.encrypt(prom_token_raw)
    elif existing and connector_kwargs["prometheus_url"]:
        connector_kwargs["prometheus_token"] = existing.get("prometheus_token")
    else:
        connector_kwargs["prometheus_token"] = None

    # Node metrics
    connector_kwargs["node_exporter_port"] = _safe_int(form.get("node_exporter_port", ""), 9100)
    connector_kwargs["cadvisor_port"] = _safe_int(form.get("cadvisor_port", ""), 8080)

    # Grafana
    connector_kwargs["grafana_url"] = form.get("grafana_url", "").strip() or None
    connector_kwargs["grafana_dashboard_uid"] = form.get("grafana_dashboard_uid", "").strip() or "node-exporter"

    # Uptime Kuma
    connector_kwargs["uptime_kuma_url"] = form.get("uptime_kuma_url", "").strip() or None
    uk_key_raw = form.get("uptime_kuma_api_key", "").strip()
    if uk_key_raw:
        connector_kwargs["uptime_kuma_api_key"] = crypto.encrypt(uk_key_raw)
    elif existing and connector_kwargs["uptime_kuma_url"]:
        connector_kwargs["uptime_kuma_api_key"] = existing.get("uptime_kuma_api_key")
    else:
        connector_kwargs["uptime_kuma_api_key"] = None

    # Healthchecks — use form_data (not dict) so getlist works for multi-value fields
    ep_hostnames = form_data.getlist("ep_hostname")
    ep_urls = form_data.getlist("ep_url")
    ep_statuses = form_data.getlist("ep_status")
    endpoints = []
    for h, u, s in zip(ep_hostnames, ep_urls, ep_statuses):
        h, u = str(h).strip(), str(u).strip()
        if h and u:
            endpoints.append({"hostname": h, "url": u, "expected_status": _safe_int(str(s) or "200", 200)})
    if endpoints:
        connector_kwargs["healthcheck_endpoints"] = crypto.encrypt(json.dumps(endpoints))
    else:
        connector_kwargs["healthcheck_endpoints"] = None
    connector_kwargs["healthcheck_timeout"] = _safe_int(form.get("healthcheck_timeout", ""), 5)

    if customer_id:
        await db.update_admin_customer(int(customer_id), name, slug, **connector_kwargs)
    else:
        await db.create_admin_customer(name, slug, **connector_kwargs)

    ctx = await _tab_context(request, "customers", db)
    return _render_tab(request, ctx)


@router.get("/customers/{customer_id}/edit", response_class=HTMLResponse)
async def customer_edit_form(request: Request, customer_id: int, db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    customer = await db.get_admin_customer(customer_id)
    if not customer:
        return HTMLResponse('<div class="alert alert-error">Customer not found</div>')
    # Indicate if encrypted fields are set (don't expose actual values)
    customer["has_prometheus_token"] = bool(customer.get("prometheus_token"))
    customer["has_uptime_kuma_api_key"] = bool(customer.get("uptime_kuma_api_key"))
    # Decrypt healthcheck endpoints for display
    hc_endpoints = []
    if customer.get("healthcheck_endpoints"):
        try:
            raw = customer["healthcheck_endpoints"]
            try:
                raw = crypto.decrypt(raw)
            except Exception:
                pass
            hc_endpoints = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            pass
    customer["hc_endpoints_list"] = hc_endpoints
    return templates.TemplateResponse(request, "admin/_customer_form.html", {
        "customer": customer, "editing": True,
        "csrf_token": _get_csrf_token(request),
    })


@router.get("/customers/new", response_class=HTMLResponse)
async def customer_new_form(request: Request, _auth: None = Depends(require_admin_auth)):
    return templates.TemplateResponse(request, "admin/_customer_form.html", {
        "customer": None, "editing": False,
        "csrf_token": _get_csrf_token(request),
    })


@router.delete("/customers/{customer_id}", response_class=HTMLResponse)
async def delete_customer(request: Request, customer_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_admin_customer(customer_id)
    ctx = await _tab_context(request, "customers", db)
    return _render_tab(request, ctx)


# --- Static Hosts ---

@router.post("/static-hosts", response_class=HTMLResponse)
async def save_static_host(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    form = dict(await request.form())
    host_id = form.get("id", "").strip()
    hostname = form.get("hostname", "").strip()
    customer_slug = form.get("customer_slug", "").strip() or None
    project = form.get("project", "").strip()
    environment = form.get("environment", "").strip()
    provider = form.get("provider", "").strip()
    ip = form.get("ip", "").strip() or None
    cost_raw = form.get("cost_monthly", "").strip()
    cost_monthly: float | None = None
    if cost_raw:
        try:
            cost_monthly = float(cost_raw)
        except ValueError:
            pass

    validation_errors = validate_static_host(hostname, project, environment, provider, ip, cost=cost_monthly)
    if validation_errors:
        host_data = {"hostname": hostname, "customer_slug": customer_slug, "project": project,
                     "environment": environment, "provider": provider, "ip": ip, "cost_monthly": cost_monthly}
        editing = bool(host_id)
        if host_id:
            host_data["id"] = host_id
        customers = await _get_customers_list(db)
        resp = _render_form_error(
            request, "admin/_static_host_form.html", "; ".join(validation_errors),
            host=host_data, editing=editing, customers=customers,
        )
        resp.headers["HX-Retarget"] = "#static-host-form-area"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp

    if host_id:
        await db.update_admin_static_host(int(host_id), hostname, project, environment, provider, ip,
                                           customer_slug=customer_slug, cost_monthly=cost_monthly)
    else:
        await db.create_admin_static_host(hostname, project, environment, provider, ip,
                                           customer_slug=customer_slug, cost_monthly=cost_monthly)

    ctx = await _tab_context(request, "static_hosts", db)
    return _render_tab(request, ctx)


@router.get("/static-hosts/{host_id}/edit", response_class=HTMLResponse)
async def static_host_edit_form(request: Request, host_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    host = await db.get_admin_static_host(host_id)
    if not host:
        return HTMLResponse('<div class="alert alert-error">Host not found</div>')
    customers = await _get_customers_list(db)
    return templates.TemplateResponse(request, "admin/_static_host_form.html", {
        "host": host, "editing": True, "customers": customers,
        "csrf_token": _get_csrf_token(request),
    })


@router.get("/static-hosts/new", response_class=HTMLResponse)
async def static_host_new_form(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    customers = await _get_customers_list(db)
    return templates.TemplateResponse(request, "admin/_static_host_form.html", {
        "host": None, "editing": False, "customers": customers,
        "csrf_token": _get_csrf_token(request),
    })


@router.delete("/static-hosts/{host_id}", response_class=HTMLResponse)
async def delete_static_host(request: Request, host_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_admin_static_host(host_id)
    ctx = await _tab_context(request, "static_hosts", db)
    return _render_tab(request, ctx)


# --- External Services ---

@router.post("/external-services", response_class=HTMLResponse)
async def save_external_service(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    form = dict(await request.form())
    service_id = form.get("id", "").strip()
    customer_slug = form.get("customer_slug", "").strip() or None
    project = form.get("project", "").strip()
    platform = form.get("platform", "").strip()
    name = form.get("name", "").strip()
    description = form.get("description", "").strip() or None
    url = form.get("url", "").strip() or None
    cost_raw = form.get("cost_monthly_eur", "").strip()
    cost: float | None = None
    if cost_raw:
        try:
            cost = float(cost_raw)
        except ValueError:
            customers = await _get_customers_list(db)
            service_data = {"customer_slug": customer_slug, "project": project, "platform": platform,
                            "name": name, "description": description, "url": url, "cost_monthly_eur": cost_raw}
            editing = bool(service_id)
            if service_id:
                service_data["id"] = service_id
            resp = _render_form_error(
                request, "admin/_external_service_form.html", "Invalid cost value",
                service=service_data, editing=editing, customers=customers,
            )
            resp.headers["HX-Retarget"] = "#ext-service-form-area"
            resp.headers["HX-Reswap"] = "innerHTML"
            return resp

    validation_errors = validate_external_service(project, platform, name, url, cost)
    if validation_errors:
        customers = await _get_customers_list(db)
        service_data = {"customer_slug": customer_slug, "project": project, "platform": platform,
                        "name": name, "description": description, "url": url, "cost_monthly_eur": cost}
        editing = bool(service_id)
        if service_id:
            service_data["id"] = service_id
        resp = _render_form_error(
            request, "admin/_external_service_form.html", "; ".join(validation_errors),
            service=service_data, editing=editing, customers=customers,
        )
        resp.headers["HX-Retarget"] = "#ext-service-form-area"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp

    if service_id:
        await db.update_admin_external_service(int(service_id), project, platform, name, description, url, cost, customer_slug=customer_slug)
    else:
        await db.create_admin_external_service(project, platform, name, description, url, cost, customer_slug=customer_slug)

    ctx = await _tab_context(request, "external_services", db)
    return _render_tab(request, ctx)


@router.get("/external-services/{service_id}/edit", response_class=HTMLResponse)
async def external_service_edit_form(request: Request, service_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    service = await db.get_admin_external_service(service_id)
    if not service:
        return HTMLResponse('<div class="alert alert-error">Service not found</div>')
    customers = await _get_customers_list(db)
    return templates.TemplateResponse(request, "admin/_external_service_form.html", {
        "service": service, "editing": True, "customers": customers,
        "csrf_token": _get_csrf_token(request),
    })


@router.get("/external-services/new", response_class=HTMLResponse)
async def external_service_new_form(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    customers = await _get_customers_list(db)
    return templates.TemplateResponse(request, "admin/_external_service_form.html", {
        "service": None, "editing": False, "customers": customers,
        "csrf_token": _get_csrf_token(request),
    })


@router.delete("/external-services/{service_id}", response_class=HTMLResponse)
async def delete_external_service(request: Request, service_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_admin_external_service(service_id)
    ctx = await _tab_context(request, "external_services", db)
    return _render_tab(request, ctx)


