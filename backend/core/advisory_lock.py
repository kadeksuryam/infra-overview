"""PostgreSQL advisory lock context manager.

Mirrors the legacy scheduler's `pg_try_advisory_lock(42)` semantics. Used
by the run_scheduler management command so multi-replica deployments
don't run two collection cycles concurrently.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from django.db import connection

logger = logging.getLogger(__name__)

DEFAULT_LOCK_KEY = 42  # same key the legacy scheduler used


@contextmanager
def advisory_lock(key: int = DEFAULT_LOCK_KEY) -> Iterator[bool]:
    """Try to acquire a PostgreSQL session-level advisory lock.

    Yields True if the lock was acquired, False if another session holds it.
    On exit the lock is released regardless. Callers must check the yielded
    value before doing work:

        with advisory_lock() as got:
            if not got:
                return  # another replica is already running this cycle
            ... do work ...
    """
    cursor = connection.cursor()
    try:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [key])
        acquired = bool(cursor.fetchone()[0])
        try:
            yield acquired
        finally:
            if acquired:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
                cursor.fetchone()
    finally:
        cursor.close()
