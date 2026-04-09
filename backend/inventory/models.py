"""Inventory domain models.

The legacy app stored a single denormalised `customers` table with a JSON
blob per slug — the scheduler rebuilds every row end-to-end on each cycle,
so fully normalising Customer → Project → Server → Resource here would add
a lot of migration ceremony for no runtime win. We keep the blob shape on
`Customer.data` (a JSONField) and model CollectionRun separately since it's
written incrementally.
"""
from __future__ import annotations

from django.db import models


class Customer(models.Model):
    slug = models.TextField(primary_key=True)
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "customers"

    def __str__(self) -> str:
        return self.slug


class CollectionRun(models.Model):
    STATUS_CHOICES = [
        ("running", "running"),
        ("completed", "completed"),
        ("completed_with_errors", "completed_with_errors"),
        ("failed", "failed"),
    ]

    id = models.BigAutoField(primary_key=True)
    started_at = models.DateTimeField()
    finished_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(max_length=32, default="running", choices=STATUS_CHOICES)
    errors = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "collection_runs"
        ordering = ["-started_at"]
