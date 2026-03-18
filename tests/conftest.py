import os

import pytest

from app.db import Database

_TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "")

_ALL_TABLES = (
    "customers, collection_runs, admin_providers, admin_customers, "
    "admin_static_hosts, admin_external_services, cached_utilization, "
    "cached_optimizations, server_type_catalog, cached_trends, "
    "revoked_sessions, schema_version, "
    "health_check_history, health_incidents, cached_uptime, "
    "server_cost_overrides"
)


@pytest.fixture(autouse=True)
def _clear_api_cache():
    """Reset the API-layer customer cache between tests to prevent cross-test pollution."""
    from app.api.routes import invalidate_customer_cache
    invalidate_customer_cache()
    yield
    invalidate_customer_cache()


@pytest.fixture
def pg_dsn():
    """Return the PostgreSQL DSN for tests, or skip if not available."""
    if not _TEST_DB_URL:
        pytest.skip("TEST_DATABASE_URL not set — requires PostgreSQL")
    return _TEST_DB_URL


@pytest.fixture
async def db(pg_dsn):
    """Provide a clean PostgreSQL database for each test."""
    database = Database(pg_dsn)
    await database.connect()
    yield database
    # Clean up all tables for test isolation
    async with database._pool.acquire() as conn:
        await conn.execute(f"TRUNCATE {_ALL_TABLES} CASCADE")
    await database.close()


