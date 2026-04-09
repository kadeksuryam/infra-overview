"""Login / logout / CSRF bootstrap for the React SPA.

- `POST /login`           JSON `{password}` → 200 + Django session cookie + csrftoken cookie
                          throttled at LOGIN_RATE_LIMIT/min via DRF
- `POST /logout`          clears the session, returns 204
- `GET /api/v1/auth/csrf` issues a CSRF token cookie + returns it in the body

We use a singleton `admin` Django user as the session subject — the legacy
app had a single shared password, not a user table.
"""
from __future__ import annotations

import logging
import os
import secrets

from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from core.throttling import LoginRateThrottle

logger = logging.getLogger(__name__)

_ADMIN_USERNAME = "admin"


def _get_or_create_admin_user() -> User:
    user, created = User.objects.get_or_create(
        username=_ADMIN_USERNAME,
        defaults={"is_staff": False, "is_superuser": False},
    )
    if created:
        # Auth flows through OVERVIEW_AUTH_PASSWORD, not Django's password machinery.
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginRateThrottle])
def login_view(request: Request) -> Response:
    body = request.data or {}
    password_input = str(body.get("password", ""))
    expected = os.environ.get("OVERVIEW_AUTH_PASSWORD", "")
    client_ip = request.META.get("REMOTE_ADDR", "?")

    if not expected or not secrets.compare_digest(password_input, expected):
        logger.warning("auth.login_failed ip=%s", client_ip)
        return Response({"detail": "Invalid password"}, status=401)

    user = _get_or_create_admin_user()
    user.backend = "django.contrib.auth.backends.ModelBackend"
    # `request._request` is the underlying Django HttpRequest — login() needs it
    login(request._request, user)
    logger.info("auth.login_success ip=%s", client_ip)

    return Response({"ok": True, "csrfToken": get_token(request._request)})


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def logout_view(request: Request) -> Response:
    logout(request._request)
    return Response(status=204)


@ensure_csrf_cookie
@require_GET
def csrf_view(request) -> JsonResponse:
    """Bootstrap a CSRF token. The SPA hits this once on load so the
    csrftoken cookie is set; subsequent state-changing fetches echo it via
    X-CSRFToken (Django's default header)."""
    return JsonResponse({"csrfToken": get_token(request)})
