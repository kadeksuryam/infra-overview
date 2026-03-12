# Plan 04: Docker Compose Service Enrichment via Labels

## Context

Container data is already collected via cAdvisor metrics (through Prometheus or direct scrape). However, containers appear as flat lists with image names and resource usage — there's no mapping to which Docker Compose project or service they belong to. Docker Compose automatically applies labels (`com.docker.compose.project`, `com.docker.compose.service`) that cAdvisor exposes in its metrics.

## Goal

Enrich existing container data with Docker Compose project/service information by parsing labels already available in cAdvisor metrics. No new connector needed — this extends the existing metrics collection.

## Design

### cAdvisor Label Availability

cAdvisor exposes container labels as Prometheus metric labels:
- `container_label_com_docker_compose_project` → Compose project name
- `container_label_com_docker_compose_service` → Compose service name
- `container_label_com_docker_compose_oneoff` → "True" for one-off containers

These are available on metrics like `container_cpu_usage_seconds_total`, `container_memory_usage_bytes`, etc.

### Model Changes

In `app/models.py`, extend `Container`:

```python
@dataclass
class Container:
    name: str
    image: str
    status: str
    ports: str | None = None
    created: str | None = None
    cpu_percent: float | None = None
    memory_usage_bytes: int | None = None
    memory_limit_bytes: int | None = None
    # New fields:
    compose_project: str | None = None
    compose_service: str | None = None
```

### Prometheus Query Changes

In `app/metrics/prometheus.py`, modify the container queries to include compose labels:

```python
# Existing query already fetches container_cpu_usage_seconds_total
# The compose labels are already present as metric labels — just need to extract them

# When parsing container metrics, extract:
#   container_label_com_docker_compose_project → compose_project
#   container_label_com_docker_compose_service → compose_service
```

The key change is in the result parsing logic — when building `Container` objects from Prometheus/cAdvisor responses, read the additional label fields.

### Direct Scraper Changes

In `app/metrics/scraper.py` (if it exists) or the direct scrape path, apply the same label extraction when parsing raw Prometheus text format from cAdvisor endpoints.

### Template Changes

In `app/web/templates/server.html`, update the containers table:

```html
<!-- Add Compose Project column -->
<th>Project</th>
<th>Service</th>
<!-- In row: -->
<td>{{ c.compose_project or '—' }}</td>
<td>{{ c.compose_service or c.name }}</td>
```

Optionally group containers by compose_project in the display.

### API Changes

No API changes needed — `Container` is already serialized fully in API responses. The new fields will appear automatically.

## Files to Modify

| File | Action |
|------|--------|
| `app/models.py` | **Modify** — add `compose_project`, `compose_service` to `Container` |
| `app/metrics/prometheus.py` | **Modify** — extract compose labels from cAdvisor query results |
| `app/metrics/scraper.py` | **Modify** — extract compose labels from direct scrape results (if applicable) |
| `app/web/templates/server.html` | **Modify** — add Project/Service columns to containers table |
| `tests/test_metrics_*.py` | **Modify** — update test fixtures with compose labels |

## Testing

1. **Unit tests:**
   - Prometheus response with compose labels → Container objects have compose_project/service set
   - Prometheus response without compose labels → fields are None (backward compatible)
   - Direct scrape response with compose labels → same extraction
   - Containers grouped correctly by project in template rendering
2. **Integration:** Verify containers with compose labels flow through reconciler → DB → API → template
3. **Manual:** Check a server running Docker Compose stacks, verify project/service columns appear on server detail page
