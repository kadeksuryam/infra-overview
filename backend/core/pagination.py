"""Legacy pagination envelope.

The old FastAPI app used `{items, total, total_filtered, limit, offset}`. The
React SPA already expects that shape, and the public API contract has to stay
stable, so we subclass `BasePagination` rather than use DRF's defaults which
return `next`/`previous` URLs.
"""
from __future__ import annotations

from typing import Any

from rest_framework.pagination import BasePagination
from rest_framework.response import Response


class LegacyEnvelopePagination(BasePagination):
    default_limit = 50
    max_limit = 200

    def paginate_queryset(self, queryset, request, view=None):
        self._limit = self._clamp_int(
            request.query_params.get("limit"), self.default_limit, 1, self.max_limit
        )
        self._offset = self._clamp_int(request.query_params.get("offset"), 0, 0, None)
        # queryset may be a list (we often paginate serialized dicts from
        # the JSON blob customers table) or a QuerySet; both slice the same.
        self._total = len(queryset) if hasattr(queryset, "__len__") else queryset.count()
        return list(queryset[self._offset : self._offset + self._limit])

    def get_paginated_response(self, data: list[Any]) -> Response:
        return Response(
            {
                "items": data,
                "total": self._total,
                "total_filtered": self._total,
                "limit": self._limit,
                "offset": self._offset,
            }
        )

    @staticmethod
    def _clamp_int(
        raw: str | None, default: int, lo: int, hi: int | None
    ) -> int:
        try:
            value = int(raw) if raw is not None else default
        except (TypeError, ValueError):
            value = default
        value = max(lo, value)
        if hi is not None:
            value = min(hi, value)
        return value


def paginate(items: list[Any], limit: int | None, offset: int | None) -> dict[str, Any]:
    """Helper for views that build lists outside a DRF QuerySet."""
    lim = max(1, min(int(limit or 50), 200))
    off = max(0, int(offset or 0))
    total = len(items)
    return {
        "items": items[off : off + lim],
        "total": total,
        "total_filtered": total,
        "limit": lim,
        "offset": off,
    }
