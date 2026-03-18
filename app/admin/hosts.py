from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

import json

from app.admin.helpers import (
    _get_csrf_token,
    _get_customers_list,
    _get_db,
    _render_form_error,
    _render_tab,
    _tab_context,
    _trigger_background_sync,
    require_admin_auth,
    templates,
)
from app.admin.validation import validate_static_host
from app.db import Database

logger = logging.getLogger(__name__)
router = APIRouter()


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

    _trigger_background_sync(request)
    ctx = await _tab_context(request, "static_hosts", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Host saved. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp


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
    _trigger_background_sync(request)
    ctx = await _tab_context(request, "static_hosts", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Host deleted. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp
