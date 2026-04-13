"""Cost optimization engine — rule-based right-sizing analysis.

Thresholds are loaded from the DB (AppSetting) on each run, falling back
to environment variables and then hardcoded defaults.
"""
from __future__ import annotations

import logging

from core.dtos import (
    OptimizationSuggestion,
    Server,
    ServerTypeInfo,
    UtilizationSummary,
)

logger = logging.getLogger(__name__)


def _load_thresholds() -> dict[str, float]:
    """Load optimization thresholds from DB → env → defaults."""
    from admin_panel.repositories import get_all_settings

    settings = get_all_settings()
    return {
        "cpu_under": float(settings.get("opt_cpu_under", "20")),
        "ram_under": float(settings.get("opt_ram_under", "50")),
        "cpu_over": float(settings.get("opt_cpu_over", "80")),
        "ram_over": float(settings.get("opt_ram_over", "85")),
        "headroom": float(settings.get("opt_headroom", "1.5")),
        "disk_waste_threshold": float(settings.get("opt_disk_waste_threshold", "30")),
        "disk_waste_min_gb": float(settings.get("opt_disk_waste_min_gb", "50")),
    }


def analyze(
    servers: list[Server],
    server_types: list[ServerTypeInfo],
    utilization: dict[str, UtilizationSummary],
) -> list[OptimizationSuggestion]:
    t = _load_thresholds()
    suggestions: list[OptimizationSuggestion] = []

    types_by_provider: dict[str, list[ServerTypeInfo]] = {}
    for st in server_types:
        types_by_provider.setdefault(st.provider, []).append(st)

    for provider_types in types_by_provider.values():
        provider_types.sort(key=lambda t_: t_.cost_monthly or float("inf"))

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
            and cpu_avg < t["cpu_under"]
            and ram_avg is not None
            and ram_avg < t["ram_under"]
        ):
            suggested = _find_downgrade(
                server, provider_types, cpu_avg, ram_avg, t["headroom"]
            )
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
        if (cpu_avg is not None and cpu_avg > t["cpu_over"]) or (
            ram_avg is not None and ram_avg > t["ram_over"]
        ):
            suggested = _find_upgrade(server, provider_types)
            if suggested:
                cost_delta = None
                if suggested.cost_monthly and server.cost_monthly_eur:
                    cost_delta = round(
                        suggested.cost_monthly - server.cost_monthly_eur, 2
                    )
                reasons = []
                if cpu_avg is not None and cpu_avg > t["cpu_over"]:
                    reasons.append(f"CPU avg {cpu_avg:.0f}%")
                if ram_avg is not None and ram_avg > t["ram_over"]:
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
                    total_gb > t["disk_waste_min_gb"]
                    and disk.usage_percent < t["disk_waste_threshold"]
                ):
                    used_gb = total_gb * disk.usage_percent / 100
                    suggested = _find_disk_downgrade(
                        server, provider_types, used_gb, t["headroom"],
                    )
                    savings = None
                    if (
                        suggested
                        and suggested.cost_monthly
                        and server.cost_monthly_eur
                    ):
                        savings = round(
                            server.cost_monthly_eur - suggested.cost_monthly, 2
                        )
                    suggestions.append(
                        OptimizationSuggestion(
                            server_hostname=server.hostname,
                            type="resize_disk",
                            severity="info",
                            current_type=server.server_type,
                            suggested_type=suggested.name if suggested else None,
                            current_cost=server.cost_monthly_eur,
                            suggested_cost=(
                                suggested.cost_monthly if suggested else None
                            ),
                            savings_monthly=savings if savings and savings > 0 else None,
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
    headroom: float = 1.5,
) -> ServerTypeInfo | None:
    if not server.cpu_cores or not server.ram_gb:
        return None

    min_cpu = max(1, int((server.cpu_cores * cpu_avg / 100) * headroom))
    min_ram = max(0.5, (server.ram_gb * ram_avg / 100) * headroom)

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


def _find_disk_downgrade(
    server: Server,
    provider_types: list[ServerTypeInfo],
    used_gb: float,
    headroom: float = 1.5,
) -> ServerTypeInfo | None:
    """Find a cheaper server type whose disk fits the actual usage (with headroom)."""
    min_disk = max(20, int(used_gb * headroom))
    min_cpu = server.cpu_cores or 1
    min_ram = server.ram_gb or 0.5

    for st in provider_types:
        if st.name == server.server_type:
            continue
        if st.disk_gb is None:
            continue
        if st.disk_gb >= min_disk and st.cpu_cores >= min_cpu and st.ram_gb >= min_ram:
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
