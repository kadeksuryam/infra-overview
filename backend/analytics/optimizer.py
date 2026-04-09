"""Cost optimization engine — rule-based right-sizing analysis.

Direct port of `app/optimizer.py`. The legacy version was `async def
analyze` purely because it lived in an async codebase; the body has no
awaits, so it becomes plain `def analyze`. All thresholds and the logic
flow are unchanged.
"""
from __future__ import annotations

import logging
import os

from core.dtos import (
    OptimizationSuggestion,
    Server,
    ServerTypeInfo,
    UtilizationSummary,
)

logger = logging.getLogger(__name__)

# Thresholds (overridable via environment variables — same names as legacy)
CPU_UNDER = float(os.environ.get("OPT_CPU_UNDER", "20.0"))
RAM_UNDER = float(os.environ.get("OPT_RAM_UNDER", "30.0"))
CPU_OVER = float(os.environ.get("OPT_CPU_OVER", "80.0"))
RAM_OVER = float(os.environ.get("OPT_RAM_OVER", "85.0"))
HEADROOM = float(os.environ.get("OPT_HEADROOM", "1.5"))
DISK_WASTE_THRESHOLD = float(os.environ.get("OPT_DISK_WASTE_THRESHOLD", "30.0"))
DISK_WASTE_MIN_GB = int(os.environ.get("OPT_DISK_WASTE_MIN_GB", "50"))


def analyze(
    servers: list[Server],
    server_types: list[ServerTypeInfo],
    utilization: dict[str, UtilizationSummary],
) -> list[OptimizationSuggestion]:
    suggestions: list[OptimizationSuggestion] = []

    types_by_provider: dict[str, list[ServerTypeInfo]] = {}
    for st in server_types:
        types_by_provider.setdefault(st.provider, []).append(st)

    for provider_types in types_by_provider.values():
        provider_types.sort(key=lambda t: t.cost_monthly or float("inf"))

    for server in servers:
        util = utilization.get(server.hostname)
        if not util:
            continue

        cpu_avg = util.cpu_avg_7d
        ram_avg = util.ram_avg_7d

        if cpu_avg is None and ram_avg is None:
            continue

        provider_types = types_by_provider.get(server.provider, [])

        # Underutilization → downgrade
        if (
            cpu_avg is not None
            and cpu_avg < CPU_UNDER
            and ram_avg is not None
            and ram_avg < RAM_UNDER
        ):
            suggested = _find_downgrade(server, provider_types, cpu_avg, ram_avg)
            if suggested and suggested.cost_monthly and server.cost_monthly_eur:
                savings = server.cost_monthly_eur - suggested.cost_monthly
                if savings > 0:
                    suggestions.append(
                        OptimizationSuggestion(
                            server_hostname=server.hostname,
                            type="downgrade",
                            severity="info",
                            current_type=server.server_type,
                            suggested_type=suggested.name,
                            current_cost=server.cost_monthly_eur,
                            suggested_cost=suggested.cost_monthly,
                            savings_monthly=round(savings, 2),
                            reason=(
                                f"CPU avg {cpu_avg:.0f}%, "
                                f"RAM avg {ram_avg:.0f}% over 7 days"
                            ),
                            metrics_summary=util,
                        )
                    )
                    continue

        # Overutilization → upgrade
        if (cpu_avg is not None and cpu_avg > CPU_OVER) or (
            ram_avg is not None and ram_avg > RAM_OVER
        ):
            suggested = _find_upgrade(server, provider_types)
            if suggested:
                cost_delta = None
                if suggested.cost_monthly and server.cost_monthly_eur:
                    cost_delta = round(
                        suggested.cost_monthly - server.cost_monthly_eur, 2
                    )
                reasons = []
                if cpu_avg is not None and cpu_avg > CPU_OVER:
                    reasons.append(f"CPU avg {cpu_avg:.0f}%")
                if ram_avg is not None and ram_avg > RAM_OVER:
                    reasons.append(f"RAM avg {ram_avg:.0f}%")
                suggestions.append(
                    OptimizationSuggestion(
                        server_hostname=server.hostname,
                        type="upgrade",
                        severity="warning",
                        current_type=server.server_type,
                        suggested_type=suggested.name,
                        current_cost=server.cost_monthly_eur,
                        suggested_cost=suggested.cost_monthly,
                        savings_monthly=-cost_delta if cost_delta else None,
                        reason=", ".join(reasons) + " over 7 days",
                        metrics_summary=util,
                    )
                )
                continue

        # Disk waste
        if server.metrics and server.metrics.disks:
            for disk in server.metrics.disks:
                total_gb = disk.total_bytes / (1024**3)
                if (
                    total_gb > DISK_WASTE_MIN_GB
                    and disk.usage_percent < DISK_WASTE_THRESHOLD
                ):
                    suggestions.append(
                        OptimizationSuggestion(
                            server_hostname=server.hostname,
                            type="resize_disk",
                            severity="info",
                            current_type=server.server_type,
                            reason=(
                                f"Disk {disk.mountpoint}: "
                                f"{disk.usage_percent:.0f}% used of {total_gb:.0f} GB"
                            ),
                            metrics_summary=util,
                        )
                    )

    return suggestions


def _find_downgrade(
    server: Server,
    provider_types: list[ServerTypeInfo],
    cpu_avg: float,
    ram_avg: float,
) -> ServerTypeInfo | None:
    if not server.cpu_cores or not server.ram_gb:
        return None

    min_cpu = max(1, int((server.cpu_cores * cpu_avg / 100) * HEADROOM))
    min_ram = max(0.5, (server.ram_gb * ram_avg / 100) * HEADROOM)

    for st in provider_types:
        if st.name == server.server_type:
            continue
        if st.cpu_cores >= min_cpu and st.ram_gb >= min_ram:
            if (
                st.cost_monthly
                and server.cost_monthly_eur
                and st.cost_monthly < server.cost_monthly_eur
            ):
                return st
    return None


def _find_upgrade(
    server: Server,
    provider_types: list[ServerTypeInfo],
) -> ServerTypeInfo | None:
    if not server.server_type:
        return None

    found_current = False
    for st in provider_types:
        if st.name == server.server_type:
            found_current = True
            continue
        if found_current:
            return st

    if not found_current and server.cost_monthly_eur:
        for st in provider_types:
            if st.cost_monthly and st.cost_monthly > server.cost_monthly_eur:
                return st
    return None
