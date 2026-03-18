"""Tests for HealthTracker — incident tracking and uptime calculation."""
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

from app.health.tracker import HealthTracker
from app.models import HealthStatus


def _make_check(name="http://10.0.0.1/health", status="up", check_type="http", response_time_ms=42, last_check=None):
    return HealthStatus(
        source="probe",
        name=name,
        status=status,
        check_type=check_type,
        response_time_ms=response_time_ms,
        last_check=last_check or datetime.now(timezone.utc),
    )


def _make_db():
    """Create a mock DB with all required health history methods."""
    db = MagicMock()
    db.insert_health_checks = AsyncMock()
    db.get_last_status_before = AsyncMock(return_value=None)
    db.get_open_incident_for_check = AsyncMock(return_value=None)
    db.open_incident = AsyncMock(return_value=1)
    db.close_incident = AsyncMock()
    db.compute_uptime = AsyncMock(return_value={
        "uptime_24h": 99.5, "uptime_7d": 98.0, "uptime_30d": 97.0,
        "total_checks_24h": 288, "total_checks_7d": 2016, "total_checks_30d": 8640,
    })
    db.store_uptime_cache = AsyncMock()
    db.prune_health_history = AsyncMock()
    return db


@pytest.mark.asyncio
async def test_record_inserts_checks():
    """Health checks should be inserted into history."""
    db = _make_db()
    tracker = HealthTracker(db)
    checks = [_make_check(), _make_check(name="10.0.0.1:5432", check_type="tcp")]

    await tracker.record_and_track("customer-a", "app-prod", checks)

    db.insert_health_checks.assert_called_once()
    args = db.insert_health_checks.call_args
    assert args[0][0] == "customer-a"
    assert len(args[0][1]) == 2


@pytest.mark.asyncio
async def test_no_transition_no_incident():
    """When previous status is the same, no incident should be opened."""
    db = _make_db()
    db.get_last_status_before.return_value = "up"
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check(status="up")])

    db.open_incident.assert_not_called()
    db.close_incident.assert_not_called()


@pytest.mark.asyncio
async def test_up_to_down_opens_incident():
    """Transition from up to down should open an incident."""
    db = _make_db()
    db.get_last_status_before.return_value = "up"
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check(status="down")])

    db.open_incident.assert_called_once()
    call_kwargs = db.open_incident.call_args[1]
    assert call_kwargs["customer_slug"] == "customer-a"
    assert call_kwargs["hostname"] == "app-prod"
    assert call_kwargs["previous_status"] == "up"
    assert call_kwargs["incident_status"] == "down"


@pytest.mark.asyncio
async def test_down_to_up_closes_incident():
    """Transition from down to up should close the open incident."""
    db = _make_db()
    db.get_last_status_before.return_value = "down"
    started = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.get_open_incident_for_check.return_value = {
        "id": 42,
        "started_at": started,
    }
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check(status="up")])

    db.close_incident.assert_called_once()
    call_args = db.close_incident.call_args[0]
    assert call_args[0] == 42  # incident_id
    assert call_args[2] > 0  # duration_seconds > 0


@pytest.mark.asyncio
async def test_first_check_no_transition():
    """First check (no previous status) should not trigger an incident."""
    db = _make_db()
    db.get_last_status_before.return_value = None
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check(status="down")])

    db.open_incident.assert_not_called()


@pytest.mark.asyncio
async def test_uptime_cache_updated():
    """Uptime cache should be updated after recording checks."""
    db = _make_db()
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check()])

    db.compute_uptime.assert_called_once()
    db.store_uptime_cache.assert_called_once()
    entries = db.store_uptime_cache.call_args[0][0]
    assert len(entries) == 1
    assert entries[0]["hostname"] == "app-prod"
    assert entries[0]["uptime_24h"] == 99.5


@pytest.mark.asyncio
async def test_empty_checks_noop():
    """Empty checks list should be a no-op."""
    db = _make_db()
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [])

    db.insert_health_checks.assert_not_called()


@pytest.mark.asyncio
async def test_prune_delegates():
    """prune() should delegate to db.prune_health_history()."""
    db = _make_db()
    tracker = HealthTracker(db)

    await tracker.prune(max_days=60)

    db.prune_health_history.assert_called_once_with(60)


@pytest.mark.asyncio
async def test_multiple_checks_tracked():
    """Multiple checks should each get tracked independently."""
    db = _make_db()
    db.get_last_status_before.side_effect = ["up", "up"]
    tracker = HealthTracker(db)

    checks = [
        _make_check(name="http://10.0.0.1/health", status="down"),
        _make_check(name="10.0.0.1:5432", status="down", check_type="tcp"),
    ]
    await tracker.record_and_track("customer-a", "app-prod", checks)

    assert db.open_incident.call_count == 2
    assert db.compute_uptime.call_count == 2


@pytest.mark.asyncio
async def test_down_to_up_no_open_incident():
    """Down to up transition with no open incident should not error."""
    db = _make_db()
    db.get_last_status_before.return_value = "down"
    db.get_open_incident_for_check.return_value = None  # no open incident found
    tracker = HealthTracker(db)

    await tracker.record_and_track("customer-a", "app-prod", [_make_check(status="up")])

    db.close_incident.assert_not_called()


@pytest.mark.asyncio
async def test_check_type_falls_back_to_source():
    """When check_type is None, should fall back to source."""
    db = _make_db()
    tracker = HealthTracker(db)

    check = HealthStatus(
        source="healthcheck", name="http://10.0.0.1/health",
        status="up", check_type=None,
        last_check=datetime.now(timezone.utc),
    )
    await tracker.record_and_track("customer-a", "app-prod", [check])

    inserted = db.insert_health_checks.call_args[0][1]
    assert inserted[0]["check_type"] == "healthcheck"
