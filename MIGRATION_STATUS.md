# React + Django Migration Status

The repo is mid-migration from FastAPI/Jinja/HTMX to **Django + DRF (backend)
+ React + TypeScript + Vite (frontend)**. The plan lives at
`~/.claude/plans/polished-foraging-hartmanis.md`.

## What's done

| Phase | Description | Status |
|---|---|---|
| 0 | Branch + baseline (485 legacy tests collected) | ✅ |
| 1 | `backend/` Django scaffold (Django 5.1, DRF, custom auth/throttle/pagination, security headers, JSON logger) | ✅ |
| 2 | 14 Django models mirroring `app/db/_schema.py` 1:1; verified against real Postgres | ✅ |
| 3 | Pure-module ports (forecaster, optimizer, reconciler, helpers, retry, Pydantic DTOs) + tests | ✅ |
| 4 | Provider ports — Hetzner Cloud, Hetzner Robot, Cloudflare — sync `httpx.Client`, pricing math preserved | ✅ |
| 5 | Connector ports — probe, uptime_kuma, healthcheck, prometheus, hostcfg | ✅ |
| 6 | Repository layer — replaces 14 asyncpg mixins with Django ORM functions, crypto at the boundary | ✅ |
| 7 | DRF API — every `/api/v1/*` route, CSV export, bearer auth, login/logout/CSRF, **probe-targets contract preserved** | ✅ |
| 8 | Sync scheduler — `manage.py run_scheduler` mgmt cmd, `ThreadPoolExecutor` parallelism, advisory lock | ✅ |
| 9 | Admin CRUD JSON API for the React settings UI (6 entity types + provider test/sync) | ✅ |
| 10 | `frontend/` Vite + React + TS + Tailwind + TanStack Query + React Router | ✅ |
| 11 | Frontend pages: Login, Dashboard, Customer detail, Server detail, Optimizations, Settings (6 tabs), 404 | ✅ |
| 12 | `Dockerfile.new` (multi-stage frontend→backend), `docker-compose.new.yml` (db + backend + scheduler), SPA catch-all in Django urls | ✅ |
| 13 | **Parity verification** — `scripts/api_parity.sh` ready; needs the user to run both apps side-by-side | ⏸ user action |
| 14 | Cutover cleanup — delete `app/`, `tests/`, `Dockerfile`, `docker-compose.yml`, `run_local.py`, `requirements.txt` | ⏸ user-gated |

## Test status

- **Backend (`cd backend && pytest`)**: **117 / 117 passing** against the real
  project Postgres container (`infra-overview-db-1` on 127.0.0.1:5441).
- **Frontend (`cd frontend && npm test`)**: **9 / 9 passing**.
- **Frontend build (`cd frontend && npm run build`)**: clean. ~75 KB gzipped JS bundle.
- **Legacy backend (`python -m pytest tests/`)**: untouched, still 485 tests.

## How to run the new stack locally

### 1. Backend (Django + DRF)

```bash
cd backend
python3.12 -m venv .venv
.venv/bin/pip install -U pip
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

# Run tests
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
.venv/bin/python -m pytest tests/

# Trigger a one-shot scheduler cycle
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD='dev-password' \
.venv/bin/python manage.py run_scheduler
```

### 2. Frontend (Vite dev server)

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxies /api -> :8000)
npm test
npm run build        # writes dist/ which becomes Django's static/spa/
```

The Vite dev server proxies `/api`, `/login`, `/logout` to Django on `:8000`,
so the browser sees same-origin: session cookies + CSRF just work.

### 3. Production-style Docker stack

```bash
docker compose -f docker-compose.new.yml up --build
# http://localhost:8080 — Django serves the built SPA
```

## Phase 13 — parity verification (TODO for the user)

Both apps share a Postgres connection contract; you can run them side-by-side
on different ports and diff JSON responses.

```bash
# Terminal 1: legacy FastAPI
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD=dev-password \
python run_local.py     # serves :8080

# Terminal 2: new Django
cd backend
DATABASE_URL='postgresql://overview:overview@127.0.0.1:5441/overview' \
OVERVIEW_AUTH_PASSWORD=dev-password \
.venv/bin/python manage.py runserver 0.0.0.0:8000

# Terminal 3: parity diff
OLD_BASE=http://localhost:8080 \
NEW_BASE=http://localhost:8000 \
OVERVIEW_AUTH_PASSWORD=dev-password \
./scripts/api_parity.sh
```

The script diffs each `/api/v1/*` and `/api/probe-targets/*` endpoint with
`jq -S` (sorted keys) so envelope/key-order differences don't pollute the
diff. Exits non-zero on the first mismatch.

### Manual checklist (ticks before Phase 14)

- [ ] All API parity diffs are clean
- [ ] Login/logout flow works in the React app via `npm run dev`
- [ ] Dashboard shows real customer data
- [ ] Drill into a customer page → matches the legacy page
- [ ] Drill into a server page → CPU/RAM gauges, health, trends, containers all render
- [ ] Optimizations page filter chips work
- [ ] Settings → each of the 6 tabs supports add + delete (server-types is read-only)
- [ ] CSV export downloads with correct column order
- [ ] `/api/probe-targets/http_2xx` returns the same JSON shape as legacy
- [ ] `docker compose -f docker-compose.new.yml up --build` boots cleanly
- [ ] One full scheduler cycle has run successfully against real provider credentials

## Phase 14 — when ready

Once the checklist is green, delete the legacy stack in a single commit:

```bash
git rm -r app/ tests/
git rm Dockerfile docker-compose.yml run_local.py requirements.txt requirements-dev.txt pyproject.toml
mv Dockerfile.new Dockerfile
mv docker-compose.new.yml docker-compose.yml
git add -A
git commit -m "Remove legacy FastAPI stack after React+Django parity verified"
```

Update README to point only at the new stack.

## Known follow-ups (not blocking parity)

- The 1083 lines of legacy provider unit tests aren't fully ported — current
  smoke tests cover happy paths, error paths, and pricing math; the
  exhaustive R2/Cloudflare USD→EUR coverage should be ported before final
  cutover for safety.
- The legacy `tests/test_db.py` is replaced by the smaller
  `backend/tests/test_repositories.py` which covers the contracts but not
  every edge case; expand if you discover regressions.
- The frontend doesn't yet have a global command palette (Cmd+K) — the
  legacy `main.js` had one and it's a nice-to-have.
- Toast notifications: legacy `showToast` event is referenced from mutations
  but no global toast provider is wired in yet.
- Domain-normalised inventory: currently the `customers` table stores a JSON
  blob per slug (mirroring legacy). Phase 14+ could normalise into proper
  relational tables if needed.
