"""Django settings for the Infrastructure Overview backend.

All runtime configuration comes from environment variables — the same names
the legacy FastAPI app used, so existing .env files keep working.
"""
from __future__ import annotations

import logging
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# Core Django settings
# ---------------------------------------------------------------------------
# Platform injects ENVIRONMENT=production; legacy uses DJANGO_DEBUG.
_env = os.environ.get("ENVIRONMENT", "")
DEBUG = (
    _env != "production"
    if _env
    else os.environ.get("DJANGO_DEBUG", "false").lower() in ("1", "true", "yes")
)


def _is_serving_requests() -> bool:
    """True when we're actually handling HTTP requests (runserver, gunicorn,
    uvicorn). Management commands like `migrate` and `shell` return False
    so they don't fail on missing SECRET_KEY."""
    # sys.argv[0] is the full path to the entry-point script for
    # gunicorn/uvicorn, so check for substring match on the basename.
    entry = os.path.basename(sys.argv[0]) if sys.argv else ""
    if "gunicorn" in entry or "uvicorn" in entry:
        return True
    return "runserver" in sys.argv


# SECRET_KEY must be stable across container restarts and across replicas —
# otherwise CSRF tokens and signed cookies issued by one process break on
# the next. In production we require it explicitly; for management commands
# and tests we fall back to a process-random value.
# Platform injects SECRET_KEY; legacy uses DJANGO_SECRET_KEY.
SECRET_KEY = (
    os.environ.get("SECRET_KEY", "")
    or os.environ.get("DJANGO_SECRET_KEY", "")
)
if not SECRET_KEY:
    if not DEBUG and _is_serving_requests():
        sys.stderr.write(
            "SECRET_KEY (or DJANGO_SECRET_KEY) must be set in production. "
            "Generate one with: python -c 'import secrets; print(secrets.token_urlsafe(64))'\n"
        )
        sys.exit(1)
    SECRET_KEY = secrets.token_urlsafe(48)

# Platform injects ALLOWED_HOSTS; legacy uses DJANGO_ALLOWED_HOSTS.
ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get(
        "ALLOWED_HOSTS", os.environ.get("DJANGO_ALLOWED_HOSTS", "*")
    ).split(",")
    if h.strip()
]

# Do NOT append trailing slashes to URLs — Prometheus polls
# /api/probe-targets/http_2xx with no slash and a redirect would break it.
APPEND_SLASH = False


INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    # Local apps
    "core",
    "inventory",
    "admin_panel",
    "providers",
    "connectors",
    "scheduler",
    "health",
    "analytics",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # CORS must run before SessionMiddleware/CSRF so preflight OPTIONS
    # requests can short-circuit without going through auth.
    "core.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "core.middleware.SecurityHeadersMiddleware",
]

ROOT_URLCONF = "overview.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "overview" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "overview.wsgi.application"
ASGI_APPLICATION = "overview.asgi.application"


# ---------------------------------------------------------------------------
# Database — Postgres is required (matches legacy `app/main.py:131`).
# Parsed from DATABASE_URL to avoid a dj-database-url dependency. During
# `manage.py check` when no DB is configured we allow a dummy backend so the
# check command doesn't crash — every real command (migrate, runserver,
# shell, test) will fail loudly if DATABASE_URL is unset.
# ---------------------------------------------------------------------------
def _parse_database_url(url: str) -> dict:
    parsed = urlparse(url)
    if parsed.scheme not in ("postgres", "postgresql"):
        raise RuntimeError(
            f"DATABASE_URL must be a PostgreSQL DSN (got scheme={parsed.scheme!r}). "
            "Example: postgresql://user:pass@host:5432/dbname"
        )
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": (parsed.path or "/").lstrip("/") or "postgres",
        "USER": parsed.username or "",
        "PASSWORD": parsed.password or "",
        "HOST": parsed.hostname or "",
        "PORT": str(parsed.port or ""),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {},
    }


_database_url = os.environ.get("DATABASE_URL", "")
if _database_url:
    DATABASES = {"default": _parse_database_url(_database_url)}
else:
    # Dummy backend so `manage.py check` succeeds in bare shells. Any command
    # that actually touches the DB (migrate, runserver, test) will fail with
    # "DATABASE_URL is required" via the sys.exit() below when invoked.
    DATABASES = {"default": {"ENGINE": "django.db.backends.dummy"}}
    if any(
        cmd in sys.argv
        for cmd in ("runserver", "migrate", "makemigrations", "test", "shell", "dbshell")
    ):
        sys.stderr.write(
            "DATABASE_URL is required. Set it to a PostgreSQL connection string.\n"
        )
        sys.exit(1)


# ---------------------------------------------------------------------------
# Auth / sessions / CSRF
# ---------------------------------------------------------------------------
AUTH_PASSWORD_VALIDATORS: list[dict] = []

# React reads the csrftoken cookie via document.cookie and echoes it in
# X-CSRFToken, so the cookie must not be HttpOnly.
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 86_400  # match legacy 24h session TTL

# Trust the Vite dev origin for CSRF when running split dev servers.
# Platform may inject CSRF_TRUSTED_ORIGINS and/or FRONTEND_URL.
CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get(
        "CSRF_TRUSTED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if o.strip()
]
_frontend_url = os.environ.get("FRONTEND_URL", "")
if _frontend_url and _frontend_url not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(_frontend_url)

# Disable Django's login URL redirect — the SPA owns /login.
LOGIN_URL = "/login"


# ---------------------------------------------------------------------------
# Static files — nginx serves the frontend; Django only needs collectstatic
# for the DRF browsable API + admin panel (if ever enabled).
# ---------------------------------------------------------------------------
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"


# ---------------------------------------------------------------------------
# REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "core.auth.InternalServiceAuthentication",
        "core.auth.BearerTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.LegacyEnvelopePagination",
    "PAGE_SIZE": 50,
    "DEFAULT_THROTTLE_CLASSES": [
        "core.throttling.ApiRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "api": f"{os.environ.get('API_RATE_LIMIT', '60')}/min",
        "login": f"{os.environ.get('LOGIN_RATE_LIMIT', '5')}/min",
        "admin": f"{os.environ.get('ADMIN_RATE_LIMIT', '30')}/min",
    },
    "UNAUTHENTICATED_USER": None,
}


# ---------------------------------------------------------------------------
# Logging — mirror legacy LOG_LEVEL / LOG_FORMAT.
# ---------------------------------------------------------------------------
_log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
_log_format = os.environ.get("LOG_FORMAT", "text").lower()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "text": {
            "format": "%(asctime)s %(name)s %(levelname)s %(message)s",
        },
        "json": {
            "()": "core.logging.JsonFormatter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json" if _log_format == "json" else "text",
        },
    },
    "root": {"handlers": ["console"], "level": _log_level},
    "loggers": {
        "django": {"handlers": ["console"], "level": _log_level, "propagate": False},
    },
}

logging.getLogger(__name__).debug("settings loaded: DEBUG=%s", DEBUG)


# ---------------------------------------------------------------------------
# Internationalization
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
