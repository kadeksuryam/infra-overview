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
from app.admin.validation import validate_external_service
from app.db import Database

logger = logging.getLogger(__name__)
router = APIRouter()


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

    _trigger_background_sync(request)
    ctx = await _tab_context(request, "external_services", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Service saved. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp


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
    _trigger_background_sync(request)
    ctx = await _tab_context(request, "external_services", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Service deleted. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp
