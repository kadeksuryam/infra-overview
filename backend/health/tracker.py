"""HealthTracker — sync port of `app/health/tracker.py`.

Records probe results, detects status transitions, opens/closes incidents,
and refreshes the cached uptime roll-up. Same semantics as the legacy
async version:

- Any transition to "down" opens an incident (covers up→down,
  degraded→down, unknown→down).
- Any transition from "down" → "up" closes the open incident.
- Other transitions don't open/close incidents (matches legacy intent of
  alerting only on hard outages, not flaps).
- check_type falls back to `source` if not set.
- After every recorded check, uptime is recomputed and the cached_uptime
  table is updated for that (hostname, check_name).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from core.dtos import HealthStatus
from health import repositories as repo

logger = logging.getLogger(__name__)


class HealthTracker:
    def record_and_track(
        self,
        customer_slug: str,
        hostname: str,
        checks: list[HealthStatus],
    ) -> None:
        if not checks:
            return

        now = datetime.now(timezone.utc)

        # 1. Insert into health_check_history
        rows = []
        for c in checks:
            rows.append(
                {
                    "hostname": hostname,
                    "check_name": c.name,
                    "check_type": c.check_type or c.source,
                    "status": c.status,
                    "response_time_ms": c.response_time_ms,
                    "checked_at": c.last_check or now,
                }
            )
        repo.insert_health_checks(customer_slug, rows)

        # 2. Detect transitions, manage incidents, recompute uptime
        uptime_entries: list[dict] = []
        for c in checks:
            check_type = c.check_type or c.source
            checked_at = c.last_check or now
            previous = repo.get_last_status_before(hostname, c.name, checked_at)

            if previous and previous != c.status:
                if c.status == "down":
                    repo.open_incident(
                        customer_slug=customer_slug,
                        hostname=hostname,
                        check_name=c.name,
                        check_type=check_type,
                        started_at=checked_at,
                        previous_status=previous,
                        incident_status=c.status,
                    )
                    logger.info(
                        "Incident opened: %s/%s went %s → %s",
                        hostname,
                        c.name,
                        previous,
                        c.status,
                    )
                elif previous == "down" and c.status == "up":
                    incident = repo.get_open_incident_for_check(hostname, c.name)
                    if incident:
                        ended_at = checked_at
                        started = incident["started_at"]
                        duration = int((ended_at - started).total_seconds())
                        repo.close_incident(incident["id"], ended_at, duration)
                        logger.info(
                            "Incident closed: %s/%s back up after %ds",
                            hostname,
                            c.name,
                            duration,
                        )

            # 3. Recompute uptime for this check
            uptime = repo.compute_uptime(hostname, c.name)
            if uptime:
                uptime_entries.append(
                    {"hostname": hostname, "check_name": c.name, **uptime}
                )

        if uptime_entries:
            repo.store_uptime_cache(uptime_entries)

    def prune(self, max_days: int = 90) -> None:
        repo.prune_health_history(max_days)
