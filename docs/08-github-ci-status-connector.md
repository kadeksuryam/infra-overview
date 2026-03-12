# Plan 08: GitHub / CI Status Connector

## Context

The dashboard shows what's running on servers but not when or what was last deployed. Knowing "last deployed 3 days ago from commit abc123" or "CI is currently failing on main" provides valuable context when diagnosing issues. GitHub Actions is the CI/CD system used for the projects in this infrastructure.

## Goal

A connector that checks GitHub repository CI status and latest deployment information, surfacing results as `HealthStatus` entries and additional metadata on the server/project detail pages.

## Design

### GitHub API Overview

- Auth: Personal Access Token or GitHub App token
- Base URL: `https://api.github.com`
- Key endpoints:
  - `GET /repos/{owner}/{repo}/actions/runs?branch=main&per_page=1` — latest workflow run
  - `GET /repos/{owner}/{repo}/deployments?per_page=1` — latest deployment
  - `GET /repos/{owner}/{repo}/deployments/{id}/statuses` — deployment status
  - `GET /repos/{owner}/{repo}/commits/main` — latest commit on main

### Config Model

In `app/config.py`:

```python
@dataclass
class GitHubRepoEndpoint:
    hostname: str         # server hostname this repo deploys to
    owner: str            # GitHub org/user
    repo: str             # repository name
    branch: str = "main"  # branch to check
    workflow: str | None = None  # specific workflow file to check (optional)

@dataclass
class GitHubConfig:
    enabled: bool = False
    token_env: str = ""           # env var name for GitHub token
    endpoints: list[GitHubRepoEndpoint] = field(default_factory=list)
    check_deployments: bool = True
    check_workflow_runs: bool = True
```

### New Connector: `app/connectors/github_status.py`

```python
class GitHubStatusConnector(Connector):
    def __init__(self, config: GitHubConfig):
        self._config = config
        self._token = os.environ.get(config.token_env, "")
        self._endpoints_by_host = _group_by_hostname(config.endpoints)

    async def can_handle(self, server: Server) -> bool:
        return server.hostname in self._endpoints_by_host

    async def collect(self, server: Server) -> ConnectorResult:
        health_checks = []
        for ep in self._endpoints_by_host[server.hostname]:
            # Check latest workflow run
            if self._config.check_workflow_runs:
                run = await self._get_latest_run(ep)
                if run:
                    health_checks.append(HealthStatus(
                        source="github_ci",
                        name=f"CI: {ep.repo}",
                        status=self._map_run_status(run["conclusion"]),
                        url=run["html_url"],
                        last_check=parse_datetime(run["updated_at"]),
                        response_time_ms=None,
                    ))

            # Check latest deployment
            if self._config.check_deployments:
                deploy = await self._get_latest_deployment(ep)
                if deploy:
                    health_checks.append(HealthStatus(
                        source="github_deploy",
                        name=f"Deploy: {ep.repo}",
                        status=self._map_deploy_status(deploy["status"]),
                        url=deploy.get("url"),
                        last_check=parse_datetime(deploy["created_at"]),
                        response_time_ms=None,
                    ))

        return ConnectorResult(
            hostname=server.hostname,
            health_checks=health_checks,
        )

    def _map_run_status(self, conclusion: str | None) -> str:
        # "success" → "up", "failure" → "down",
        # "cancelled"/"skipped" → "degraded",
        # None (in progress) → "degraded"

    def _map_deploy_status(self, status: str) -> str:
        # "success" → "up", "failure" → "down",
        # "in_progress"/"pending" → "degraded"
```

### Batch Optimization

Override `collect_all()` to share a single `httpx.AsyncClient` and respect GitHub's rate limits:
- Use `asyncio.Semaphore(5)` to limit concurrent API calls
- Check `X-RateLimit-Remaining` header, back off if low
- Cache results per repo (multiple servers may deploy from same repo)

### Registration

In `app/connectors/__init__.py`:
```python
if config.github.enabled and config.github.endpoints:
    connectors.append(GitHubStatusConnector(config.github))
```

### Admin UI

Add `github` section to connector form:
- GitHub token env var name (text input)
- Check deployments toggle
- Check workflow runs toggle
- Dynamic endpoint rows: hostname, owner, repo, branch, workflow (optional)

### Dashboard Display

Results appear as `HealthStatus` entries in the health checks table:
- Source: `"github_ci"` or `"github_deploy"`
- Name: `"CI: repo-name"` or `"Deploy: repo-name"`
- Status: colored badge (up/down/degraded)
- URL: links to the GitHub Actions run or deployment
- Last check: timestamp of the run/deployment

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/connectors/github_status.py` | **Create** — new connector |
| `app/config.py` | **Modify** — add `GitHubConfig`, `GitHubRepoEndpoint`, wire into `ConnectorsConfig` |
| `app/connectors/__init__.py` | **Modify** — register in factory |
| `app/web/templates/admin/_connector_form.html` | **Modify** — add github form section |
| `app/admin/routes.py` | **Modify** — handle github connector save |
| `tests/test_github_status_connector.py` | **Create** — unit tests |

## Dependencies

None new — uses httpx (already a dependency) for GitHub API calls.

## Rate Limiting Considerations

- GitHub API: 5,000 requests/hour with token, 60/hour without
- With 10 repos checked every 5 minutes: 120 requests/hour — well within limits
- Implement exponential backoff on 403/429 responses
- Log rate limit remaining in debug output

## Testing

1. **Unit tests** (mock httpx via respx):
   - Successful workflow run → "up"
   - Failed workflow run → "down"
   - In-progress run → "degraded"
   - Successful deployment → "up"
   - Failed deployment → "down"
   - No runs found → no health check entry (skip, don't error)
   - Rate limit handling (429 response → graceful degradation)
   - Multiple repos for same hostname → multiple health checks
   - Same repo for multiple hostnames → cached result reuse
   - `can_handle` filtering
2. **Integration:** Wire into scheduler test, verify CI status flows through reconciler
3. **Manual:** Configure a real GitHub repo, verify CI/deploy status appears on server detail page with correct links
