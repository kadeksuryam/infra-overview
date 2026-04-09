"""Convert TEXT timestamps from the legacy schema to TIMESTAMPTZ.

The legacy FastAPI app stored every `*_at` column as TEXT (ISO-8601 strings).
The new Django models declare them as `DateTimeField`, which creates
`TIMESTAMPTZ` on a fresh deploy. When attaching to an existing legacy
database via `migrate --fake-initial`, the column types are still TEXT and
Django's queries fail with:

    operator does not exist: text < timestamp with time zone

This migration runs an idempotent ALTER on each affected column. The
`information_schema.columns` check makes it a no-op when the column is
already TIMESTAMPTZ — so a fresh deploy is unaffected, and a legacy
deploy gets converted in place. Postgres' `column::timestamptz` cast
parses ISO-8601 strings the legacy app wrote.

Touches columns across `inventory`, `admin_panel`, `analytics`, and
`health` apps via `RunSQL`, which is allowed across app boundaries.
"""
from django.db import migrations


_COLUMNS_TO_CONVERT: list[tuple[str, str]] = [
    # (table_name, column_name)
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


def build_alter_sql() -> str:
    """Build the cross-app idempotent ALTER SQL. Public so tests can re-run
    it to verify idempotency."""
    statements: list[str] = []
    for table, column in _COLUMNS_TO_CONVERT:
        statements.append(
            f"""
DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_name = '{table}'
          AND column_name = '{column}'
          AND data_type = 'text'
    ) THEN
        EXECUTE 'ALTER TABLE {table} ALTER COLUMN {column} TYPE timestamptz USING NULLIF({column}, '''')::timestamptz';
    END IF;
END $$;
"""
        )
    return "\n".join(statements)


class Migration(migrations.Migration):
    """Cross-app schema migration. Depends on every initial migration so
    Django's graph knows the legacy tables exist before we ALTER them."""

    dependencies = [
        ("inventory", "0001_initial"),
        ("admin_panel", "0001_initial"),
        ("analytics", "0001_initial"),
        ("health", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql=build_alter_sql(),
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
