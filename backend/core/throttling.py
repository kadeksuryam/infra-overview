"""Per-endpoint throttle classes, scoped via REST_FRAMEWORK throttle rates."""
from __future__ import annotations

from rest_framework.throttling import SimpleRateThrottle


class _IPBasedThrottle(SimpleRateThrottle):
    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class ApiRateThrottle(_IPBasedThrottle):
    scope = "api"


class LoginRateThrottle(_IPBasedThrottle):
    scope = "login"


class AdminRateThrottle(_IPBasedThrottle):
    scope = "admin"
