"""Analytics repositories — port of `app/db/_cache.py`.

Cached utilization / optimizations / trends, plus the cost-overrides
lookup map. The optimization upsert deletes existing rows first to mirror
the legacy "replace all" behaviour — that's load-bearing for the dashboard
which only shows current cycle suggestions.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from django.db import transaction

from admin_panel.models import ServerCostOverride
from analytics.models import CachedOptimization, CachedTrend, CachedUtilization
from core.dtos import OptimizationSuggestion, TrendResult, UtilizationSummary

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Utilization
# ---------------------------------------------------------------------------


def store_utilization(utilization: dict[str, UtilizationSummary]) -> None:
    if not utilization:
        return
    with transaction.atomic():
        for hostname, summary in utilization.items():
            CachedUtilization.objects.update_or_create(
                hostname=hostname,
                defaults={"data": summary.model_dump(mode="json")},
            )


def load_utilization(hostname: str | None = None) -> dict[str, UtilizationSummary]:
    qs = CachedUtilization.objects.all()
    if hostname:
        qs = qs.filter(hostname=hostname)
    out: dict[str, UtilizationSummary] = {}
    for row in qs:
        try:
            out[row.hostname] = UtilizationSummary.model_validate(row.data)
        except Exception as e:  # noqa: BLE001
            logger.warning(
                "Failed to deserialize utilization for %s: %s", row.hostname, e
            )
    return out


# ---------------------------------------------------------------------------
# Optimizations (replace-all semantics)
# ---------------------------------------------------------------------------


def store_optimizations(suggestions: list[OptimizationSuggestion]) -> None:
    with transaction.atomic():
        CachedOptimization.objects.all().delete()
        for s in suggestions:
            CachedOptimization.objects.update_or_create(
                server_hostname=s.server_hostname,
                defaults={"data": s.model_dump(mode="json")},
            )


def load_optimizations(hostname: str | None = None) -> list[OptimizationSuggestion]:
    qs = CachedOptimization.objects.all()
    if hostname:
        qs = qs.filter(server_hostname=hostname)
    out: list[OptimizationSuggestion] = []
    for row in qs:
        try:
            out.append(OptimizationSuggestion.model_validate(row.data))
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to deserialize optimization suggestion: %s", e)
    return out


# ---------------------------------------------------------------------------
# Trends
# ---------------------------------------------------------------------------


def store_trends(trends: list[TrendResult]) -> None:
    if not trends:
        return
    with transaction.atomic():
        for t in trends:
            CachedTrend.objects.update_or_create(
                hostname=t.hostname,
                metric=t.metric,
                defaults={"data": t.model_dump(mode="json")},
            )


def load_trends(hostname: str | None = None) -> list[TrendResult]:
    qs = CachedTrend.objects.all()
    if hostname:
        qs = qs.filter(hostname=hostname)
    out: list[TrendResult] = []
    for row in qs:
        try:
            out.append(TrendResult.model_validate(row.data))
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to deserialize trend: %s", e)
    return out


def get_trends_updated_at(hostname: str | None = None) -> datetime | None:
    qs = CachedTrend.objects.all()
    if hostname:
        qs = qs.filter(hostname=hostname)
    row = qs.order_by("-updated_at").first()
    return row.updated_at if row else None


# ---------------------------------------------------------------------------
# Cost-overrides lookup (mutations live in admin_panel.repositories)
# ---------------------------------------------------------------------------


def load_cost_overrides_map() -> dict[str, float]:
    return {row.hostname: row.cost_monthly_eur for row in ServerCostOverride.objects.all()}


# ---------------------------------------------------------------------------
# TTL pruning
# ---------------------------------------------------------------------------


def prune_stale_cache(max_age_hours: int = 48) -> None:
    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    with transaction.atomic():
        CachedUtilization.objects.filter(updated_at__lt=cutoff).delete()
        CachedOptimization.objects.filter(updated_at__lt=cutoff).delete()
        CachedTrend.objects.filter(updated_at__lt=cutoff).delete()
