# Plan 02: Backup Status Connector

## Context

The same workspace contains `db-backup/`, a Python backup tool that stores backups on S3 and SSH backends. Currently there's no visibility into whether backups are running successfully or have gone stale. A stale backup discovered after a disaster is the worst scenario. This connector checks backup recency and size from storage backends.

## Goal

A connector that checks configured backup storage locations for latest backup timestamps and sizes, alerting when backups are stale or suspiciously small. Results appear as `HealthStatus` entries per server.

## Design

### New Config Model

In `app/config.py`, add to `ConnectorsConfig`:

```python
@dataclass
class BackupEndpoint:
    hostname: str              # server hostname this backup belongs to
    name: str                  # e.g. "postgres-planville"
    type: str                  # "s3" or "ssh"
    # S3 fields
    bucket: str | None = None
    prefix: str | None = None  # e.g. "backups/planville/postgres/"
    endpoint_url: str | None = None
    region: str | None = None
    # SSH fields
    ssh_host: str | None = None
    ssh_path: str | None = None
    ssh_user: str = "backup"
    ssh_port: int = 22

@dataclass
class BackupCheckConfig:
    enabled: bool = False
    endpoints: list[BackupEndpoint] = field(default_factory=list)
    stale_warning_hours: int = 26    # warn if latest backup older than this
    stale_critical_hours: int = 50   # critical if older than this
    min_size_bytes: int = 1024       # suspicious if backup smaller than this
    # S3 credentials (shared across all S3 endpoints)
    aws_access_key_id_env: str = ""
    aws_secret_access_key_env: str = ""
```

### New Connector: `app/connectors/backup_check.py`

Implements `Connector` ABC.

**S3 check logic:**
- Use `httpx` to call S3 ListObjectsV2 API (avoid adding boto3 dependency)
- Alternatively, if `boto3` is acceptable as optional dependency, use it directly
- List objects under prefix, find most recent by `LastModified`
- Check age and size against thresholds

**SSH check logic (optional, can defer):**
- Use `asyncio.create_subprocess_exec` to run `ssh` + `ls -lt --time-style=iso` on remote path
- Parse output to find latest file and its size
- This is simpler and safer than paramiko — uses system SSH with agent/key auth

**Health status mapping:**
- Backup <stale_warning_hours old and >min_size → `"up"`, name: `"Backup: {name}"`
- Backup between warning and critical → `"degraded"`
- Backup >stale_critical_hours or <min_size → `"down"`
- Cannot reach storage → `"down"` with error message

### Registration

In `app/connectors/__init__.py`:
```python
if config.backup_check.enabled and config.backup_check.endpoints:
    connectors.append(BackupCheckConnector(config.backup_check))
```

### Admin UI

Add `backup_check` section to `app/web/templates/admin/_connector_form.html`:
- Stale warning hours (number, default 26)
- Stale critical hours (number, default 50)
- Min size bytes (number, default 1024)
- AWS credentials env var names (text inputs)
- Dynamic endpoint rows: hostname, name, type (select: s3/ssh), bucket, prefix, ssh_host, ssh_path

### Dashboard Display

Results show as `HealthStatus` entries in existing health checks table on `server.html`. Source: `"backup_check"`.

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/connectors/backup_check.py` | **Create** — new connector |
| `app/config.py` | **Modify** — add `BackupCheckConfig`, `BackupEndpoint`, wire into `ConnectorsConfig` |
| `app/connectors/__init__.py` | **Modify** — register in factory |
| `app/web/templates/admin/_connector_form.html` | **Modify** — add backup_check form |
| `app/admin/routes.py` | **Modify** — handle backup_check save |
| `tests/test_backup_check_connector.py` | **Create** — unit tests |

## Dependencies

- **S3 via httpx:** No new dependency (httpx already used). Requires implementing AWS Signature V4 signing — nontrivial but doable. Alternatively, add `boto3` as optional dependency.
- **Recommended approach:** Use `boto3` for S3 — it's the standard, well-tested, and avoids reimplementing auth. Add as optional: `pip install infra-overview[backup]`.
- **SSH:** No new dependency — uses system `ssh` binary via subprocess.

## Testing

1. **Unit tests:** Mock S3 responses (via respx for httpx or moto for boto3):
   - Recent large backup → "up"
   - 30-hour-old backup → "degraded"
   - 3-day-old backup → "down"
   - Tiny backup (<1KB) → "down"
   - Unreachable bucket → "down" with error
   - SSH endpoint (mock subprocess) with same scenarios
2. **Integration:** Wire into scheduler test fixtures
3. **Manual:** Point at a real S3 bucket with backups, verify dashboard shows status
