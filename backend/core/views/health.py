"""Unauthenticated health probe — stub for Phase 1.

Phase 7 replaces this with the full implementation that returns
`scheduler_running` and `last_updated` from the DB.
"""
from __future__ import annotations

from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def health(request) -> JsonResponse:
    return JsonResponse({"status": "ok", "scheduler_running": None, "last_updated": None})
