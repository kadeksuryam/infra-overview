from __future__ import annotations

import os
import secrets
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, HTTPException, Header, Query, Request

from app.helpers import find_customer, find_server

if TYPE_CHECKING:
    from app.db import Database

router = APIRouter(prefix="/api/v1", tags=["API v1"])

# Pagination defaults
DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200
MAX_FILTER_LENGTH = 100


def get_db(request: Request) -> Database:
    return request.app.state.db


def require_auth(authorization: str | None = Header(None)) -> None:
    password = os.environ.get("OVERVIEW_AUTH_PASSWORD")
    if not password:
        return  # No auth configured
    if not authorization:
        raise HTTPException(status_code=401, detail="Authentication required")
    # Support "Bearer <token>" or plain token
    token = authorization.removeprefix("Bearer ").strip()
    if not secrets.compare_digest(token, password):
        raise HTTPException(status_code=401, detail="Invalid credentials")


def _paginate(items: list, limit: int, offset: int) -> dict:
    """Apply pagination and return paginated response envelope."""
    limit = min(max(1, limit), MAX_PAGE_LIMIT)
    offset = max(0, offset)
    total = len(items)
    page_items = items[offset:offset + limit]
    return {
        "items": page_items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }


@router.get(
    "/customers",
    summary="List all customers",
    description="Returns a paginated list of all customers with summary statistics including project count, server count, running servers, providers, and monthly cost.",
    tags=["Customers"],
    response_description="Paginated list of customer summaries",
)
async def list_customers(
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    result = []
    for c in customers:
        server_count = sum(len(p.servers) for p in c.projects)
        running_count = sum(
            1 for p in c.projects for s in p.servers if s.status == "running"
        )
        providers = set()
        for p in c.projects:
            for s in p.servers:
                providers.add(s.provider)
            for es in p.external_services:
                providers.add(es.platform)
        result.append({
            "name": c.name,
            "slug": c.slug,
            "project_count": len(c.projects),
            "server_count": server_count,
            "running_count": running_count,
            "providers": sorted(providers),
            "total_cost_monthly_eur": c.total_cost_monthly_eur,
        })
    return _paginate(result, limit, offset)


@router.get(
    "/customers/{slug}",
    summary="Get customer details",
    description="Returns full details for a single customer identified by slug, including all projects, servers, resources, and external services.",
    tags=["Customers"],
    response_description="Full customer object",
)
async def get_customer(
    slug: str,
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    c = find_customer(customers, slug)
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    return c.model_dump()


@router.get(
    "/servers",
    summary="List servers",
    description="Returns a paginated list of servers with optional filtering by customer, project, environment, provider, and status.",
    tags=["Servers"],
    response_description="Paginated list of servers",
)
async def list_servers(
    customer: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    project: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    env: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    provider: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    status: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    servers = []
    for c in customers:
        if customer and c.slug != customer:
            continue
        for p in c.projects:
            if project and p.name != project:
                continue
            for s in p.servers:
                if env and s.environment != env:
                    continue
                if provider and s.provider != provider:
                    continue
                if status and s.status != status:
                    continue
                servers.append({
                    "customer": c.slug,
                    "project": p.name,
                    **s.model_dump(),
                })
    return _paginate(servers, limit, offset)


@router.get(
    "/servers/{hostname}",
    summary="Get server details",
    description="Returns full details for a single server identified by hostname, including its customer, project, and all associated resources.",
    tags=["Servers"],
    response_description="Full server object with customer and project context",
)
async def get_server(
    hostname: str,
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    s, c, p = find_server(customers, hostname)
    if not s or not c:
        raise HTTPException(status_code=404, detail="Server not found")
    return {
        "customer": c.slug,
        "project": p.name,
        **s.model_dump(),
    }


@router.get(
    "/resources",
    summary="List cloud resources",
    description="Returns a paginated list of cloud resources (volumes, floating IPs, etc.) with optional filtering by type, provider, and customer. Includes both project-level and server-attached resources.",
    tags=["Resources"],
    response_description="Paginated list of cloud resources",
)
async def list_resources(
    type: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    provider: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    customer: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    resources = []
    for c in customers:
        if customer and c.slug != customer:
            continue
        for p in c.projects:
            for r in p.resources:
                if type and r.type != type:
                    continue
                if provider and r.provider != provider:
                    continue
                resources.append({
                    "customer": c.slug,
                    "project": p.name,
                    **r.model_dump(),
                })
            # Also include resources attached to servers
            for s in p.servers:
                for r in s.resources:
                    if type and r.type != type:
                        continue
                    if provider and r.provider != provider:
                        continue
                    resources.append({
                        "customer": c.slug,
                        "project": p.name,
                        "server": s.hostname,
                        **r.model_dump(),
                    })
    return _paginate(resources, limit, offset)


@router.get(
    "/services",
    summary="List external services",
    description="Returns a paginated list of external services (e.g., monitoring, DNS) with optional filtering by platform and customer.",
    tags=["Services"],
    response_description="Paginated list of external services",
)
async def list_services(
    platform: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    customer: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    services = []
    for c in customers:
        if customer and c.slug != customer:
            continue
        for p in c.projects:
            for es in p.external_services:
                if platform and es.platform != platform:
                    continue
                services.append({
                    "customer": c.slug,
                    "project": p.name,
                    **es.model_dump(),
                })
    return _paginate(services, limit, offset)


@router.get(
    "/providers",
    summary="List provider statistics",
    description="Returns aggregated statistics per infrastructure provider, including server and resource counts.",
    tags=["Providers"],
    response_description="List of providers with server and resource counts",
)
async def list_providers(
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    customers = await db.load_customers()
    provider_stats: dict[str, dict] = {}
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                if s.provider not in provider_stats:
                    provider_stats[s.provider] = {"server_count": 0, "resource_count": 0}
                provider_stats[s.provider]["server_count"] += 1
                provider_stats[s.provider]["resource_count"] += len(s.resources)
            for r in p.resources:
                if r.provider not in provider_stats:
                    provider_stats[r.provider] = {"server_count": 0, "resource_count": 0}
                provider_stats[r.provider]["resource_count"] += 1
    return [
        {"provider": name, **stats}
        for name, stats in sorted(provider_stats.items())
    ]


@router.get(
    "/search",
    summary="Search across infrastructure",
    description="Performs a global search across customers and servers by name, slug, or IP address. Returns up to 20 results. Query must be at least 2 characters.",
    tags=["Search"],
    response_description="List of matching customers and servers",
)
async def search_api(
    q: str = Query("", max_length=200),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    if len(q) < 2:
        return []
    customers = await db.load_customers()
    results = []
    query = q.lower()
    for c in customers:
        if query in c.name.lower() or query in c.slug.lower():
            results.append({"type": "customer", "name": c.name, "url": f"/customer/{c.slug}"})
        for p in c.projects:
            for s in p.servers:
                if query in s.hostname.lower() or (s.ip_public and query in s.ip_public):
                    results.append({
                        "type": "server", "name": s.hostname,
                        "url": f"/server/{s.hostname}",
                        "detail": f"{c.name} / {p.name}",
                        "status": s.status,
                    })
    return results[:20]


@router.get(
    "/health",
    summary="Health check",
    description="Verifies the service is running, checks database connectivity, and reports scheduler status.",
    tags=["Health"],
    response_description="Health status with last update time and scheduler state",
)
async def health(db: Database = Depends(get_db), request: Request = None):
    """Health check endpoint — verifies database connectivity."""
    last_updated = await db.get_last_updated()
    scheduler = getattr(request.app.state, "scheduler", None) if request else None
    return {
        "status": "ok",
        "last_updated": last_updated,
        "scheduler_running": scheduler is not None and scheduler._task is not None and not scheduler._task.done() if scheduler else False,
    }


@router.get(
    "/server-types",
    summary="List available server types",
    description="Returns available server types (instance sizes) with optional filtering by provider. Includes CPU, RAM, disk, and pricing information.",
    tags=["Servers"],
    response_description="List of server type definitions",
)
async def list_server_types(
    provider: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    server_types = await db.load_server_types(provider=provider)
    return [st.model_dump() for st in server_types]


@router.get(
    "/optimizations",
    summary="List optimization suggestions",
    description="Returns cost optimization suggestions for servers, sorted by potential savings. Supports filtering by severity, type, customer, and minimum savings threshold.",
    tags=["Optimizations"],
    response_description="Paginated list of optimization suggestions sorted by savings",
)
async def list_optimizations(
    severity: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    type: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    customer: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    min_savings: float | None = Query(None),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    # Build hostname → customer slug mapping for filtering
    customers_data = await db.load_customers()
    server_customer_map: dict[str, str] = {}
    for c in customers_data:
        for p in c.projects:
            for s in p.servers:
                server_customer_map[s.hostname] = c.slug

    # Load cached suggestions
    suggestions = await db.load_optimizations()

    # Apply filters
    if customer:
        suggestions = [s for s in suggestions if server_customer_map.get(s.server_hostname) == customer]
    if severity:
        suggestions = [s for s in suggestions if s.severity == severity]
    if type:
        suggestions = [s for s in suggestions if s.type == type]
    if min_savings is not None:
        suggestions = [s for s in suggestions if s.savings_monthly and s.savings_monthly >= min_savings]

    # Sort by savings
    suggestions.sort(key=lambda s: s.savings_monthly or 0, reverse=True)

    result = [
        {
            "customer": server_customer_map.get(s.server_hostname),
            **s.model_dump(),
        }
        for s in suggestions
    ]
    return _paginate(result, limit=100, offset=0)


@router.get(
    "/trends",
    summary="List trend forecasts",
    description="Returns trend forecasts for server resource utilization. Supports filtering by hostname and metric (cpu/ram). Only includes trends with capacity warnings when alert_only is set.",
    tags=["Trends"],
    response_description="Paginated list of trend forecasts",
)
async def list_trends(
    hostname: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    metric: str | None = Query(None, max_length=MAX_FILTER_LENGTH),
    alert_only: bool = Query(False),
    limit: int = Query(DEFAULT_PAGE_LIMIT, ge=1, le=MAX_PAGE_LIMIT),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
    _auth: None = Depends(require_auth),
):
    trends = await db.load_trends(hostname=hostname)

    if metric:
        trends = [t for t in trends if t.metric == metric]
    if alert_only:
        trends = [t for t in trends if t.alert is not None]

    result = [t.model_dump() for t in trends]
    return _paginate(result, limit, offset)


@router.post(
    "/refresh",
    summary="Trigger scheduler refresh",
    description="Triggers an immediate data refresh from all configured providers. Runs asynchronously in the background.",
    tags=["Health"],
    response_description="Confirmation that the refresh has been triggered",
)
async def refresh(request: Request, _auth: None = Depends(require_auth)):
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler:
        import asyncio
        asyncio.create_task(scheduler.run_once())
        return {"status": "refresh triggered"}
    raise HTTPException(status_code=503, detail="Scheduler not available")
