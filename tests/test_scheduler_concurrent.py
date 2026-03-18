"""Tests for scheduler concurrency and error handling around advisory locks."""
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from cryptography.fernet import Fernet

from app.config import AppConfig, ConnectorsConfig
from app.crypto import Crypto
from app.scheduler import Scheduler


@pytest.fixture
def crypto():
    return Crypto(key=Fernet.generate_key())


@pytest.fixture
def config():
    return AppConfig(
        customers=[], external_services=[], providers=[], static_hosts=[],
        infra_repo=None, connectors=ConnectorsConfig(),
        poll_interval_seconds=999999,
    )


# =====================================================================
# Advisory Lock / Concurrency
# =====================================================================

class TestAdvisoryLockConcurrency:
    """Test that the asyncio.Lock prevents concurrent execution."""

    @pytest.mark.asyncio
    async def test_concurrent_run_once_skips_second(self, db, crypto, config):
        """When run_once is called twice concurrently, the second is skipped."""
        scheduler = Scheduler(config, db, crypto)
        execution_count = 0
        entered = asyncio.Event()

        original_inner = scheduler._run_once_inner

        async def slow_inner():
            nonlocal execution_count
            execution_count += 1
            entered.set()  # signal that lock is held
            await asyncio.sleep(0.1)
            await original_inner()

        scheduler._run_once_inner = slow_inner

        t1 = asyncio.create_task(scheduler.run_once())
        await entered.wait()  # deterministically wait until t1 holds the lock
        t2 = asyncio.create_task(scheduler.run_once())

        await asyncio.gather(t1, t2)
        assert execution_count == 1

    @pytest.mark.asyncio
    async def test_sequential_runs_both_execute(self, db, crypto, config):
        """Sequential run_once calls should both execute normally."""
        scheduler = Scheduler(config, db, crypto)
        execution_count = 0

        original_inner = scheduler._run_once_inner

        async def counting_inner():
            nonlocal execution_count
            execution_count += 1
            await original_inner()

        scheduler._run_once_inner = counting_inner

        await scheduler.run_once()
        await scheduler.run_once()
        assert execution_count == 2

    @pytest.mark.asyncio
    async def test_advisory_lock_not_acquired_skips(self, db, crypto, config):
        """If advisory lock is not acquired (simulating another replica), run is skipped."""
        scheduler = Scheduler(config, db, crypto)
        execution_count = 0

        original_inner = scheduler._run_once_inner

        async def counting_inner():
            nonlocal execution_count
            execution_count += 1
            await original_inner()

        scheduler._run_once_inner = counting_inner

        # Mock acquire_advisory_lock to return False (another replica holds it)
        with patch.object(db, "acquire_advisory_lock", new_callable=AsyncMock, return_value=False):
            await scheduler.run_once()

        assert execution_count == 0

    @pytest.mark.asyncio
    async def test_advisory_lock_released_after_success(self, db, crypto, config):
        """Advisory lock is released even after successful execution."""
        scheduler = Scheduler(config, db, crypto)

        with patch.object(db, "acquire_advisory_lock", new_callable=AsyncMock, return_value=True) as mock_acquire, \
             patch.object(db, "release_advisory_lock", new_callable=AsyncMock) as mock_release:
            await scheduler.run_once()

        mock_acquire.assert_called_once()
        mock_release.assert_called_once()

    @pytest.mark.asyncio
    async def test_advisory_lock_released_after_failure(self, db, crypto, config):
        """Advisory lock is released even when _run_once_inner raises.

        The try/finally in run_once ensures release_advisory_lock is called
        even if _run_once_inner raises an unhandled exception.
        """
        scheduler = Scheduler(config, db, crypto)

        with patch.object(db, "acquire_advisory_lock", new_callable=AsyncMock, return_value=True) as mock_acquire, \
             patch.object(db, "release_advisory_lock", new_callable=AsyncMock) as mock_release, \
             patch.object(scheduler, "_run_once_inner", new_callable=AsyncMock, side_effect=RuntimeError("boom")):
            # _run_once_inner raises, which propagates through the try/finally
            with pytest.raises(RuntimeError, match="boom"):
                await scheduler.run_once()

        mock_acquire.assert_called_once()
        mock_release.assert_called_once()

    @pytest.mark.asyncio
    async def test_many_concurrent_calls_only_one_runs(self, db, crypto, config):
        """Launching many concurrent run_once calls — only one should execute."""
        scheduler = Scheduler(config, db, crypto)
        execution_count = 0
        entered = asyncio.Event()

        original_inner = scheduler._run_once_inner

        async def slow_inner():
            nonlocal execution_count
            execution_count += 1
            entered.set()  # signal that lock is held
            await asyncio.sleep(0.1)
            await original_inner()

        scheduler._run_once_inner = slow_inner

        # Launch first task and wait until it holds the lock
        tasks = [asyncio.create_task(scheduler.run_once())]
        await entered.wait()

        # Now launch 9 more — all should see the lock held and skip
        for _ in range(9):
            tasks.append(asyncio.create_task(scheduler.run_once()))

        await asyncio.gather(*tasks)
        assert execution_count == 1


# =====================================================================
# Provider Discovery Error Handling
# =====================================================================

class TestProviderDiscoveryErrors:
    """Test that scheduler handles provider discovery errors gracefully."""

    @pytest.mark.asyncio
    async def test_discovery_error_recorded(self, db, crypto, config):
        """If provider discovery raises, error is recorded in collection_runs."""
        encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
        await db.create_admin_provider("hetzner_cloud", "fail-prov", encrypted_creds)

        scheduler = Scheduler(config, db, crypto)

        mock_provider = MagicMock()
        mock_provider.discover_servers = AsyncMock(side_effect=RuntimeError("API timeout"))
        mock_provider.discover_resources = AsyncMock(return_value=[])
        mock_provider.list_server_types = AsyncMock(return_value=[])

        with patch("app.scheduler.create_provider", return_value=mock_provider):
            await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        assert row["status"] == "completed_with_errors"
        errors = json.loads(row["errors"])
        assert any("API timeout" in e for e in errors)

    @pytest.mark.asyncio
    async def test_provider_creation_failure_continues(self, db, crypto, config):
        """If a provider fails to instantiate, scheduler continues with others."""
        encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
        await db.create_admin_provider("nonexistent_type", "bad-prov", encrypted_creds)

        scheduler = Scheduler(config, db, crypto)
        await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        assert row["status"] in ("completed_with_errors", "completed")

    @pytest.mark.asyncio
    async def test_multiple_provider_errors_all_captured(self, db, crypto, config):
        """Errors from multiple providers are all recorded."""
        encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
        await db.create_admin_provider("hetzner_cloud", "prov-1", encrypted_creds)
        await db.create_admin_provider("hetzner_cloud", "prov-2", encrypted_creds)

        scheduler = Scheduler(config, db, crypto)

        call_idx = 0

        async def fail_discover(*args, **kwargs):
            nonlocal call_idx
            call_idx += 1
            raise RuntimeError(f"Discovery error #{call_idx}")

        mock_provider = MagicMock()
        mock_provider.discover_servers = AsyncMock(side_effect=fail_discover)
        mock_provider.discover_resources = AsyncMock(side_effect=fail_discover)
        mock_provider.list_server_types = AsyncMock(return_value=[])

        with patch("app.scheduler.create_provider", return_value=mock_provider):
            await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT errors FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        errors = json.loads(row["errors"])
        assert len(errors) >= 2

    @pytest.mark.asyncio
    async def test_discovery_timeout_handled(self, db, crypto, config):
        """A provider that times out during discovery should be handled gracefully."""
        encrypted_creds = crypto.encrypt(json.dumps({"token": "fake"}))
        await db.create_admin_provider("hetzner_cloud", "slow-prov", encrypted_creds)

        scheduler = Scheduler(config, db, crypto)

        async def hang_forever():
            await asyncio.sleep(9999)

        mock_provider = MagicMock()
        mock_provider.discover_servers = AsyncMock(side_effect=hang_forever)
        mock_provider.discover_resources = AsyncMock(return_value=[])
        mock_provider.list_server_types = AsyncMock(return_value=[])

        # Patch the timeout to something short so the test doesn't hang
        with patch("app.scheduler.create_provider", return_value=mock_provider), \
             patch("app.scheduler._DISCOVERY_TIMEOUT", 0.1):
            await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        assert row["status"] == "completed_with_errors"

    @pytest.mark.asyncio
    async def test_inner_exception_marks_run_failed(self, db, crypto, config):
        """If build_app_config_from_db raises, the run is marked as failed."""
        scheduler = Scheduler(config, db, crypto)

        with patch.object(db, "build_app_config_from_db", side_effect=RuntimeError("DB corrupt")):
            await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT status, errors FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        assert row["status"] == "failed"
        errors = json.loads(row["errors"])
        assert any("DB corrupt" in e for e in errors)

    @pytest.mark.asyncio
    async def test_successful_run_completes(self, db, crypto, config):
        """A clean run with no providers should complete successfully."""
        scheduler = Scheduler(config, db, crypto)
        await scheduler.run_once()

        row = await db._fetchrow(
            "SELECT status FROM collection_runs ORDER BY id DESC LIMIT 1"
        )
        assert row["status"] == "completed"


# =====================================================================
# Scheduler start / stop
# =====================================================================

class TestSchedulerLifecycle:
    """Test the scheduler start/stop lifecycle."""

    @pytest.mark.asyncio
    async def test_start_creates_task(self, db, crypto, config):
        scheduler = Scheduler(config, db, crypto)
        scheduler.start()
        assert scheduler._task is not None
        assert not scheduler._task.done()
        await scheduler.stop()

    @pytest.mark.asyncio
    async def test_stop_cancels_task(self, db, crypto, config):
        scheduler = Scheduler(config, db, crypto)
        scheduler.start()
        await scheduler.stop()
        assert scheduler._task.cancelled() or scheduler._task.done()

    @pytest.mark.asyncio
    async def test_stop_idempotent(self, db, crypto, config):
        """Calling stop twice should not raise."""
        scheduler = Scheduler(config, db, crypto)
        scheduler.start()
        await scheduler.stop()
        await scheduler.stop()  # should be a no-op
