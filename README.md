# Infrastructure Overview

Multi-provider infrastructure dashboard. Discovers servers from Hetzner Cloud, Hetzner Robot, and Cloudflare, collects metrics via Prometheus, tracks health via blackbox_exporter probes, and shows costs across all resources.

## Features

- **Multi-provider discovery** — Hetzner Cloud, Hetzner Robot (dedicated/auction), Cloudflare (zones, domains, R2, Workers, Pages)
- **Prometheus metrics** — CPU, RAM, disk, network, containers (via node_exporter + cAdvisor)
- **Health monitoring** — blackbox_exporter probes (HTTP/TCP/ICMP) configured from the admin UI, with uptime % tracking and incident detection
- **Cost tracking** — auto-detected from providers + manual cost overrides for auction servers
- **Probe targets API** — `GET /api/probe-targets/{module}` serves Prometheus `http_sd_configs` for blackbox_exporter
- **Multi-customer/project** — organize servers by customer and project
- **Admin UI** — manage providers, customers, probe targets, cost overrides, external services
- **Optimization suggestions** — right-sizing recommendations based on utilization trends

## Tech stack

- **Backend**: Django 5.1 + Django REST Framework, sync `httpx.Client` for providers/connectors, Postgres via psycopg 3, Fernet at-rest encryption.
- **Frontend**: Vite + React 18 + TypeScript + Tailwind CSS + TanStack Query + React Router.
- **Scheduler**: a `manage.py run_scheduler` management command driven by a sleep loop in a sidecar container; uses a Postgres advisory lock so multi-replica deployments don't double-collect.
- **Auth**: Django session cookie + CSRF for the SPA, plus a bearer-token mode (`Authorization: Bearer $OVERVIEW_AUTH_PASSWORD`) for API clients and Prometheus.

## Quick start (Docker)

```bash
cp .env.example .env
# Edit .env — set DATABASE_URL, OVERVIEW_AUTH_PASSWORD, ENCRYPTION_KEY
docker compose up --build -d
# Dashboard: http://localhost:8080
```

### Migrating an existing deployment (legacy FastAPI → this stack)

The Django models map 1:1 onto the legacy table names, so the same Postgres
volume can be reused.

**Step 1 — preserve your encryption key.** The legacy app encrypted provider
credentials with a Fernet key, either via the `ENCRYPTION_KEY` env var or an
auto-generated file at `data/.encryption_key`. **If you don't migrate that
key, every stored credential becomes unreadable, and the next scheduler
cycle will overwrite your customer cache with empty data.** Either:

- Copy the legacy `data/.encryption_key` file to `backend/data/.encryption_key`
  inside the container (mount via a volume), OR
- Read it once and put its contents in `.env` as `ENCRYPTION_KEY=<value>`

**Step 2 — run migrations against the existing volume:**

```bash
# Mark the legacy tables as already created (they match Django's models 1:1)
docker compose exec backend python manage.py migrate --fake-initial

# Convert legacy TEXT timestamp columns to TIMESTAMPTZ in place. This is
# idempotent — safe on fresh deploys (no-op) and on legacy deploys
# (one-time data conversion via Postgres' column::timestamptz cast).
docker compose exec backend python manage.py migrate inventory
```

After that, regular `docker compose up` works normally.

The compose stack runs three services:

| Service | Description |
|---|---|
| `db` | PostgreSQL 16 |
| `backend` | Gunicorn serving Django + the built React SPA on port 8080 |
| `scheduler` | Same image, runs `manage.py run_scheduler` in a `POLL_INTERVAL_SECONDS` sleep loop |

## Local development

### Backend

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install 'django>=5.1,<5.2' 'djangorestframework>=3.15' \
    'psycopg[binary]>=3.2' 'httpx>=0.27' 'cryptography>=43' 'pyyaml>=6.0' \
    'python-dateutil>=2.9' 'pydantic>=2.7' 'gunicorn>=22' \
    pytest pytest-django respx

DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD='dev-password' \
.venv/bin/python manage.py migrate

DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD='dev-password' \
.venv/bin/python manage.py runserver 0.0.0.0:8000

# Run tests (200+, all green)
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
.venv/bin/python -m pytest

# Trigger a one-shot collection cycle
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD='dev-password' \
.venv/bin/python manage.py run_scheduler
```

### Frontend

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxies /api -> :8000)
npm test             # vitest
npm run build        # writes dist/, served by Django in production
```

The Vite dev server proxies `/api`, `/login`, `/logout` to Django on `:8000`,
so the browser sees same-origin → Django session cookies + CSRF work without
CORS gymnastics.

## Configuration

All configuration is via environment variables (see `.env.example`):

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `OVERVIEW_AUTH_PASSWORD` | Yes (prod) | Dashboard login password |
| `ENCRYPTION_KEY` | Yes (prod) | Fernet key (or comma-separated list for rotation) for encrypting API keys at rest |
| `POLL_INTERVAL_SECONDS` | No | Sync interval (default: 300s) |
| `INFRA_REPO_URL` | No | Git repo for hostcfg/WireGuard peer discovery |
| `LOG_LEVEL` | No | INFO (default), DEBUG, WARNING, ERROR |
| `LOG_FORMAT` | No | text (default) or json |
| `LOGIN_RATE_LIMIT` | No | Login attempts per minute per IP (default: 5) |
| `API_RATE_LIMIT` | No | API requests per minute per IP (default: 60) |
| `ADMIN_RATE_LIMIT` | No | Admin requests per minute per IP (default: 30) |

Providers, customers, probe targets, static hosts, external services, and
cost overrides are all managed through the admin UI at `/settings`.

## Health monitoring architecture

```
Admin UI (probe targets)
    ↓
GET /api/probe-targets/{module}  ←  Prometheus (http_sd_configs, every 30s)
    ↓
blackbox_exporter (HTTP/TCP/ICMP probes)
    ↓
Prometheus (probe_success, probe_duration_seconds)
    ↓
ProbeCollector (reads from Prometheus)
    ↓
HealthTracker (history, uptime %, incidents)
    ↓
Dashboard server detail page
```

## Project structure

```
backend/                       Django + DRF backend
├── manage.py
├── overview/                  Django project package (settings, urls, wsgi/asgi)
├── core/                      crypto, auth, pagination, throttling, middleware, helpers
├── inventory/                 Customer/Server/Resource models, repositories, DRF views
├── admin_panel/               Admin DB models + DRF CRUD endpoints
├── providers/                 Hetzner Cloud, Hetzner Robot, Cloudflare (sync httpx)
├── connectors/                Prometheus, Uptime Kuma, healthcheck, hostcfg, blackbox probe
├── scheduler/                 run_scheduler mgmt command + cycle runner + probe-targets endpoint
├── health/                    HealthTracker + repositories
├── analytics/                 forecaster, optimizer, cached repositories
└── tests/                     pytest-django (200+ tests against real Postgres)

frontend/                      Vite + React + TypeScript SPA
├── index.html
├── vite.config.ts             dev proxy to Django on :8000
├── src/
│   ├── App.tsx, main.tsx, router
│   ├── api/                   fetch client + TanStack Query hooks + DTO types
│   ├── components/            Layout, Gauge, StatusDot, …
│   ├── hooks/                 useAuth, useTheme
│   ├── pages/                 Dashboard, CustomerDetail, ServerDetail, Optimizations,
│   │                          Login, NotFound, settings/{Customers,Providers,Misc}
│   └── lib/                   format helpers
└── tests/                     vitest

scripts/api_parity.sh          Optional jq diff against an older deployment
docker-compose.yml             db + backend + scheduler
Dockerfile                     Multi-stage: node:20 builds dist/ → python:3.12 serves
```
