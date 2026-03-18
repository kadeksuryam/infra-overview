from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.admin.helpers import (
    _get_crypto,
    _get_csrf_token,
    _get_customers_list,
    _get_db,
    _render_form_error,
    _render_tab,
    _safe_int,
    _tab_context,
    _trigger_background_sync,
    require_admin_auth,
    templates,
)
from app.admin.validation import validate_customer
from app.crypto import Crypto
from app.db import Database

logger = logging.getLogger(__name__)
router = APIRouter()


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
            "uptime_kuma_url",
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

    # Probe targets — use form_data (not dict) so getlist works for multi-value fields
    ep_hostnames = form_data.getlist("ep_hostname")
    ep_targets = form_data.getlist("ep_target")
    ep_modules = form_data.getlist("ep_module")
    ep_projects = form_data.getlist("ep_project")
    ep_envs = form_data.getlist("ep_env")
    ep_services = form_data.getlist("ep_service")
    endpoints = []
    for i, (h, t, m) in enumerate(zip(ep_hostnames, ep_targets, ep_modules)):
        h, t, m = str(h).strip(), str(t).strip(), str(m).strip()
        if h and t:
            ep = {"hostname": h, "target": t, "module": m or "http_2xx"}
            proj = str(ep_projects[i]).strip() if i < len(ep_projects) else ""
            env = str(ep_envs[i]).strip() if i < len(ep_envs) else ""
            svc = str(ep_services[i]).strip() if i < len(ep_services) else ""
            if proj:
                ep["project"] = proj
            if env:
                ep["env"] = env
            if svc:
                ep["service"] = svc
            endpoints.append(ep)
    if endpoints:
        connector_kwargs["healthcheck_endpoints"] = crypto.encrypt(json.dumps(endpoints))
    else:
        connector_kwargs["healthcheck_endpoints"] = None
    connector_kwargs["healthcheck_timeout"] = _safe_int(form.get("healthcheck_timeout", ""), 5)

    if customer_id:
        await db.update_admin_customer(int(customer_id), name, slug, **connector_kwargs)
    else:
        await db.create_admin_customer(name, slug, **connector_kwargs)

    _trigger_background_sync(request)
    ctx = await _tab_context(request, "customers", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Customer saved. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp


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
            except Exception:  # best-effort: data may be stored unencrypted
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
    _trigger_background_sync(request)
    ctx = await _tab_context(request, "customers", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Customer deleted. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp
