# Plan 01: DNS/SSL Certificate Monitor Connector

## Context

Servers host customer domains with TLS certificates that expire silently. An expired cert causes immediate downtime and browser warnings. Currently there's no visibility into certificate expiry dates or DNS resolution health. This connector adds proactive monitoring using only outbound HTTPS — no agents needed.

## Goal

A new connector that checks SSL certificate expiry and DNS resolution for configured domains, surfacing results as `HealthStatus` entries on the server detail page.

## Design

### New Config Model

In `app/config.py`, add to `ConnectorsConfig`:

```python
@dataclass
class CertCheckEndpoint:
    hostname: str        # server hostname this domain belongs to
    domain: str          # e.g. "planville.de"
    port: int = 443

@dataclass
class CertCheckConfig:
    enabled: bool = False
    endpoints: list[CertCheckEndpoint] = field(default_factory=list)
    warning_days: int = 14    # warn when cert expires within N days
    critical_days: int = 7    # critical when cert expires within N days
```

### New Connector: `app/connectors/cert_check.py`

Implements `Connector` ABC from `app/connectors/base.py`.

**Core logic:**
1. `can_handle(server)` — returns True if any endpoints match `server.hostname`
2. `collect(server)` — for each matching domain:
   - Open raw SSL socket via `asyncio.open_connection()` + `ssl` stdlib
   - Extract certificate using `ssl.SSLSocket.getpeercert()`
   - Parse `notAfter` date to compute days until expiry
   - Resolve domain DNS via `asyncio.get_event_loop().getaddrinfo()`
   - Return `HealthStatus` entries:
     - source: `"cert_check"`
     - status: `"up"` if >warning_days, `"degraded"` if >critical_days, `"down"` if expired/unreachable
     - name: `"SSL: {domain}"` and `"DNS: {domain}"`
     - response_time_ms: connection time

**Dependencies:** None new — uses `ssl` and `asyncio` from stdlib. The `cryptography` package (already a dependency) can be used as fallback for cert parsing if needed.

### Registration

In `app/connectors/__init__.py`, add:
```python
if config.cert_check.enabled and config.cert_check.endpoints:
    connectors.append(CertCheckConnector(config.cert_check))
```

### Admin UI

Add `cert_check` section to `app/web/templates/admin/_connector_form.html`:
- Warning days (number input, default 14)
- Critical days (number input, default 7)
- Dynamic endpoint rows: hostname (text), domain (text), port (number, default 443)

Save/load via `app/db/_connectors.py` (existing pattern — JSON config blob).

### Dashboard Display

No template changes needed — cert/DNS results appear as `HealthStatus` entries in the existing health checks table on `server.html`. The `source` column shows "cert_check" and status shows colored up/degraded/down badges.

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/connectors/cert_check.py` | **Create** — new connector |
| `app/config.py` | **Modify** — add `CertCheckConfig`, `CertCheckEndpoint`, wire into `ConnectorsConfig` |
| `app/connectors/__init__.py` | **Modify** — register connector in factory |
| `app/web/templates/admin/_connector_form.html` | **Modify** — add cert_check form section |
| `app/admin/routes.py` | **Modify** — handle cert_check connector save (parse endpoints) |
| `tests/test_cert_check_connector.py` | **Create** — unit tests |

## Testing

1. **Unit tests:** Mock `asyncio.open_connection` and `getaddrinfo` to test:
   - Valid cert with >30 days → status "up"
   - Cert expiring in 10 days → status "degraded"
   - Cert expiring in 3 days → status "down"
   - Expired cert → status "down"
   - DNS resolution failure → status "down"
   - Connection timeout → status "down" with error
   - `can_handle` filtering by hostname
2. **Integration:** Add cert_check config to `tests/conftest.py` fixtures, verify it flows through scheduler
3. **Manual:** Configure a real domain endpoint, run collection, check server detail page
