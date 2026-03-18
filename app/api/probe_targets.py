"""Prometheus http_sd_configs endpoint for blackbox_exporter probe targets.

Serves at /api/probe-targets/{module} — no auth required since Prometheus
needs unauthenticated access. Returns one target group per probe target,
each with its own labels (project, env, service).
"""
from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from fastapi import APIRouter, Depends, Request

if TYPE_CHECKING:
    from app.db import Database

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/probe-targets", tags=["Probe Targets"])


def _get_db(request: Request):
    return request.app.state.db


@router.get(
    "/{module}",
    summary="Probe targets for Prometheus http_sd_configs",
    description="Returns blackbox_exporter probe targets in Prometheus http_sd_configs format. "
                "Each target is a separate group with its own labels (project, env, service). "
                "Module should be one of: http_2xx, tcp_connect, icmp.",
    response_description="List of target groups in Prometheus http_sd format",
)
async def probe_targets(
    module: str,
    request: Request,
    db: Database = Depends(_get_db),
):
    """Serve probe targets for Prometheus http_sd_configs.

    No auth required — Prometheus needs unauthenticated access.
    Returns [] for unknown modules (Prometheus handles empty target lists gracefully).
    """
    crypto = getattr(request.app.state, "crypto", None)
    return await collect_probe_targets(db, crypto, module)


async def collect_probe_targets(db, crypto, module: str) -> list[dict]:
    """Collect probe targets for a specific module from all admin customers.

    Returns one target group per target, each with labels:
      {"targets": ["10.0.0.4:5432"], "labels": {"project": "...", "env": "...", "service": "..."}}
    """
    rows = await db.list_admin_customers()
    result: list[dict] = []
    seen: set[str] = set()

    for row in rows:
        raw = row.get("healthcheck_endpoints")
        if not raw:
            continue
        try:
            decrypted = raw
            if crypto:
                try:
                    decrypted = crypto.decrypt(raw)
                except Exception:
                    pass
            endpoints = json.loads(decrypted)
            for ep in endpoints:
                if ep.get("module", "http_2xx") != module:
                    continue
                target = ep.get("target", "")
                if not target or target in seen:
                    continue
                seen.add(target)

                labels: dict[str, str] = {}
                if ep.get("project"):
                    labels["project"] = ep["project"]
                if ep.get("env"):
                    labels["env"] = ep["env"]
                if ep.get("service"):
                    labels["service"] = ep["service"]

                result.append({
                    "targets": [target],
                    "labels": labels,
                })
        except (json.JSONDecodeError, TypeError):
            continue

    return result
