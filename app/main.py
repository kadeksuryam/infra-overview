from __future__ import annotations

import logging
import os
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.admin.routes import router as admin_router
from app.api.routes import router as api_router
from app.config import load_config_from_env
from app.crypto import Crypto
from app.db import Database
from app.helpers import get_client_ip
from app.scheduler import Scheduler
from app.web.routes import router as web_router

# Configurable log level
_log_level = getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO)
logging.basicConfig(level=_log_level, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# --- Rate limiter constants ---
LOGIN_RATE_LIMIT = int(os.environ.get("LOGIN_RATE_LIMIT", "5"))
LOGIN_RATE_WINDOW = int(os.environ.get("LOGIN_RATE_WINDOW", "60"))
API_RATE_LIMIT = int(os.environ.get("API_RATE_LIMIT", "60"))
API_RATE_WINDOW = int(os.environ.get("API_RATE_WINDOW", "60"))
_RATE_LIMITER_CLEANUP_INTERVAL = 300  # seconds between stale entry cleanup
_RATE_LIMITER_MAX_ENTRIES = 10000  # max tracked IPs before forced cleanup


class RateLimiter:
    """Simple in-memory sliding-window rate limiter by client IP.

    Note: This is per-process only. In multi-worker deployments,
    each worker has independent limits. Use Redis-backed rate limiting
    for distributed deployments.
    """

    def __init__(self, max_requests: int = 10, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._requests: dict[str, list[float]] = defaultdict(list)
        self._last_cleanup = time.monotonic()

    def is_allowed(self, key: str) -> bool:
        now = time.monotonic()
        window_start = now - self.window_seconds

        # Periodic cleanup of stale entries
        if (now - self._last_cleanup > _RATE_LIMITER_CLEANUP_INTERVAL
                or len(self._requests) > _RATE_LIMITER_MAX_ENTRIES):
            self._cleanup(window_start)
            self._last_cleanup = now

        # Prune old entries for this key
        self._requests[key] = [t for t in self._requests[key] if t > window_start]
        if len(self._requests[key]) >= self.max_requests:
            return False
        self._requests[key].append(now)
        return True

    def _cleanup(self, window_start: float) -> None:
        """Remove keys with no recent requests."""
        stale = [k for k, v in self._requests.items() if not v or v[-1] < window_start]
        for k in stale:
            del self._requests[k]


ADMIN_RATE_LIMIT = int(os.environ.get("ADMIN_RATE_LIMIT", "30"))
ADMIN_RATE_WINDOW = int(os.environ.get("ADMIN_RATE_WINDOW", "60"))

_login_limiter = RateLimiter(max_requests=LOGIN_RATE_LIMIT, window_seconds=LOGIN_RATE_WINDOW)
_api_limiter = RateLimiter(max_requests=API_RATE_LIMIT, window_seconds=API_RATE_WINDOW)
_admin_limiter = RateLimiter(max_requests=ADMIN_RATE_LIMIT, window_seconds=ADMIN_RATE_WINDOW)


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_config_from_env()

    # Warn if no auth password configured
    if not os.environ.get("OVERVIEW_AUTH_PASSWORD"):
        logger.warning(
            "OVERVIEW_AUTH_PASSWORD is not set. The application is running WITHOUT authentication. "
            "Set this variable for production deployments."
        )

    dsn = config.database_url or config.database_path
    db = Database(dsn)
    await db.connect()
    app.state.db = db
    app.state.config = config

    # Crypto for encrypting API keys
    # In production (auth enabled), require an explicit encryption key
    is_production = bool(os.environ.get("OVERVIEW_AUTH_PASSWORD"))
    crypto = Crypto(require_key=is_production)
    app.state.crypto = crypto

    # Start background scheduler
    scheduler = Scheduler(config, db, crypto)
    app.state.scheduler = scheduler
    scheduler.start()

    yield

    await scheduler.stop()
    await db.close()


app = FastAPI(title="Infrastructure Overview", lifespan=lifespan)

# CORS configuration
_cors_origins = os.environ.get("CORS_ORIGINS", "").strip()
if _cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in _cors_origins.split(",")],
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "X-CSRF-Token"],
    )

app.mount("/static", StaticFiles(directory="app/static"), name="static")


# Security headers middleware
@app.middleware("http")
async def security_headers_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # Generate a per-request CSP nonce for inline scripts/styles
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        f"connect-src 'self'; frame-ancestors 'none'"
    )
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains; preload"
    return response


# Auth + rate limiting middleware
@app.middleware("http")
async def auth_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    client_ip = get_client_ip(request)
    path = request.url.path

    # Rate limit login endpoint
    if path == "/login" and request.method == "POST":
        if not _login_limiter.is_allowed(client_ip):
            logger.warning("Login rate limit exceeded for %s", client_ip)
            return JSONResponse({"detail": "Too many login attempts. Try again later."}, status_code=429)

    # Rate limit API endpoints
    if path.startswith("/api/"):
        if not _api_limiter.is_allowed(client_ip):
            return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)

    # Rate limit admin endpoints
    if path.startswith("/admin/") and request.method in ("POST", "PUT", "DELETE"):
        if not _admin_limiter.is_allowed(client_ip):
            return JSONResponse({"detail": "Too many admin requests. Try again later."}, status_code=429)

    password = os.environ.get("OVERVIEW_AUTH_PASSWORD")
    if not password:
        return await call_next(request)

    # Public paths — no auth required
    if path in ("/login", "/api/v1/health"):
        return await call_next(request)
    # Static assets / favicon
    if path.startswith("/static/") or path == "/favicon.ico":
        return await call_next(request)

    # Bearer token (API clients)
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        token = auth[7:].strip()
        if token and secrets.compare_digest(token, password):
            return await call_next(request)
        logger.warning("auth.bearer_failed ip=%s path=%s", client_ip, path)

    # Session cookie
    session_cookie = request.cookies.get("session")
    if session_cookie:
        crypto = getattr(request.app.state, "crypto", None)
        if crypto and crypto.verify_session_token(session_cookie):
            # Check server-side revocation
            db = getattr(request.app.state, "db", None)
            if db:
                token_hash = crypto.session_token_hash(session_cookie)
                if await db.is_session_revoked(token_hash):
                    logger.info("auth.session_revoked ip=%s path=%s", client_ip, path)
                else:
                    return await call_next(request)
            else:
                return await call_next(request)
        logger.info("auth.session_invalid ip=%s path=%s", client_ip, path)

    # Not authenticated — HTMX gets a redirect header
    if request.headers.get("HX-Request"):
        return Response(status_code=401, headers={"HX-Redirect": "/login"})

    # Browser gets a redirect to login page
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        return RedirectResponse(url="/login", status_code=302)

    # API clients get a 401 JSON
    return JSONResponse({"detail": "Authentication required"}, status_code=401)


# CSRF validation middleware for state-changing requests
@app.middleware("http")
async def csrf_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    # Only enforce on POST/PUT/DELETE from browser forms (not API Bearer auth)
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return await call_next(request)

    # Skip for API endpoints using Bearer auth
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        return await call_next(request)

    # Skip if no auth is configured (development mode)
    password = os.environ.get("OVERVIEW_AUTH_PASSWORD")
    if not password:
        return await call_next(request)

    # Skip for login and logout
    if request.url.path in ("/login", "/logout"):
        return await call_next(request)

    # Validate CSRF token via X-CSRF-Token header.
    # We intentionally do NOT read the form body here — doing so in middleware
    # consumes the request stream and breaks downstream route handlers.
    crypto = getattr(request.app.state, "crypto", None)
    if not crypto:
        return await call_next(request)

    header_token = request.headers.get("X-CSRF-Token", "")
    if not header_token or not crypto.verify_csrf_token(header_token):
        logger.warning("CSRF validation failed for %s %s", request.method, request.url.path)
        if request.headers.get("HX-Request"):
            return Response(
                content='<div class="alert alert-error">Session expired. Please refresh the page.</div>',
                status_code=403,
                media_type="text/html",
            )
        return JSONResponse({"detail": "CSRF token missing or invalid"}, status_code=403)

    return await call_next(request)


app.include_router(api_router)
app.include_router(admin_router)
app.include_router(web_router)
