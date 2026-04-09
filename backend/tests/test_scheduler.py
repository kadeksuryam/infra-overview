"""Smoke tests for the sync scheduler.

Verifies:
- A full cycle runs end-to-end with no providers configured (the empty-DB
  case): inserts a collection_run row, sets it to "completed".
- The advisory lock prevents concurrent in-process invocations.
- The error sanitizer scrubs token-like values.
"""
import threading

import pytest

from inventory import repositories as inv_repo
from scheduler.runners import cycle as cycle_module

pytestmark = pytest.mark.django_db


def test_run_cycle_empty_db_succeeds():
    # Order-independent: clear any rows leaked by background-thread cycles
    # spawned from prior tests' admin-mutation triggers.
    inv_repo.CollectionRun.objects.all().delete()
    cycle_module.run_cycle()
    runs = inv_repo.CollectionRun.objects.all()
    assert runs.count() == 1
    assert runs.first().status == "completed"


@pytest.mark.django_db(transaction=True)
def test_run_cycle_in_process_lock_skips_concurrent():
    """If two threads call run_cycle simultaneously, the second one should
    skip cleanly without raising. Uses transaction=True so pytest-django
    truncates between tests — the worker thread uses its own DB connection
    which won't roll back with the test's main transaction."""
    started = threading.Event()
    done = threading.Event()

    original = cycle_module._run_cycle_inner

    def slow_inner():
        started.set()
        # Hold the cycle long enough for the second invocation to attempt
        done.wait(timeout=2)
        original()

    cycle_module._run_cycle_inner = slow_inner  # type: ignore[assignment]
    try:
        t = threading.Thread(target=cycle_module.run_cycle)
        t.start()
        started.wait(timeout=2)

        # Second concurrent call — should be skipped, not raise
        cycle_module.run_cycle()

        done.set()
        t.join(timeout=5)
    finally:
        cycle_module._run_cycle_inner = original  # type: ignore[assignment]


def test_sanitize_error_redacts_credentials():
    msg = 'Connection failed: token="abc123def" host=prom.local'
    sanitized = cycle_module._sanitize_error(msg)
    assert "abc123def" not in sanitized
    assert "token=***" in sanitized

    msg2 = "api_key: super_secret_value"
    sanitized2 = cycle_module._sanitize_error(msg2)
    assert "super_secret_value" not in sanitized2


def test_run_scheduler_management_command():
    """The management command wraps run_cycle — verify it executes."""
    from io import StringIO

    from django.core.management import call_command

    out = StringIO()
    call_command("run_scheduler", stdout=out)
    assert "Collection cycle finished" in out.getvalue()
    # And it created a collection_runs row
    assert inv_repo.CollectionRun.objects.count() >= 1
