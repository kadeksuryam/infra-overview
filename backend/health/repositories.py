"""Health repositories — port of `app/db/_health_history.py`.

Uptime computation, incident open/close, and history pruning. The 24h/7d/30d
window logic is the same — Django ORM's `Count(filter=Q(...))` plays the
same role as the legacy `COUNT(*) FILTER (WHERE status = 'up')`.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from django.db import transaction
from django.db.models import Count, Q

from health.models import CachedUptime, HealthCheckHistory, HealthIncident

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# History writes / reads
# ---------------------------------------------------------------------------


def insert_health_checks(customer_slug: str, checks: list[dict]) -> None:
    if not checks:
        return
    rows = [
        HealthCheckHistory(
            customer_slug=customer_slug,
            hostname=c["hostname"],
            check_name=c["check_name"],
            check_type=c["check_type"],
            status=c["status"],
            response_time_ms=c.get("response_time_ms"),
            checked_at=c.get("checked_at", datetime.now(timezone.utc)),
        )
        for c in checks
    ]
    HealthCheckHistory.objects.bulk_create(rows)


def get_last_status(hostname: str, check_name: str) -> str | None:
    row = (
        HealthCheckHistory.objects.filter(hostname=hostname, check_name=check_name)
        .order_by("-checked_at")
        .only("status")
        .first()
    )
    return row.status if row else None


def get_last_status_before(
    hostname: str, check_name: str, before: datetime
) -> str | None:
    row = (
        HealthCheckHistory.objects.filter(
            hostname=hostname, check_name=check_name, checked_at__lt=before
        )
        .order_by("-checked_at")
        .only("status")
        .first()
    )
    return row.status if row else None


def compute_uptime(hostname: str, check_name: str) -> dict:
    now = datetime.now(timezone.utc)
    out: dict = {}
    for label, delta in [
        ("24h", timedelta(hours=24)),
        ("7d", timedelta(days=7)),
        ("30d", timedelta(days=30)),
    ]:
        cutoff = now - delta
        qs = HealthCheckHistory.objects.filter(
            hostname=hostname, check_name=check_name, checked_at__gte=cutoff
        ).aggregate(total=Count("id"), up=Count("id", filter=Q(status="up")))
        total = qs["total"] or 0
        up = qs["up"] or 0
        out[f"uptime_{label}"] = round(up / total * 100, 2) if total > 0 else None
        out[f"total_checks_{label}"] = total
    return out


# ---------------------------------------------------------------------------
# Cached uptime
# ---------------------------------------------------------------------------


def store_uptime_cache(entries: list[dict]) -> None:
    if not entries:
        return
    with transaction.atomic():
        for e in entries:
            CachedUptime.objects.update_or_create(
                hostname=e["hostname"],
                check_name=e["check_name"],
                defaults={
                    "uptime_24h": e.get("uptime_24h"),
                    "uptime_7d": e.get("uptime_7d"),
                    "uptime_30d": e.get("uptime_30d"),
                    "total_checks_24h": e.get("total_checks_24h"),
                    "total_checks_7d": e.get("total_checks_7d"),
                    "total_checks_30d": e.get("total_checks_30d"),
                },
            )


def load_uptime_cache(hostname: str) -> list[dict]:
    return list(CachedUptime.objects.filter(hostname=hostname).values())


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------


def open_incident(
    customer_slug: str,
    hostname: str,
    check_name: str,
    check_type: str,
    started_at: datetime,
    previous_status: str,
    incident_status: str,
) -> int:
    incident = HealthIncident.objects.create(
        customer_slug=customer_slug,
        hostname=hostname,
        check_name=check_name,
        check_type=check_type,
        started_at=started_at,
        previous_status=previous_status,
        incident_status=incident_status,
    )
    return incident.id


def close_incident(incident_id: int, ended_at: datetime, duration_seconds: int) -> None:
    HealthIncident.objects.filter(pk=incident_id).update(
        ended_at=ended_at, duration_seconds=duration_seconds
    )


def get_open_incidents(customer_slug: str) -> list[dict]:
    return list(
        HealthIncident.objects.filter(
            customer_slug=customer_slug, ended_at__isnull=True
        )
        .order_by("-started_at")
        .values()
    )


def get_open_incident_for_check(hostname: str, check_name: str) -> dict | None:
    return (
        HealthIncident.objects.filter(
            hostname=hostname, check_name=check_name, ended_at__isnull=True
        )
        .order_by("-started_at")
        .values()
        .first()
    )


def get_recent_incidents(hostname: str, limit: int = 10) -> list[dict]:
    return list(
        HealthIncident.objects.filter(hostname=hostname)
        .order_by("-started_at")
        .values()[:limit]
    )


def prune_health_history(max_days: int = 90) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    with transaction.atomic():
        HealthCheckHistory.objects.filter(checked_at__lt=cutoff).delete()
        HealthIncident.objects.filter(
            ended_at__isnull=False, ended_at__lt=cutoff
        ).delete()
