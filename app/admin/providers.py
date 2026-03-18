from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.admin.helpers import (
    _escape_html,
    _extract_credentials,
    _get_crypto,
    _get_csrf_token,
    _get_customers_list,
    _get_db,
    _render_form_error,
    _render_tab,
    _sync_single_provider,
    _tab_context,
    _trigger_background_sync,
    require_admin_auth,
    templates,
)
from app.admin.validation import validate_provider
from app.crypto import Crypto
from app.db import Database
from app.providers import _PROVIDER_TYPES

logger = logging.getLogger(__name__)
router = APIRouter()


# --- Settings page ---

@router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request, tab: str = "providers", db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    if tab not in _VALID_TABS:
        tab = "providers"
    ctx = await _tab_context(request, tab, db, crypto=crypto)
    return templates.TemplateResponse(request, "admin/settings.html", ctx)


_VALID_TABS = frozenset({"providers", "customers", "static_hosts", "external_services", "server_types", "cost_overrides"})


@router.get("/tab/{tab_name}", response_class=HTMLResponse)
async def admin_tab(request: Request, tab_name: str, db: Database = Depends(_get_db), crypto: Crypto = Depends(_get_crypto), _auth: None = Depends(require_admin_auth)):
    if tab_name not in _VALID_TABS:
        tab_name = "providers"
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
    _trigger_background_sync(request)

    ctx = await _tab_context(request, "providers", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Provider saved. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp


@router.delete("/providers/{provider_id}", response_class=HTMLResponse)
async def delete_provider(request: Request, provider_id: int, db: Database = Depends(_get_db), _auth: None = Depends(require_admin_auth)):
    await db.delete_admin_provider(provider_id)
    _trigger_background_sync(request)
    ctx = await _tab_context(request, "providers", db)
    resp = _render_tab(request, ctx)
    resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Provider deleted. Syncing data...", "type": "success"}, "syncStarted": True})
    return resp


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
    except Exception:  # catch-all: prevent leaking internal errors to UI from arbitrary provider types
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
        from app.api.routes import invalidate_customer_cache
        invalidate_customer_cache()
        task = asyncio.create_task(scheduler.run_once())
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() and t.exception() else None)
        resp = HTMLResponse('<div class="alert alert-success">Sync started. Dashboard will update automatically.</div>')
        resp.headers["HX-Trigger"] = json.dumps({"showToast": {"message": "Syncing...", "type": "success"}, "syncStarted": True})
        return resp
    return HTMLResponse('<div class="alert alert-error">Scheduler not available</div>')
