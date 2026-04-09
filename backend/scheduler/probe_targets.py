"""Prometheus http_sd_configs endpoint — port of `app/api/probe_targets.py`.

THIS ENDPOINT'S RESPONSE CONTRACT IS FROZEN. Prometheus is already polling
`/api/probe-targets/<module>` every 30 seconds in production. The response
shape MUST stay `[{"targets": [...], "labels": {...}}]` exactly. A parity
test in tests/test_probe_targets.py asserts the JSON shape against a
fixture from the legacy app — do not modify either side without first
updating that fixture.

No auth, no throttle, no CSRF — Prometheus is unauthenticated.
"""
from __future__ import annotations

import json
import logging

from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from admin_panel.repositories import list_admin_customers_with_decrypted_endpoints
from core.crypto import get_crypto

logger = logging.getLogger(__name__)


@api_view(["GET"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([])
def probe_targets(request: Request, module: str) -> Response:
    rows = list_admin_customers_with_decrypted_endpoints(get_crypto())
    result: list[dict] = []
    seen: set[str] = set()

    for row in rows:
        raw = row.get("healthcheck_endpoints")
        if not raw:
            continue
        try:
            endpoints = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue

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

            result.append({"targets": [target], "labels": labels})

    return Response(result)
