from __future__ import annotations

import asyncio
import html
import json
import logging
import os
import secrets
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.config import ProviderConfig
from app.crypto import Crypto
from app.db import Database
from app.helpers import country_flag
from app.providers import create_provider, _PROVIDER_TYPES

logger = logging.getLogger(__name__)
_TEMPLATES_DIR = str(Path(__file__).resolve().parent.parent / "web" / "templates")
templates = Jinja2Templates(directory=_TEMPLATES_DIR)
templates.env.filters["country_flag"] = country_flag
from app.web.routes import _ASSET_VERSIONS
templates.env.globals["asset_v"] = _ASSET_VERSIONS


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
            # Fail closed: deny access if DB is unavailable for revocation check
            db = getattr(request.app.state, "db", None)
            if db:
                token_hash = crypto.session_token_hash(session_cookie)
                if not await db.is_session_revoked(token_hash):
                    return
            else:
                logger.warning("admin auth: DB unavailable, denying session-based access")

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
    elif tab == "cost_overrides":
        ctx["cost_overrides"] = await db.list_cost_overrides()
        # Load all known hostnames for the dropdown
        from app.helpers import flatten_servers
        customers_data = await db.load_customers()
        ctx["all_hostnames"] = sorted(s.hostname for s in flatten_servers(customers_data))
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


def _render_form_error(request: Request, template: str, error: str, **ctx) -> HTMLResponse:
    """Return a form fragment with an error banner. Used for inline HTMX error display."""
    ctx["error"] = error
    ctx["csrf_token"] = _get_csrf_token(request)
    return templates.TemplateResponse(request, template, ctx)


def _safe_int(value: str, default: int) -> int:
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


def _trigger_background_sync(request: Request) -> None:
    """Fire-and-forget a full collection run after admin changes."""
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        from app.api.routes import invalidate_customer_cache
        invalidate_customer_cache()
        task = asyncio.create_task(scheduler.run_once())
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() and t.exception() else None)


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

    instance = None
    try:
        creds = json.loads(crypto.decrypt(raw["credentials"]))
        config = ProviderConfig(type=raw["type"], name=raw["name"], extras=creds)
        instance = create_provider(config)
        servers = await instance.discover_servers()
        await db.update_admin_provider_sync(provider_name, len(servers), "ok")
    except Exception as e:  # catch-all: decrypt, provider creation, and discovery can raise varied errors
        logger.error("Failed to sync provider %s: %s", provider_name, e)
        await db.update_admin_provider_sync(provider_name, 0, "error", "Discovery failed — check provider credentials and connectivity")
    finally:
        if instance:
            try:
                await instance.close()
            except Exception:
                pass
