"""DRF authentication classes.

Three authentication modes, tried in order:

1. `InternalServiceAuthentication` — `X-Auth-User` header set by
   Traefik ForwardAuth. Only active when `IS_INTERNAL_SERVICE=true`.
   Returns a real Django User looked up/created by handler_user_id.

2. `BearerTokenAuthentication` — `Authorization: Bearer <password>`
   compared against `OVERVIEW_AUTH_PASSWORD`. For API clients and
   Prometheus. Returns a synthetic user.

3. DRF's built-in `SessionAuthentication` — for the React SPA.
   Django session cookie + CSRF.

Each authenticator returns `None` on a miss so DRF tries the next one.
"""
from __future__ import annotations

import logging
import os
import secrets

from django.contrib.auth.models import AnonymousUser
from rest_framework.authentication import BaseAuthentication

logger = logging.getLogger(__name__)


_IS_INTERNAL = os.environ.get("IS_INTERNAL_SERVICE", "false").lower() in (
    "true",
    "1",
    "yes",
)


class InternalServiceAuthentication(BaseAuthentication):
    """Authenticate via X-Auth-User header (set by Traefik ForwardAuth).

    Only active when IS_INTERNAL_SERVICE=true. When false, returns None
    immediately so the next authenticator (Bearer / Session) takes over.
    """

    def authenticate(self, request):
        if not _IS_INTERNAL:
            return None

        handler_user_id = request.META.get("HTTP_X_AUTH_USER")
        if not handler_user_id:
            return None

        try:
            handler_id = int(handler_user_id)
        except (ValueError, TypeError):
            return None

        from django.contrib.auth.models import User

        username = f"handler_{handler_id}"
        user, created = User.objects.update_or_create(
            username=username,
            defaults={
                "email": request.META.get("HTTP_X_AUTH_EMAIL", "") or "",
                "first_name": request.META.get("HTTP_X_AUTH_FIRST_NAME", "") or "",
                "last_name": request.META.get("HTTP_X_AUTH_LAST_NAME", "") or "",
                "is_active": True,
            },
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])

        return (user, None)

    def authenticate_header(self, request) -> str:
        # DRF uses the FIRST authenticator's header for 401 responses.
        # Without this, unauthenticated requests get 403 instead of 401.
        return 'Bearer realm="api"'


class _BearerUser(AnonymousUser):
    """Synthetic authenticated user for bearer-token clients.

    We intentionally do not create a real Django user — the legacy app had a
    single shared password, not a user table. Downstream code only needs
    `.is_authenticated` to be True.
    """

    @property
    def is_authenticated(self) -> bool:  # type: ignore[override]
        return True

    def __str__(self) -> str:
        return "bearer-client"


class BearerTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if not auth_header.startswith(f"{self.keyword} "):
            return None  # Let the next authenticator try.

        token = auth_header[len(self.keyword) + 1 :].strip()
        password = os.environ.get("OVERVIEW_AUTH_PASSWORD", "")
        if not password:
            # No password configured — legacy behaviour: allow through.
            return (_BearerUser(), None)

        if token and secrets.compare_digest(token, password):
            return (_BearerUser(), None)

        # Wrong bearer — log and fall through to the next authenticator.
        # Legacy auth_middleware did the same: a bad Bearer header didn't
        # short-circuit the session cookie check.
        logger.warning(
            "auth.bearer_failed ip=%s path=%s",
            request.META.get("REMOTE_ADDR", "?"),
            request.path,
        )
        return None

    def authenticate_header(self, request) -> str:
        return f'{self.keyword} realm="api"'
