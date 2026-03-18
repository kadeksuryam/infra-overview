"""Shared helpers for customer/server lookups used by API and web routes."""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request
    from app.models import Customer, Project, Server


def country_flag(code: str) -> str:
    """Convert 2-letter country code to Unicode flag emoji (e.g. 'DE' -> 🇩🇪)."""
    if not code or len(code) != 2:
        return ""
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code.upper())


def get_client_ip(request: Request) -> str:
    """Extract client IP, using the rightmost X-Forwarded-For entry (closest trusted proxy)."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        # Use the rightmost entry — it's the one added by the trusted reverse proxy
        parts = [p.strip() for p in forwarded.split(",")]
        return parts[-1] if parts else "unknown"
    return request.client.host if request.client else "unknown"


def find_customer(customers: list[Customer], slug: str) -> Customer | None:
    """Find a customer by slug."""
    for c in customers:
        if c.slug == slug:
            return c
    return None


def find_server(customers: list[Customer], hostname: str) -> tuple[Server | None, Customer | None, Project | None]:
    """Find a server by hostname, returning (server, customer, project) or (None, None, None)."""
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                if s.hostname == hostname:
                    return s, c, p
    return None, None, None


def flatten_servers(customers: list[Customer]) -> list[Server]:
    """Return a flat list of all servers across all customers/projects."""
    result: list[Server] = []
    for c in customers:
        for p in c.projects:
            result.extend(p.servers)
    return result


def flatten_servers_with_context(customers: list[Customer]) -> list[dict]:
    """Flatten all servers into dicts with customer/project context attached."""
    result = []
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                result.append({
                    "customer": c.slug,
                    "project": p.name,
                    "server": s,
                })
    return result


def compute_summary(customers: list[Customer]) -> dict:
    """Compute dashboard summary stats from customer list."""
    stats: dict = {
        "total_servers": 0, "running": 0, "down": 0, "unknown": 0,
        "total_cost": 0.0, "servers_with_cost": 0,
        "current_usage": 0.0, "servers_with_usage": 0,
        "projects": 0,
    }
    for c in customers:
        for p in c.projects:
            stats["projects"] += 1
            # Use the project total (servers + resources + external services)
            # as the single source of truth for cost
            if p.total_cost_monthly_eur:
                stats["total_cost"] += p.total_cost_monthly_eur
            for s in p.servers:
                stats["total_servers"] += 1
                if s.status == "running":
                    stats["running"] += 1
                elif s.status == "off":
                    stats["down"] += 1
                else:
                    stats["unknown"] += 1
                if s.current_usage_eur is not None:
                    stats["current_usage"] += s.current_usage_eur
                    stats["servers_with_usage"] += 1
    return stats
