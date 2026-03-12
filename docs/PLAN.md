# Infrastructure Overview — Plan

## Phase 1.5: Admin UI with Provider Management

### Goal

Add a web-based admin settings page where users can:
1. **Add/remove cloud provider connections** (Hetzner Cloud, Hetzner Robot) with API keys entered via the UI
2. **Test connectivity** before saving
3. **Auto-fetch** all servers/resources once connected
4. **Manage customers, static hosts, and external services** from the UI instead of only config.yaml

### Architecture

#### Secrets Storage

API keys are encrypted at rest using **Fernet symmetric encryption** (`cryptography` library).
- Encryption key loaded from `ENCRYPTION_KEY` env var, or auto-generated and persisted to `data/.encryption_key`
- Credentials stored as encrypted JSON blobs in SQLite `admin_providers` table
- Decryption only happens in-memory when the scheduler needs to call provider APIs

#### DB Schema (admin tables)

```sql
admin_providers        — type, name, encrypted credentials, sync status
admin_customers        — name, slug, projects (JSON array)
admin_static_hosts     — hostname, project, environment, provider, ip
admin_external_services — project, platform, name, description, url, cost
```

#### Provider Credential Fields

| Provider Type | Credential Fields |
|--------------|------------------|
| `hetzner_cloud` | `token` |
| `hetzner_robot` | `username`, `password` |

#### Data Flow

1. User adds a provider via admin UI → credentials encrypted → stored in DB
2. User clicks "Test Connection" → backend makes lightweight API call → shows result
3. Scheduler runs → loads providers from both config.yaml AND admin DB → merges
4. Discovery runs → servers/resources fetched → admin_providers sync status updated
5. Dashboard shows all discovered infrastructure

#### UI Flow

```
/admin/settings
├── Providers tab
│   ├── [+ Add Provider] → form with type selector + credential fields
│   ├── [Test Connection] → validates credentials against real API
│   ├── List: type, name, status, server count, last sync, [Edit] [Delete]
│   └── [Sync Now] → triggers immediate scheduler run
├── Customers tab
│   ├── [+ Add Customer] → name, slug, projects
│   └── List with [Edit] [Delete]
├── Static Hosts tab
│   ├── [+ Add Host] → hostname, project, env, provider, IP
│   └── List with [Edit] [Delete]
└── External Services tab
    ├── [+ Add Service] → project, platform, name, description, url, cost
    └── List with [Edit] [Delete]
```

#### New Files

- `app/crypto.py` — Fernet encrypt/decrypt helpers
- `app/admin/__init__.py` + `app/admin/routes.py` — Admin CRUD routes
- `app/web/templates/admin/` — Settings page + section partials
- `tests/test_crypto.py` + `tests/test_admin.py`

#### Modified Files

- `app/db.py` — Admin tables + CRUD methods
- `app/providers/hetzner_cloud.py` — Accept direct token + test_connection()
- `app/providers/hetzner_robot.py` — Accept direct credentials + test_connection()
- `app/main.py` — Include admin router, create Crypto instance
- `app/scheduler.py` — Load admin providers from DB, update sync status
- `app/web/templates/base.html` — Settings link in header + form CSS
- `requirements.txt` — Add `cryptography`

### Security

- API keys never displayed in plaintext after storage (edit form shows placeholder)
- Fernet encryption uses AES-128-CBC + HMAC-SHA256
- Encryption key stored outside the database (env var or file)
- Admin routes protected by existing auth middleware (OVERVIEW_AUTH_PASSWORD)
- Test connection endpoint validates credentials without storing them
