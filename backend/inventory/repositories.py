"""Inventory repositories — port of `app/db/_customers.py` and
`_collection_runs.py`. Customers stored as JSON blobs (one row per slug);
the scheduler rewrites every row each cycle so concurrent reads are safe.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from django.db import transaction

from core.dtos import CustomerDTO
from inventory.models import CollectionRun, Customer

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Customers (JSON blob storage)
# ---------------------------------------------------------------------------


def store_customers(customers: list[CustomerDTO]) -> None:
    with transaction.atomic():
        for c in customers:
            Customer.objects.update_or_create(
                slug=c.slug, defaults={"data": c.model_dump(mode="json")}
            )


def load_customers() -> list[CustomerDTO]:
    customers: list[CustomerDTO] = []
    for row in Customer.objects.order_by("slug"):
        try:
            customers.append(CustomerDTO.model_validate(row.data))
        except Exception as e:  # noqa: BLE001
            logger.warning("Failed to deserialize customer %s: %s", row.slug, e)
    return customers


def get_last_updated() -> datetime | None:
    row = Customer.objects.order_by("-updated_at").first()
    return row.updated_at if row else None


# ---------------------------------------------------------------------------
# Collection runs
# ---------------------------------------------------------------------------


def start_collection_run() -> int:
    run = CollectionRun.objects.create(
        started_at=datetime.now(timezone.utc), status="running"
    )
    return run.id


def finish_collection_run(
    run_id: int, status: str, errors: list[str] | None = None
) -> None:
    CollectionRun.objects.filter(pk=run_id).update(
        finished_at=datetime.now(timezone.utc),
        status=status,
        errors=errors or None,
    )


def prune_collection_runs(keep: int = 100) -> int:
    """Keep the most recent `keep` runs, delete the rest."""
    keep_ids = list(
        CollectionRun.objects.order_by("-started_at").values_list("id", flat=True)[:keep]
    )
    deleted, _ = CollectionRun.objects.exclude(id__in=keep_ids).delete()
    return deleted
