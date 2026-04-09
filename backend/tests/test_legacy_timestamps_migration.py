"""Regression tests for inventory.0002_convert_legacy_text_timestamps.

Verifies the migration runs successfully and is idempotent: every legacy
TEXT timestamp column ends up as TIMESTAMPTZ, and re-running the
conversion SQL on a TIMESTAMPTZ column is a safe no-op.
"""
import importlib

import pytest
from django.db import connection

# Migration filenames start with a digit, so importlib is needed.
_migration_module = importlib.import_module(
    "inventory.migrations.0002_convert_legacy_text_timestamps"
)
build_alter_sql = _migration_module.build_alter_sql

pytestmark = pytest.mark.django_db


_EXPECTED = [
    ("customers", "updated_at"),
    ("collection_runs", "started_at"),
    ("collection_runs", "finished_at"),
    ("admin_providers", "last_sync_at"),
    ("admin_providers", "created_at"),
    ("admin_providers", "updated_at"),
    ("admin_customers", "created_at"),
    ("admin_customers", "updated_at"),
    ("admin_static_hosts", "created_at"),
    ("admin_static_hosts", "updated_at"),
    ("admin_external_services", "created_at"),
    ("admin_external_services", "updated_at"),
    ("server_type_catalog", "updated_at"),
    ("server_cost_overrides", "updated_at"),
    ("cached_utilization", "updated_at"),
    ("cached_optimizations", "updated_at"),
    ("cached_trends", "updated_at"),
    ("cached_uptime", "updated_at"),
]


def _column_types() -> dict[tuple[str, str], str]:
    placeholders = ", ".join(["(%s, %s)"] * len(_EXPECTED))
    flat: list[str] = [v for pair in _EXPECTED for v in pair]
    with connection.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name, data_type "
            "FROM information_schema.columns "
            f"WHERE (table_name, column_name) IN ({placeholders})",
            flat,
        )
        return {(t, c): dt for t, c, dt in cur.fetchall()}


def test_all_legacy_timestamp_columns_are_timestamptz():
    """After running every migration on a fresh test DB, all of the
    legacy TEXT timestamp columns must be TIMESTAMPTZ."""
    types = _column_types()
    missing = [f"{t}.{c}" for (t, c) in _EXPECTED if (t, c) not in types]
    wrong = [
        f"{t}.{c}={types[(t, c)]}"
        for (t, c) in _EXPECTED
        if types.get((t, c)) and types[(t, c)] != "timestamp with time zone"
    ]
    assert not missing, f"Columns missing: {missing}"
    assert not wrong, f"Columns not TIMESTAMPTZ: {wrong}"


def test_migration_sql_is_idempotent():
    """Running the conversion SQL a second time on already-converted columns
    must succeed without errors and not change types."""
    sql = build_alter_sql()
    with connection.cursor() as cur:
        cur.execute(sql)
    types = _column_types()
    for table, col in _EXPECTED:
        assert types[(table, col)] == "timestamp with time zone", (
            f"{table}.{col} was {types[(table, col)]} after re-running ALTER"
        )
