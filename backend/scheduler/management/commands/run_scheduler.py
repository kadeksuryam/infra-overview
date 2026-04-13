"""Run a single scheduler cycle.

Invoked by:
- The platform worker (service.yaml `worker.start`) in a sleep loop
- ad-hoc CLI runs: `python manage.py run_scheduler`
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
