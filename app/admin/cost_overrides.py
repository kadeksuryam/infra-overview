from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.admin.helpers import (
    _get_csrf_token,
    _get_db,
    _render_form_error,
    _render_tab,
    _tab_context,
    require_admin_auth,
    templates,
)
from app.db import Database
from app.helpers import flatten_servers

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/cost-overrides", response_class=HTMLResponse)
async def save_cost_override(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    form = dict(await request.form())
    hostname = form.get("hostname", "").strip()
    original_hostname = form.get("original_hostname", "").strip()
    cost_raw = form.get("cost_monthly_eur", "").strip()
    note = form.get("note", "").strip() or None

    errors = []
    if not hostname:
        errors.append("Hostname is required")
    cost: float | None = None
    if not cost_raw:
        errors.append("Cost is required")
    else:
        try:
            cost = float(cost_raw)
            if cost < 0:
                errors.append("Cost must be >= 0")
        except ValueError:
            errors.append("Cost must be a number")

    if errors:
        override_data = {"hostname": hostname, "cost_monthly_eur": cost_raw, "note": note}
        editing = bool(original_hostname)
        customers_data = await db.load_customers()
        all_hostnames = sorted(s.hostname for s in flatten_servers(customers_data))
        resp = _render_form_error(
            request, "admin/_cost_override_form.html", "; ".join(errors),
            override=override_data, editing=editing, all_hostnames=all_hostnames,
        )
        resp.headers["HX-Retarget"] = "#cost-override-form-area"
        resp.headers["HX-Reswap"] = "innerHTML"
        return resp

    await db.upsert_cost_override(hostname, cost, note)

    ctx = await _tab_context(request, "cost_overrides", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Cost override saved. Applied on next sync.", "type": "success"}})
    return resp


@router.get("/cost-overrides/{hostname}/edit", response_class=HTMLResponse)
async def cost_override_edit_form(request: Request, hostname: str, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    override = await db.get_cost_override(hostname)
    if not override:
        return HTMLResponse('<div class="alert alert-error">Override not found</div>')
    customers_data = await db.load_customers()
    all_hostnames = sorted(s.hostname for s in flatten_servers(customers_data))
    return templates.TemplateResponse(request, "admin/_cost_override_form.html", {
        "override": override, "editing": True,
        "all_hostnames": all_hostnames,
        "csrf_token": _get_csrf_token(request),
    })


@router.get("/cost-overrides/new", response_class=HTMLResponse)
async def cost_override_new_form(request: Request, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    customers_data = await db.load_customers()
    all_hostnames = sorted(s.hostname for s in flatten_servers(customers_data))
    return templates.TemplateResponse(request, "admin/_cost_override_form.html", {
        "override": None, "editing": False,
        "all_hostnames": all_hostnames,
        "csrf_token": _get_csrf_token(request),
    })


@router.delete("/cost-overrides/{hostname}", response_class=HTMLResponse)
async def delete_cost_override(request: Request, hostname: str, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_cost_override(hostname)
    ctx = await _tab_context(request, "cost_overrides", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Cost override removed. Applied on next sync.", "type": "success"}})
    return resp
