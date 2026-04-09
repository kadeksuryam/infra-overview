"""Health check history, incidents, and the cached uptime roll-up."""
from __future__ import annotations

from django.db import models


class HealthCheckHistory(models.Model):
    id = models.BigAutoField(primary_key=True)
    customer_slug = models.TextField()
    hostname = models.TextField()
    check_name = models.TextField()
    check_type = models.TextField()
    status = models.TextField()  # up | down | degraded
    response_time_ms = models.IntegerField(null=True, blank=True)
    checked_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "health_check_history"
        indexes = [
            models.Index(
                fields=["hostname", "check_name", "-checked_at"],
                name="idx_hch_host_name_time",
            ),
            models.Index(
                fields=["customer_slug", "-checked_at"], name="idx_hch_cust_time"
            ),
            models.Index(fields=["checked_at"], name="idx_hch_checked_at"),
        ]


class HealthIncident(models.Model):
    id = models.BigAutoField(primary_key=True)
    customer_slug = models.TextField()
    hostname = models.TextField()
    check_name = models.TextField()
    check_type = models.TextField()
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    previous_status = models.TextField()
    incident_status = models.TextField()
    duration_seconds = models.IntegerField(null=True, blank=True)

    class Meta:
        db_table = "health_incidents"
        indexes = [
            models.Index(
                fields=["hostname", "check_name", "-started_at"], name="idx_hi_host_name"
            ),
            # Partial index on ongoing incidents — PostgreSQL-only; falls back
            # to a regular index on SQLite so tests still run locally.
            models.Index(
                fields=["customer_slug"],
                name="idx_hi_ongoing",
                condition=models.Q(ended_at__isnull=True),
            ),
        ]


class CachedUptime(models.Model):
    """Composite PK (hostname, check_name) — mirror of legacy `cached_uptime`."""

    hostname = models.TextField()
    check_name = models.TextField()
    uptime_24h = models.FloatField(null=True, blank=True)
    uptime_7d = models.FloatField(null=True, blank=True)
    uptime_30d = models.FloatField(null=True, blank=True)
    total_checks_24h = models.IntegerField(null=True, blank=True)
    total_checks_7d = models.IntegerField(null=True, blank=True)
    total_checks_30d = models.IntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "cached_uptime"
        constraints = [
            models.UniqueConstraint(
                fields=["hostname", "check_name"], name="cached_uptime_pk"
            ),
        ]
