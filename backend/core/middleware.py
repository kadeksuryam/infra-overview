"""Security headers + CORS middleware — mirror of the legacy FastAPI equivalents."""
from __future__ import annotations

import os
import secrets
from typing import Callable

from django.http import HttpRequest, HttpResponse


class SecurityHeadersMiddleware:
    """Attach a CSP nonce per request + standard security headers."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        nonce = secrets.token_urlsafe(16)
        request.csp_nonce = nonce  # type: ignore[attr-defined]

        response = self.get_response(request)

        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault(
            "Content-Security-Policy",
            (
                f"default-src 'self'; script-src 'self' 'nonce-{nonce}'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'; frame-ancestors 'none'"
            ),
        )
        if request.is_secure():
            response.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains; preload",
            )
        return response


# ---------------------------------------------------------------------------
# CORS middleware — mirror of the legacy FastAPI CORSMiddleware setup.
# ---------------------------------------------------------------------------
#
# Same env-var contract as the legacy app: a comma-separated CORS_ORIGINS
# list. Empty means CORS is disabled (and the SPA is served same-origin
# by Django, so most deployments don't need it).
#
# When configured, allows credentials and the same methods + headers as the
# legacy: GET/POST/PUT/DELETE + Authorization, X-CSRFToken, Content-Type.

_ALLOWED_METHODS = "GET, POST, PUT, DELETE, OPTIONS"
_ALLOWED_HEADERS = "Authorization, X-CSRFToken, Content-Type"


def _allowed_origins() -> set[str]:
    # Platform injects CORS_ALLOWED_ORIGINS; legacy uses CORS_ORIGINS.
    raw = (
        os.environ.get("CORS_ORIGINS", "")
        or os.environ.get("CORS_ALLOWED_ORIGINS", "")
    ).strip()
    if not raw:
        return set()
    return {o.strip() for o in raw.split(",") if o.strip()}


class CorsMiddleware:
    """Tiny CORS middleware — no extra dependency required.

    Mirrors the legacy FastAPI `CORSMiddleware(allow_origins=..., allow_credentials=True)`
    setup. Only adds headers when the request's `Origin` matches the allow-list.
    Handles preflight `OPTIONS` requests inline (returns 200 without invoking
    downstream views).
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        allowed = _allowed_origins()
        origin = request.META.get("HTTP_ORIGIN", "")

        # Preflight: short-circuit before auth/CSRF middlewares run
        if (
            request.method == "OPTIONS"
            and origin
            and origin in allowed
            and "HTTP_ACCESS_CONTROL_REQUEST_METHOD" in request.META
        ):
            response = HttpResponse(status=200)
            response["Access-Control-Allow-Origin"] = origin
            response["Vary"] = "Origin"
            response["Access-Control-Allow-Credentials"] = "true"
            response["Access-Control-Allow-Methods"] = _ALLOWED_METHODS
            response["Access-Control-Allow-Headers"] = request.META.get(
                "HTTP_ACCESS_CONTROL_REQUEST_HEADERS", _ALLOWED_HEADERS
            )
            response["Access-Control-Max-Age"] = "600"
            return response

        response = self.get_response(request)

        if origin and origin in allowed:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Credentials"] = "true"
            existing_vary = response.get("Vary", "")
            if "Origin" not in existing_vary.split(", "):
                response["Vary"] = (
                    f"{existing_vary}, Origin" if existing_vary else "Origin"
                )

        return response
