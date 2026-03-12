# Plan 06: Notification & Alerting System

## Context

The dashboard shows current state, but nobody's staring at it 24/7. When a server goes down, a cert expires, or a backup goes stale, the team should be notified immediately. This adds outbound notifications triggered by state changes detected during collection runs.

## Goal

A post-reconciliation hook that compares current state to previous state and sends alerts to configured channels (Slack webhook, email via SMTP, or generic webhook). Alert on: server status changes, health check failures, new optimization suggestions, collection errors.

## Design

### Alert Types

```python
class AlertType(str, Enum):
    SERVER_DOWN = "server_down"
    SERVER_RECOVERED = "server_recovered"
    HEALTH_CHECK_FAILED = "health_check_failed"
    HEALTH_CHECK_RECOVERED = "health_check_recovered"
    CERT_EXPIRING = "cert_expiring"          # if Plan 01 implemented
    BACKUP_STALE = "backup_stale"            # if Plan 02 implemented
    COLLECTION_FAILED = "collection_failed"
    OPTIMIZATION_NEW = "optimization_new"
    CAPACITY_WARNING = "capacity_warning"     # if Plan 05 implemented
```

### Config Model

In `app/config.py`:

```python
@dataclass
class SlackNotificationConfig:
    webhook_url: str
    channel: str | None = None   # override default channel

@dataclass
class EmailNotificationConfig:
    smtp_host: str
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password_env: str = ""  # resolved from env
    from_address: str = ""
    to_addresses: list[str] = field(default_factory=list)
    use_tls: bool = True

@dataclass
class WebhookNotificationConfig:
    url: str
    headers: dict[str, str] = field(default_factory=dict)

@dataclass
class NotificationConfig:
    enabled: bool = False
    slack: SlackNotificationConfig | None = None
    email: EmailNotificationConfig | None = None
    webhook: WebhookNotificationConfig | None = None
    # Which alert types to send (empty = all)
    alert_types: list[str] = field(default_factory=list)
    # Cooldown: don't re-alert for same issue within N minutes
    cooldown_minutes: int = 60
```

### New Module: `app/notifications.py`

```python
@dataclass
class Alert:
    type: AlertType
    severity: str          # "info", "warning", "critical"
    title: str             # e.g. "Server web01 is DOWN"
    message: str           # detailed description
    hostname: str | None
    timestamp: datetime

class Notifier:
    def __init__(self, config: NotificationConfig, db: Database):
        self.config = config
        self.db = db
        self._senders: list[AlertSender] = []
        # Build sender list from config

    async def check_and_notify(
        self,
        current_customers: list[Customer],
        previous_customers: list[Customer],
        collection_errors: list[str],
    ) -> None:
        alerts = self._detect_changes(current_customers, previous_customers)
        if collection_errors:
            alerts.append(Alert(type=AlertType.COLLECTION_FAILED, ...))
        filtered = self._apply_cooldown(alerts)
        for alert in filtered:
            await self._send(alert)

    def _detect_changes(self, current, previous) -> list[Alert]:
        # Compare server statuses
        # Compare health check statuses
        # Detect new optimization suggestions
        # Return list of Alert objects
```

### Alert Senders

```python
class AlertSender(ABC):
    async def send(self, alert: Alert) -> None: ...

class SlackSender(AlertSender):
    # POST to webhook_url with formatted message block
    # Use Slack block kit for rich formatting

class EmailSender(AlertSender):
    # Use aiosmtplib or stdlib email + asyncio subprocess for sendmail
    # HTML email with alert details

class WebhookSender(AlertSender):
    # POST JSON payload to configured URL
    # Include alert type, severity, title, message, timestamp
```

### Cooldown / Deduplication

Store sent alerts in DB table `sent_alerts`:
```sql
CREATE TABLE IF NOT EXISTS sent_alerts (
    alert_key TEXT PRIMARY KEY,  -- e.g. "server_down:web01"
    sent_at TEXT NOT NULL,
    alert_type TEXT NOT NULL
);
```

Before sending, check if same `alert_key` was sent within `cooldown_minutes`. Prune old entries during `prune_stale_cache()`.

### Scheduler Integration

In `app/scheduler.py`, after `store_customers()`:

```python
if merged_config.notifications.enabled:
    previous = await self.db.load_customers()  # load before storing new
    # ... store new customers ...
    notifier = Notifier(merged_config.notifications, self.db)
    await notifier.check_and_notify(customers, previous, errors)
```

Note: Need to load previous customers **before** storing current ones, so reorder slightly.

### Admin UI

Add notification settings to admin panel:
- Enable/disable toggle
- Slack webhook URL (password field)
- Email SMTP settings
- Alert type checkboxes
- Cooldown minutes
- Test notification button (sends a test alert)

### Recovery Alerts

Important: send "recovered" alerts when a previously-down server/check comes back up. This prevents alert fatigue — people need to know when issues resolve.

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/notifications.py` | **Create** — alert detection, senders, cooldown |
| `app/config.py` | **Modify** — add `NotificationConfig` and sub-configs |
| `app/db/_schema.py` | **Modify** — add `sent_alerts` table |
| `app/db/_notifications.py` | **Create** — DB mixin for alert cooldown tracking |
| `app/db/_database.py` | **Modify** — include NotificationsMixin |
| `app/scheduler.py` | **Modify** — integrate notifier after reconciliation |
| `app/web/templates/admin/_notification_form.html` | **Create** — admin form |
| `app/admin/routes.py` | **Modify** — handle notification config save + test |
| `tests/test_notifications.py` | **Create** — unit tests |

## Dependencies

- **Slack:** No new dependency — just httpx POST to webhook URL
- **Email:** Use `aiosmtplib` (add as optional dependency) or stdlib `smtplib` in thread executor
- **Webhook:** No new dependency — httpx POST

## Testing

1. **Unit tests:**
   - State diff detection: server up→down generates SERVER_DOWN alert
   - Server down→up generates SERVER_RECOVERED alert
   - Health check status change detection
   - Cooldown: same alert within window → suppressed
   - Cooldown: same alert after window → sent again
   - Slack message formatting
   - Email message formatting
   - Webhook payload structure
   - Alert type filtering (only send configured types)
2. **Integration:** Mock webhook endpoint, run scheduler with state changes, verify alerts sent
3. **Manual:** Configure Slack webhook, take a health check endpoint offline, verify Slack message received
