"""Login / logout / CSRF bootstrap for the React SPA.

This is the new design (the legacy app served HTML templates from FastAPI):

- `POST /login`         JSON `{password}` → 200 + Django session cookie + csrftoken cookie
- `POST /logout`        clears the session, returns 204
- `GET /api/v1/auth/csrf` issues a CSRF token cookie + returns it in the body

We use a singleton `admin` Django user as the session subject. There is no
real user table — the legacy app had a single shared password.
"""
from __future__ import annotations

import json
import logging
import os
import secrets

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

logger = logging.getLogger(__name__)

_ADMIN_USERNAME = "admin"


def _get_or_create_admin_user() -> User:
    user, created = User.objects.get_or_create(
        username=_ADMIN_USERNAME, defaults={"is_staff": False, "is_superuser": False}
    )
    if created:
        # Set an unusable password — auth flows go through OVERVIEW_AUTH_PASSWORD,
        # not Django's password machinery.
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user


@csrf_exempt
@require_POST
def login_view(request: HttpRequest) -> HttpResponse:
    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"detail": "Invalid JSON"}, status=400)

    password_input = str(body.get("password", ""))
    expected = os.environ.get("OVERVIEW_AUTH_PASSWORD", "")
    client_ip = request.META.get("REMOTE_ADDR", "?")

    if not expected or not secrets.compare_digest(password_input, expected):
        logger.warning("auth.login_failed ip=%s", client_ip)
        return JsonResponse({"detail": "Invalid password"}, status=401)

    user = _get_or_create_admin_user()
    user.backend = "django.contrib.auth.backends.ModelBackend"
    login(request, user)
    logger.info("auth.login_success ip=%s", client_ip)

    csrf_token = get_token(request)
    return JsonResponse({"ok": True, "csrfToken": csrf_token})


@require_POST
def logout_view(request: HttpRequest) -> HttpResponse:
    logout(request)
    return HttpResponse(status=204)


@ensure_csrf_cookie
@require_GET
def csrf_view(request: HttpRequest) -> JsonResponse:
    """Bootstrap a CSRF token. The SPA hits this once on load so the
    csrftoken cookie is set; subsequent state-changing fetches echo it via
    X-CSRFToken (Django's default header)."""
    return JsonResponse({"csrfToken": get_token(request)})
