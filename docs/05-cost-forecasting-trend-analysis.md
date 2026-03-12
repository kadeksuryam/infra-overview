# Plan 05: Cost Forecasting & Trend Analysis

## Context

The optimizer detects servers that are currently over/under-provisioned based on 7d/30d utilization snapshots from Prometheus. But it doesn't answer "when will this server run out of RAM?" or "is CPU usage trending up?". This feature adds trend detection and capacity forecasting by querying Prometheus for weekly historical data points, computing linear regression, and projecting when servers will hit capacity limits.

**Key design choice:** Prometheus is already the time series store — we query it for weekly data points rather than building our own `utilization_history` table. We only store the computed forecast results in SQLite.

## Implementation

### 1. New Model: `TrendResult`

**File:** `app/models.py`

Add after `OptimizationSuggestion`:

```python
class TrendResult(BaseModel):
    hostname: str
    metric: str                          # "cpu" or "ram"
    current_percent: float               # latest value
    weekly_change_percent: float         # slope: positive = growing
    projected_days_to_threshold: int | None  # days until hitting threshold (None if flat/decreasing)
    severity: str                        # "info", "warning", "critical"
    message: str                         # human-readable, e.g. "RAM growing ~3%/week, projected to hit 90% in 5 weeks"
```

### 2. New Module: `app/forecaster.py`

Pure computation — no I/O, easily testable.

```python
from app.models import TrendResult

THRESHOLD = 90.0  # alert when projected to hit this %

def compute_trends(
    weekly_data: dict[str, list[tuple[int, float]]],
    # hostname -> [(week_offset, avg_percent), ...] where week_offset 0 = most recent
    metric: str,  # "cpu" or "ram"
    min_data_points: int = 4,
) -> list[TrendResult]:
    results = []
    for hostname, points in weekly_data.items():
        if len(points) < min_data_points:
            continue
        slope, intercept = _linear_regression(points)
        current = points[-1][1]  # most recent data point

        # slope is in percent-per-week
        weekly_change = round(slope, 2)

        # Project days to threshold
        projected_days = None
        if slope > 0 and current < THRESHOLD:
            weeks_to_threshold = (THRESHOLD - current) / slope
            projected_days = int(weeks_to_threshold * 7)

        # Classify severity
        if projected_days is not None and projected_days <= 14:
            severity = "critical"
        elif projected_days is not None and projected_days <= 42:  # 6 weeks
            severity = "warning"
        elif slope > 1.0 and current > 50:
            severity = "info"
        else:
            continue  # not interesting — skip

        message = _build_message(metric, weekly_change, current, projected_days)
        results.append(TrendResult(
            hostname=hostname,
            metric=metric,
            current_percent=round(current, 1),
            weekly_change_percent=weekly_change,
            projected_days_to_threshold=projected_days,
            severity=severity,
            message=message,
        ))
    return results


def _linear_regression(points: list[tuple[int, float]]) -> tuple[float, float]:
    """Simple least-squares linear regression. Returns (slope, intercept)."""
    n = len(points)
    sum_x = sum(p[0] for p in points)
    sum_y = sum(p[1] for p in points)
    sum_xy = sum(p[0] * p[1] for p in points)
    sum_x2 = sum(p[0] ** 2 for p in points)
    denom = n * sum_x2 - sum_x ** 2
    if denom == 0:
        return 0.0, sum_y / n if n else 0.0
    slope = (n * sum_xy - sum_x * sum_y) / denom
    intercept = (sum_y - slope * sum_x) / n
    return slope, intercept


def _build_message(metric: str, weekly_change: float, current: float, projected_days: int | None) -> str:
    label = "CPU" if metric == "cpu" else "RAM"
    direction = "growing" if weekly_change > 0 else "shrinking"
    msg = f"{label} at {current:.0f}%, {direction} ~{abs(weekly_change):.1f}%/week"
    if projected_days is not None:
        weeks = projected_days // 7
        msg += f". Projected to hit {THRESHOLD:.0f}% in ~{weeks} week{'s' if weeks != 1 else ''}"
    return msg
```

**No dependencies** — uses only stdlib math via manual computation. No numpy needed.

### 3. Prometheus Queries for Weekly Data Points

**File:** `app/metrics/prometheus.py`

Add a new method `collect_weekly_trends()` to `PrometheusClient`:

```python
async def collect_weekly_trends(
    self, servers: list[Server], weeks: int = 12,
) -> dict[str, dict[str, list[tuple[int, float]]]]:
    """Query Prometheus for weekly average CPU/RAM over the past N weeks.

    Returns: {hostname: {"cpu": [(0, 45.2), (1, 46.1), ...], "ram": [...]}}
    where index 0 = oldest week, N-1 = most recent week.
    """
```

**PromQL queries** (using `avg_over_time` with 1-week steps):

For CPU weekly averages over 12 weeks:
```
avg by(instance) (avg_over_time(
    (100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100))
[1w])) [12w:1w]
```

This uses Prometheus **subquery syntax** `[12w:1w]` — evaluate the inner expression over a 12-week range with 1-week step, giving us 12 data points per instance.

Alternatively, use the `/api/v1/query_range` endpoint:
```
GET /api/v1/query_range?query=<expr>&start=<12w_ago>&end=<now>&step=1w
```

**Recommendation:** Use `query_range` — it's simpler, more portable across Prometheus versions, and returns timestamped data points directly.

```python
async def collect_weekly_trends(self, servers, weeks=12):
    if not self.config.url:
        return {}

    ip_to_host = {}
    for s in servers:
        for ip in (s.ip_public, s.ip_private, s.ip_wireguard):
            if ip:
                ip_to_host[ip] = s.hostname

    now = datetime.now(timezone.utc)
    start = now - timedelta(weeks=weeks)
    step = "1w"

    trend_queries = {
        "cpu": '100 - (avg by(instance) (rate(node_cpu_seconds_total{mode="idle"}[1h])) * 100)',
        "ram": '(1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100',
    }

    result = {}  # hostname -> {"cpu": [...], "ram": [...]}

    async with httpx.AsyncClient(timeout=self.config.timeout_seconds) as client:
        for metric_name, query in trend_queries.items():
            try:
                resp = await client.get(
                    f"{self.config.url}/api/v1/query_range",
                    params={
                        "query": f"avg_over_time(({query})[1w:])",
                        "start": start.timestamp(),
                        "end": now.timestamp(),
                        "step": step,
                    },
                    headers=self._headers(),
                )
                resp.raise_for_status()
                data = resp.json()
                if data.get("status") != "success":
                    continue

                for item in data.get("data", {}).get("result", []):
                    instance = item.get("metric", {}).get("instance", "")
                    hostname = ip_to_host.get(_instance_ip(instance))
                    if not hostname:
                        continue
                    values = item.get("values", [])
                    # values = [[timestamp, "value_str"], ...]
                    points = []
                    for i, (ts, val_str) in enumerate(values):
                        try:
                            v = float(val_str)
                            if v == v and v != float("inf"):  # skip NaN/Inf
                                points.append((i, v))
                        except (ValueError, TypeError):
                            continue
                    if points:
                        result.setdefault(hostname, {})[metric_name] = points
            except Exception:
                logger.warning("Trend query %s failed", metric_name, exc_info=True)

    return result
```

### 4. Database: Cache Trend Results

**File:** `app/db/_cache.py`

Add methods to the existing `CacheMixin` (no new mixin file needed):

```python
async def store_trends(self, trends: list[TrendResult]) -> None:
    """Cache trend results (replace all)."""
    if not self._db:
        return
    now = _utc_now()
    await self._db.execute("DELETE FROM cached_trends")
    for t in trends:
        await self._db.execute(
            "INSERT INTO cached_trends (hostname, metric, data, updated_at) VALUES (?, ?, ?, ?)",
            (t.hostname, t.metric, t.model_dump_json(), now),
        )
    await self._db.commit()

async def load_trends(self, hostname: str | None = None) -> list[TrendResult]:
    """Load cached trend results."""
    if not self._db:
        return []
    if hostname:
        cursor = await self._db.execute(
            "SELECT data FROM cached_trends WHERE hostname = ?", (hostname,)
        )
    else:
        cursor = await self._db.execute("SELECT data FROM cached_trends")
    rows = await cursor.fetchall()
    result = []
    for row in rows:
        try:
            result.append(TrendResult.model_validate_json(row["data"]))
        except (ValueError, ValidationError):
            continue
    return result
```

**File:** `app/db/_schema.py`

Add table to `SCHEMA`:

```sql
CREATE TABLE IF NOT EXISTS cached_trends (
    hostname TEXT NOT NULL,
    metric TEXT NOT NULL,
    data TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (hostname, metric)
);

CREATE INDEX IF NOT EXISTS idx_cached_trends_hostname ON cached_trends(hostname);
```

**File:** `app/db/_cache.py` — update `prune_stale_cache()`:

Add `DELETE FROM cached_trends WHERE updated_at < ?` alongside existing prune statements.

### 5. Scheduler Integration

**File:** `app/scheduler.py`

Add trend computation inside `_cache_optimizations()` (rename to `_cache_analytics()` or keep as-is), after utilization is collected:

```python
# After existing utilization/optimization logic:
if prom_cfg.enabled and prom_cfg.url:
    try:
        weekly_data = await prom_client.collect_weekly_trends(final_servers)
        if weekly_data:
            from app.forecaster import compute_trends
            all_trends = []
            for metric in ("cpu", "ram"):
                metric_data = {
                    h: points for h, metrics in weekly_data.items()
                    if (points := metrics.get(metric))
                }
                all_trends.extend(compute_trends(metric_data, metric))
            if all_trends:
                await self.db.store_trends(all_trends)
    except Exception as e:
        logger.warning("Failed to compute trends: %s", e)
```

### 6. Web Routes

**File:** `app/web/routes.py`

In `server_detail()`, load trends alongside optimization/utilization:

```python
# After existing optimization/utilization loading:
trends = []
try:
    trends = await db.load_trends(hostname=hostname)
except Exception:
    logger.debug("Failed to load trends for %s", hostname, exc_info=True)

context = {
    ...
    "trends": trends,
}
```

In `optimizations_page()`, load all critical/warning trends:

```python
trends = await db.load_trends()
# Filter to warning/critical only for the overview
capacity_warnings = [t for t in trends if t.severity in ("warning", "critical")]
capacity_warnings.sort(key=lambda t: t.projected_days_to_threshold or 999)

context = {
    ...
    "capacity_warnings": capacity_warnings,
}
```

### 7. Templates

**File:** `app/web/templates/server.html`

Add a "Capacity Trends" section between Utilization and Metrics. Insert after the utilization block (line 119):

```html
{% if trends %}
<div class="section" id="trends">
    <div class="section-title">Capacity Trends</div>
    {% for t in trends %}
    <div class="card opt-card opt-{{ t.severity }}" style="margin-bottom:0.5rem;">
        <div class="flex-between">
            <span style="font-weight:600;">{{ t.metric|upper }}</span>
            {% if t.projected_days_to_threshold is not none %}
            <span class="badge badge-{{ t.severity }}">~{{ t.projected_days_to_threshold // 7 }}w to {{ "90" }}%</span>
            {% endif %}
        </div>
        <div class="text-sm text-muted mt-sm">{{ t.message }}</div>
    </div>
    {% endfor %}
</div>
{% endif %}
```

Update section quick-jump nav to include trends:
```html
{% set has_sections = optimization or utilization or trends or server.metrics or ... %}
{% if trends %}<a href="#trends">Trends</a>{% endif %}
```

**File:** `app/web/templates/optimizations.html`

Add a "Capacity Forecasts" section before the optimization suggestions list (after stats grid, around line 36):

```html
{% if capacity_warnings %}
<div class="section mb-md">
    <div class="section-title">Capacity Forecasts</div>
    {% for t in capacity_warnings %}
    <div class="card opt-card opt-{{ t.severity }}" style="margin-bottom:0.5rem;">
        <div class="flex-between">
            <a href="/server/{{ t.hostname }}" style="font-weight:600;">{{ t.hostname }}</a>
            <span class="badge badge-{{ t.severity }}">{{ t.metric|upper }} — ~{{ t.projected_days_to_threshold // 7 }}w</span>
        </div>
        <div class="text-sm text-muted">{{ t.message }}</div>
    </div>
    {% endfor %}
</div>
{% endif %}
```

### 8. API Endpoint

**File:** `app/api/routes.py`

Add `GET /api/v1/trends`:

```python
@router.get("/trends", summary="List capacity trends", tags=["Optimizations"])
async def list_trends(
    hostname: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    severity: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    metric: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    trends = await db.load_trends(hostname=hostname)
    if severity:
        trends = [t for t in trends if t.severity == severity]
    if metric:
        trends = [t for t in trends if t.metric == metric]
    trends.sort(key=lambda t: t.projected_days_to_threshold or 999)
    return [t.model_dump() for t in trends]
```

## Files Summary

| File | Action | What |
|------|--------|------|
| `app/models.py` | **Modify** | Add `TrendResult` model |
| `app/forecaster.py` | **Create** | Linear regression, trend computation, message building |
| `app/metrics/prometheus.py` | **Modify** | Add `collect_weekly_trends()` method using `query_range` API |
| `app/db/_schema.py` | **Modify** | Add `cached_trends` table + index |
| `app/db/_cache.py` | **Modify** | Add `store_trends()`, `load_trends()`, update `prune_stale_cache()` |
| `app/scheduler.py` | **Modify** | Call `collect_weekly_trends()` + `compute_trends()`, store results |
| `app/web/routes.py` | **Modify** | Load trends in `server_detail()` and `optimizations_page()` |
| `app/web/templates/server.html` | **Modify** | Add Trends section + nav link |
| `app/web/templates/optimizations.html` | **Modify** | Add Capacity Forecasts section |
| `app/api/routes.py` | **Modify** | Add `GET /api/v1/trends` endpoint |
| `tests/test_forecaster.py` | **Create** | Unit tests for forecaster logic |

## Testing

### `tests/test_forecaster.py` — Unit Tests

1. **Flat usage** — 12 weeks at ~50% CPU → no trend emitted (not interesting)
2. **Steady growth** — 12 weeks going 40%→64% (2%/week) at current 64% → warning, ~13 weeks to 90%
3. **Rapid growth** — 8 weeks going 60%→84% (3%/week) at current 84% → critical, ~2 weeks to 90%
4. **Decreasing usage** — negative slope → no trend emitted
5. **Already above threshold** — current at 92% and growing → critical with 0 days projected
6. **Insufficient data** — only 3 data points → skipped (min_data_points=4)
7. **Linear regression accuracy** — verify slope/intercept against known values
8. **Message formatting** — verify human-readable messages

### Prometheus Integration Tests

1. Mock `query_range` response with 12 weekly data points → verify correct hostname mapping and point extraction
2. Mock partial data (some servers missing some weeks) → verify graceful handling
3. Mock Prometheus unreachable → returns empty dict
4. Mock NaN/Inf values in response → filtered out

### End-to-End Verification

1. Run `pytest tests/` — all existing + new tests pass
2. Start app with Prometheus configured, wait for scheduler run
3. Check `/server/{hostname}` — Trends section appears if data exists
4. Check `/optimizations` — Capacity Forecasts section appears for warning/critical trends
5. Check `GET /api/v1/trends` — returns trend data with filtering
6. Check `GET /api/v1/trends?severity=critical` — filters correctly
