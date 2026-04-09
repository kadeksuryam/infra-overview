"""DRF authentication classes.

Two authentication modes, matching the legacy FastAPI behaviour:

1. `BearerTokenAuthentication` — `Authorization: Bearer <password>` compared
   against `OVERVIEW_AUTH_PASSWORD` using `secrets.compare_digest`. Used by
   API clients and the Prometheus scraper. Returns a synthetic user.

2. DRF's built-in `SessionAuthentication` — for the React SPA. Django's
   session middleware validates the cookie; CSRF is enforced by
   `CsrfViewMiddleware` globally and by DRF for session-authenticated
   mutating requests.

Bearer auth that fails returns `None` (not `AuthenticationFailed`) so DRF
moves on to the next authenticator — matches the legacy fall-through where
a request with a wrong `Authorization` header but a valid session cookie
was still allowed in.
"""
from __future__ import annotations

import logging
import os
import secrets

from django.contrib.auth.models import AnonymousUser
from rest_framework.authentication import BaseAuthentication

logger = logging.getLogger(__name__)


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
