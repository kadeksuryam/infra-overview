"""Tests for scheduler: concurrent lock, metrics collection, error handling."""
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet

from app.config import AppConfig, ConnectorsConfig
from app.crypto import Crypto
from app.db import Database
from app.scheduler import Scheduler, _sanitize_error


@pytest.fixture
async def db(tmp_path):
    database = Database(tmp_path / "scheduler_test.db")
    await database.connect()
    yield database
    await database.close()


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


@pytest.fixture
def bootstrap_config():
    return AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=None, connectors=ConnectorsConfig(),
        poll_interval_seconds=999999,
    )


# --- Concurrent lock ---

@pytest.mark.asyncio
async def test_concurrent_run_once_skips(db, crypto, bootstrap_config):
    """Second run_once call should be skipped if first is still running."""
    scheduler = Scheduler(bootstrap_config, db, crypto)
    call_count = 0

    original_inner = scheduler._run_once_inner

    async def slow_inner():
        nonlocal call_count
        call_count += 1
        await asyncio.sleep(0.2)
        await original_inner()

    scheduler._run_once_inner = slow_inner

    # Launch two concurrent calls
    t1 = asyncio.create_task(scheduler.run_once())
    await asyncio.sleep(0.01)  # let first acquire lock
    t2 = asyncio.create_task(scheduler.run_once())

    await asyncio.gather(t1, t2)
    assert call_count == 1  # second was skipped


@pytest.mark.asyncio
async def test_sequential_run_once_both_execute(db, crypto, bootstrap_config):
    """Sequential run_once calls should both execute."""
    scheduler = Scheduler(bootstrap_config, db, crypto)
    call_count = 0

    original_inner = scheduler._run_once_inner

    async def counting_inner():
        nonlocal call_count
        call_count += 1
        await original_inner()

    scheduler._run_once_inner = counting_inner

    await scheduler.run_once()
    await scheduler.run_once()
    assert call_count == 2


# --- Metrics collection ---

@pytest.mark.asyncio
async def test_metrics_collection_in_scheduler(db, crypto, bootstrap_config):
    """Scheduler should run without errors when a customer has node metrics configured."""
    await db.create_admin_customer("Acme", "acme", node_exporter_port=9100, cadvisor_port=8080)

    scheduler = Scheduler(bootstrap_config, db, crypto)
    # Should complete without errors (no servers to scrape)
    await scheduler.run_once()


@pytest.mark.asyncio
async def test_prometheus_disabled_by_default(db, crypto, bootstrap_config):
    """When no connectors configured, scheduler should still complete."""
    scheduler = Scheduler(bootstrap_config, db, crypto)
    await scheduler.run_once()
    # Verify collection run was logged
    count = await db._fetchval("SELECT COUNT(*) FROM collection_runs")
    assert count >= 1


# --- Error handling / resilience ---

@pytest.mark.asyncio
async def test_provider_creation_failure_continues(db, crypto, bootstrap_config):
    """Scheduler should continue if a provider fails to instantiate."""
    # Add a provider with an unknown type to trigger creation failure
    encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
    await db.create_admin_provider("nonexistent_type", "bad-provider", encrypted_creds)

    scheduler = Scheduler(bootstrap_config, db, crypto)
    await scheduler.run_once()

    # Should complete (with errors logged)
    row = await db._fetchrow(
        "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    assert row["status"] in ("completed_with_errors", "completed")


@pytest.mark.asyncio
async def test_provider_discovery_exception_recorded(db, crypto, bootstrap_config):
    """If a provider's discover_servers raises, error should be recorded."""
    encrypted_creds = crypto.encrypt(json.dumps({"token": "fake-token"}))
    await db.create_admin_provider("hetzner_cloud", "fail-provider", encrypted_creds)

    scheduler = Scheduler(bootstrap_config, db, crypto)

    # Mock the provider to raise during discovery
    with patch("app.scheduler.create_provider") as mock_create:
        mock_provider = MagicMock()
        mock_provider.discover_servers = AsyncMock(side_effect=RuntimeError("API down"))
        mock_provider.discover_resources = AsyncMock(return_value=[])
        mock_provider.list_server_types = AsyncMock(return_value=[])
        mock_create.return_value = mock_provider

        await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    assert row["status"] == "completed_with_errors"
    errors = json.loads(row["errors"])
    assert any("API down" in e for e in errors)


@pytest.mark.asyncio
async def test_connector_failure_does_not_crash_scheduler(db, crypto, bootstrap_config):
    """If a connector raises, scheduler should continue and record the error."""
    # Need a customer with connectors so create_connectors is called
    await db.create_admin_customer("Acme", "acme", prometheus_url="http://prom:9090")

    scheduler = Scheduler(bootstrap_config, db, crypto)

    # Patch _run_connectors_per_customer to simulate a connector failure
    async def fake_run_connectors(customers, customer_connectors, errors):
        errors.append("HealthcheckConnector for acme failed: Connection refused")
        return []

    with patch.object(scheduler, "_run_connectors_per_customer", side_effect=fake_run_connectors):
        await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    assert row["status"] == "completed_with_errors"
    errors = json.loads(row["errors"])
    assert any("Connection refused" in e for e in errors)


@pytest.mark.asyncio
async def test_hostcfg_failure_does_not_crash_scheduler(db, crypto):
    """If hostcfg collection fails, scheduler should continue."""
    from app.config import InfraRepoConfig
    config = AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=InfraRepoConfig(
            url="git@example.com:test.git", branch="main",
            hostcfg_path="/nonexistent/path", peers_path="/nonexistent/peers.yml",
        ),
        connectors=ConnectorsConfig(),
        poll_interval_seconds=999999,
    )
    scheduler = Scheduler(config, db, crypto)
    await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT status FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    # Should complete (possibly with errors from hostcfg)
    assert row["status"] in ("completed", "completed_with_errors")


@pytest.mark.asyncio
async def test_scheduler_start_stop(db, crypto, bootstrap_config):
    """Scheduler start/stop should not raise."""
    scheduler = Scheduler(bootstrap_config, db, crypto)
    scheduler.start()
    assert scheduler._task is not None
    await scheduler.stop()
    assert scheduler._task.cancelled() or scheduler._task.done()


@pytest.mark.asyncio
async def test_collection_run_status_on_complete_success(db, crypto, bootstrap_config):
    """When everything succeeds, status should be 'completed'."""
    scheduler = Scheduler(bootstrap_config, db, crypto)
    await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT status FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    assert row["status"] == "completed"


@pytest.mark.asyncio
async def test_inner_exception_marks_run_failed(db, crypto, bootstrap_config):
    """If _run_once_inner raises unexpectedly, run should be marked failed."""
    scheduler = Scheduler(bootstrap_config, db, crypto)

    with patch.object(scheduler.db, "build_app_config_from_db", side_effect=RuntimeError("DB corrupt")):
        await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    assert row["status"] == "failed"
    errors = json.loads(row["errors"])
    assert any("DB corrupt" in e for e in errors)


@pytest.mark.asyncio
async def test_multiple_provider_errors_all_recorded(db, crypto, bootstrap_config):
    """Multiple provider failures should all be recorded in errors list."""
    encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
    await db.create_admin_provider("hetzner_cloud", "provider-a", encrypted_creds)
    await db.create_admin_provider("hetzner_cloud", "provider-b", encrypted_creds)

    scheduler = Scheduler(bootstrap_config, db, crypto)

    call_count = 0

    async def fail_discover(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        raise RuntimeError(f"Provider error {call_count}")

    with patch("app.scheduler.create_provider") as mock_create:
        mock_provider = MagicMock()
        mock_provider.discover_servers = AsyncMock(side_effect=fail_discover)
        mock_provider.discover_resources = AsyncMock(side_effect=fail_discover)
        mock_provider.list_server_types = AsyncMock(return_value=[])
        mock_create.return_value = mock_provider

        await scheduler.run_once()

    row = await db._fetchrow(
        "SELECT errors FROM collection_runs ORDER BY id DESC LIMIT 1"
    )
    errors = json.loads(row["errors"])
    # At least 2 errors (one per provider for server discovery)
    assert len(errors) >= 2


# --- Credential sanitization ---

def test_sanitize_error_removes_token():
    msg = "Failed: token='sk-abc123xyz' in request"
    sanitized = _sanitize_error(msg)
    assert "sk-abc123xyz" not in sanitized
    assert "token=***" in sanitized


def test_sanitize_error_removes_password():
    msg = "Auth failed: password=mysecretpass"
    sanitized = _sanitize_error(msg)
    assert "mysecretpass" not in sanitized
    assert "password=***" in sanitized


def test_sanitize_error_removes_api_key():
    msg = "Error: api_key: my-key-value other stuff"
    sanitized = _sanitize_error(msg)
    assert "my-key-value" not in sanitized


def test_sanitize_error_preserves_non_sensitive():
    msg = "Connection refused to host example.com:443"
    assert _sanitize_error(msg) == msg
