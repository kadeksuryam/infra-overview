"""Run a single scheduler cycle.

Invoked by:
- A docker-compose `scheduler` service in a `while true; ...; sleep 300; done`
  loop (matches the legacy `POLL_INTERVAL_SECONDS` semantics without
  introducing Celery / a broker)
- ad-hoc CLI runs for debugging: `python manage.py run_scheduler`
- the integration test in tests/test_scheduler_cycle.py
"""
from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Run a single infrastructure collection cycle"

    def handle(self, *args, **options) -> None:
        from scheduler.runners.cycle import run_cycle

        self.stdout.write("Starting collection cycle...")
        run_cycle()
        self.stdout.write(self.style.SUCCESS("Collection cycle finished."))
