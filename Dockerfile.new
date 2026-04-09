# Multi-stage build for the new Django + React stack.
#
# Stage 1: build the Vite SPA into static assets.
# Stage 2: install the Django backend and copy the SPA build into
#          backend/static/spa/ where Django serves it as the catch-all.
#
# This file becomes the canonical Dockerfile in Phase 14 (old one removed).

# ---------------------------------------------------------------------------
# Stage 1: frontend build
# ---------------------------------------------------------------------------
FROM node:20-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2: Django backend
# ---------------------------------------------------------------------------
FROM python:3.12-slim
LABEL maintainer="infra-overview" \
      description="Infrastructure overview dashboard (Django + React)"

RUN apt-get update && \
    apt-get install -y --no-install-recommends git openssh-client && \
    rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/pyproject.toml backend/
RUN pip install --no-cache-dir \
    "django>=5.1,<5.2" \
    "djangorestframework>=3.15" \
    "psycopg[binary]>=3.2" \
    "httpx>=0.27" \
    "cryptography>=43" \
    "pyyaml>=6.0" \
    "python-dateutil>=2.9" \
    "pydantic>=2.7" \
    "gunicorn>=22"

COPY backend/ backend/
COPY --from=frontend /build/dist /app/backend/static/spa

RUN useradd -r -s /bin/false overview && \
    mkdir -p /app/.ssh /app/backend/data /app/backend/staticfiles && \
    chown -R overview:overview /app

USER overview
WORKDIR /app/backend

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8080/api/v1/health')" || exit 1

# Default command runs the web server. The scheduler service overrides
# this to call `manage.py run_scheduler` in a loop.
CMD ["gunicorn", "overview.wsgi", "--bind", "0.0.0.0:8080", "--workers", "2", "--access-logfile", "-"]
