# Infrastructure Overview

Multi-provider infrastructure dashboard. Discovers servers from Hetzner Cloud, Hetzner Robot, and Cloudflare, collects metrics via Prometheus, tracks health via blackbox_exporter probes, and shows costs across all resources.

## Features

- **Multi-provider discovery** — Hetzner Cloud, Hetzner Robot (dedicated/auction), Cloudflare (zones, domains, R2, Workers, Pages)
- **Prometheus metrics** — CPU, RAM, disk, network, containers (via node_exporter + cAdvisor)
- **Health monitoring** — blackbox_exporter probes (HTTP/TCP/ICMP) with uptime % tracking and incident detection
- **Cost tracking** — auto-detected from providers + manual cost overrides
- **Probe targets API** — `GET /api/probe-targets/{module}` serves Prometheus `http_sd_configs`
- **Admin UI** — manage providers, customers, probe targets, cost overrides, external services
- **Optimization suggestions** — right-sizing recommendations based on utilization trends

## Tech stack

- **Backend**: Django 5.1 + DRF, sync httpx providers/connectors, PostgreSQL, Fernet encryption
- **Frontend**: Vite + React 18 + TypeScript + Tailwind CSS + TanStack Query + React Router
- **Worker**: `manage.py run_scheduler` in a sleep loop (no Celery/Redis needed)

## Deploy (service-handler platform)

Push to the platform's Gitea. The `service.yaml` tells the platform everything it needs — backend on port 8000, frontend via nginx on port 80, worker running the scheduler loop.

## Local development

**Terminal 1 — Postgres:**
```bash
docker run --rm -d --name infra-db \
  -e POSTGRES_USER=overview -e POSTGRES_PASSWORD=overview -e POSTGRES_DB=overview \
  -p 5441:5432 postgres:16-alpine
```

**Terminal 2 — Backend:**
```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

export DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview'
export SECRET_KEY='dev-secret'
export OVERVIEW_AUTH_PASSWORD='dev'

python manage.py migrate
python manage.py runserver 0.0.0.0:8000
```

**Terminal 3 — Frontend:**
```bash
cd frontend
npm install
npm run dev    # http://localhost:3000, proxies /api → :8000
```

Open http://localhost:3000, log in with password `dev`.

## Running tests

```bash
# Backend (213 tests, needs Postgres)
cd backend
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
python -m pytest

# Frontend (25 tests)
cd frontend
npm test
```

## Project structure

```
service.yaml              Platform manifest
backend/
├── Dockerfile            Production image (gunicorn, port 8000)
├── Dockerfile.dev        Dev image (deps only, code mounted)
├── requirements.txt
├── manage.py
├── overview/             Django project (settings, urls, wsgi)
├── core/                 Auth, crypto, helpers, middleware, pagination
├── inventory/            Customer/Server models + DRF views
├── admin_panel/          Admin CRUD endpoints
├── providers/            Hetzner Cloud/Robot/Cloudflare (sync httpx)
├── connectors/           Prometheus, Uptime Kuma, healthcheck, hostcfg
├── scheduler/            run_scheduler command + probe-targets endpoint
├── health/               HealthTracker + repositories
├── analytics/            Forecaster, optimizer, cached repositories
└── tests/
frontend/
├── Dockerfile            Production image (node build → nginx)
├── Dockerfile.dev        Dev image (node deps only)
├── nginx.conf            SPA fallback + /api proxy to backend
├── vite.config.ts
├── src/
│   ├── App.tsx
│   ├── api/              Fetch client + TanStack Query hooks
│   ├── components/       Layout, Gauge, StatusDot, Toast, ErrorBoundary
│   ├── hooks/            useAuth, useTheme
│   ├── pages/            Dashboard, Customer, Server, Optimizations, Login, Settings/*
│   └── types/
└── tests/
```

## Configuration

All via environment variables. The platform injects `DATABASE_URL`, `SECRET_KEY`, `ALLOWED_HOSTS`, `ENVIRONMENT`, `IS_INTERNAL_SERVICE` automatically.

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes | PostgreSQL connection string |
| `SECRET_KEY` | Yes (prod) | Django signing key |
| `OVERVIEW_AUTH_PASSWORD` | Yes (external) | Dashboard login password |
| `ENCRYPTION_KEY` | Yes (prod) | Fernet key for encrypting provider credentials at rest |
| `POLL_INTERVAL_SECONDS` | No | Scheduler interval (default: 300s) |
| `IS_INTERNAL_SERVICE` | No | `true` for platform internal auth via X-Auth-* headers |
| `INFRA_REPO_URL` | No | Git repo for hostcfg/WireGuard peer discovery |
