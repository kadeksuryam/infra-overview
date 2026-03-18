"""HealthTracker — records probe results, detects transitions, manages incidents."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.models import HealthStatus

logger = logging.getLogger(__name__)


class HealthTracker:
    def __init__(self, db) -> None:
        self.db = db

    async def record_and_track(
        self,
        customer_slug: str,
        hostname: str,
        checks: list[HealthStatus],
    ) -> None:
        """Insert checks, detect transitions, manage incidents, update uptime cache."""
        if not checks:
            return

        now = datetime.now(timezone.utc)

        # 1. Insert into health_check_history
        rows = []
        for c in checks:
            rows.append({
                "hostname": hostname,
                "check_name": c.name,
                "check_type": c.check_type or c.source,
                "status": c.status,
                "response_time_ms": c.response_time_ms,
                "checked_at": c.last_check or now,
            })
        await self.db.insert_health_checks(customer_slug, rows)

        # 2. Detect transitions and manage incidents
        uptime_entries = []
        for c in checks:
            check_type = c.check_type or c.source
            previous = await self.db.get_last_status_before(hostname, c.name, c.last_check or now)

            if previous and previous != c.status:
                if c.status == "down":
                    # up → down: open incident
                    await self.db.open_incident(
                        customer_slug=customer_slug,
                        hostname=hostname,
                        check_name=c.name,
                        check_type=check_type,
                        started_at=c.last_check or now,
                        previous_status=previous,
                        incident_status=c.status,
                    )
                    logger.info("Incident opened: %s/%s went %s → %s",
                                hostname, c.name, previous, c.status)
                elif previous == "down" and c.status == "up":
                    # down → up: close incident
                    incident = await self.db.get_open_incident_for_check(hostname, c.name)
                    if incident:
                        ended_at = c.last_check or now
                        duration = int((ended_at - incident["started_at"]).total_seconds())
                        await self.db.close_incident(incident["id"], ended_at, duration)
                        logger.info("Incident closed: %s/%s back up after %ds",
                                    hostname, c.name, duration)

            # 3. Recompute uptime for this check
            uptime = await self.db.compute_uptime(hostname, c.name)
            if uptime:
                uptime_entries.append({
                    "hostname": hostname,
                    "check_name": c.name,
                    **uptime,
                })

        if uptime_entries:
            await self.db.store_uptime_cache(uptime_entries)

    async def prune(self, max_days: int = 90) -> None:
        """Delete old history and closed incidents."""
        await self.db.prune_health_history(max_days)
