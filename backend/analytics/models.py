"""Cached analytics: utilization, optimizations, and weekly trends."""
from __future__ import annotations

from django.db import models


class CachedUtilization(models.Model):
    hostname = models.TextField(primary_key=True)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cached_utilization"
        indexes = [
            models.Index(fields=["hostname"], name="idx_cached_util_hostname"),
        ]


class CachedOptimization(models.Model):
    server_hostname = models.TextField(primary_key=True)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cached_optimizations"
        indexes = [
            models.Index(fields=["server_hostname"], name="idx_cached_opt_hostname"),
        ]


class CachedTrend(models.Model):
    """Composite PK (hostname, metric) — mirror of legacy `cached_trends`."""

    hostname = models.TextField()
    metric = models.TextField()
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cached_trends"
        constraints = [
            models.UniqueConstraint(
                fields=["hostname", "metric"], name="cached_trends_pk"
            ),
        ]
        indexes = [
            models.Index(fields=["hostname"], name="idx_cached_trends_hostname"),
        ]
