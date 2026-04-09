"""Sync port of legacy tests/test_health_tracker.py.

Verifies the same semantics:
- inserts checks
- detects up→down transitions and opens incidents
- detects down→up transitions and closes incidents (only when an open
  incident exists for that check)
- non-status-change is a no-op
- first check (no previous status) is a no-op
- check_type falls back to source when None
- empty checks list is a no-op
- uptime cache is refreshed after each check
- prune() delegates to the repository
"""
from datetime import datetime, timedelta, timezone

import pytest

from core.dtos import HealthStatus
from health import repositories as repo
from health.tracker import HealthTracker

pytestmark = pytest.mark.django_db


def _make_check(
    name="http://10.0.0.1/health",
    status="up",
    check_type="http",
    response_time_ms=42,
    last_check=None,
):
    return HealthStatus(
        source="probe",
        name=name,
        status=status,
        check_type=check_type,
        response_time_ms=response_time_ms,
        last_check=last_check or datetime.now(timezone.utc),
    )


def _seed_history(hostname: str, check_name: str, status: str, when: datetime) -> None:
    repo.insert_health_checks(
        "customer-a",
        [
            {
                "hostname": hostname,
                "check_name": check_name,
                "check_type": "http",
                "status": status,
                "checked_at": when,
            }
        ],
    )


def test_record_inserts_checks():
    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(), _make_check(name="10.0.0.1:5432", check_type="tcp")]
    )
    rows = list(
        repo.HealthCheckHistory.objects.filter(hostname="app-prod").values("check_name")
    )
    assert len(rows) == 2


def test_no_transition_no_incident():
    when_old = datetime.now(timezone.utc) - timedelta(minutes=5)
    _seed_history("app-prod", "http://10.0.0.1/health", "up", when_old)

    HealthTracker().record_and_track("customer-a", "app-prod", [_make_check(status="up")])

    assert (
        repo.HealthIncident.objects.filter(
            hostname="app-prod", check_name="http://10.0.0.1/health"
        ).count()
        == 0
    )


def test_up_to_down_opens_incident():
    when_old = datetime.now(timezone.utc) - timedelta(minutes=5)
    _seed_history("app-prod", "http://10.0.0.1/health", "up", when_old)

    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(status="down")]
    )

    incidents = list(
        repo.HealthIncident.objects.filter(hostname="app-prod").values()
    )
    assert len(incidents) == 1
    assert incidents[0]["previous_status"] == "up"
    assert incidents[0]["incident_status"] == "down"
    assert incidents[0]["ended_at"] is None


def test_down_to_up_closes_incident():
    started = datetime.now(timezone.utc) - timedelta(minutes=5)
    _seed_history("app-prod", "http://10.0.0.1/health", "down", started)
    repo.open_incident(
        customer_slug="customer-a",
        hostname="app-prod",
        check_name="http://10.0.0.1/health",
        check_type="http",
        started_at=started,
        previous_status="up",
        incident_status="down",
    )

    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(status="up")]
    )

    closed = list(
        repo.HealthIncident.objects.filter(hostname="app-prod").values()
    )
    assert len(closed) == 1
    assert closed[0]["ended_at"] is not None
    assert closed[0]["duration_seconds"] >= 0


def test_first_check_no_transition():
    """No prior history → no incident even if the new status is down."""
    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(status="down")]
    )
    assert repo.HealthIncident.objects.filter(hostname="app-prod").count() == 0


def test_uptime_cache_updated():
    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(status="up")]
    )
    cached = list(
        repo.CachedUptime.objects.filter(hostname="app-prod").values()
    )
    assert len(cached) == 1
    assert cached[0]["check_name"] == "http://10.0.0.1/health"
    assert cached[0]["uptime_24h"] == 100.0  # 1 of 1 up


def test_empty_checks_noop():
    HealthTracker().record_and_track("customer-a", "app-prod", [])
    assert repo.HealthCheckHistory.objects.count() == 0


def test_prune_delegates(monkeypatch):
    called = {}

    def fake_prune(max_days):
        called["max_days"] = max_days

    monkeypatch.setattr(
        "health.tracker.repo.prune_health_history", fake_prune
    )
    HealthTracker().prune(max_days=60)
    assert called == {"max_days": 60}


def test_multiple_checks_tracked():
    when_old = datetime.now(timezone.utc) - timedelta(minutes=5)
    _seed_history("app-prod", "http://10.0.0.1/health", "up", when_old)
    _seed_history("app-prod", "10.0.0.1:5432", "up", when_old)

    HealthTracker().record_and_track(
        "customer-a",
        "app-prod",
        [
            _make_check(name="http://10.0.0.1/health", status="down"),
            _make_check(name="10.0.0.1:5432", status="down", check_type="tcp"),
        ],
    )
    assert repo.HealthIncident.objects.filter(hostname="app-prod").count() == 2


def test_down_to_up_no_open_incident():
    """If there's no open incident, the up event doesn't crash."""
    when_old = datetime.now(timezone.utc) - timedelta(minutes=5)
    _seed_history("app-prod", "http://10.0.0.1/health", "down", when_old)
    HealthTracker().record_and_track(
        "customer-a", "app-prod", [_make_check(status="up")]
    )
    # No incident was open, so none gets created/closed
    assert repo.HealthIncident.objects.count() == 0


def test_check_type_falls_back_to_source():
    when_old = datetime.now(timezone.utc) - timedelta(minutes=5)
    HealthTracker().record_and_track(
        "customer-a",
        "app-prod",
        [
            HealthStatus(
                source="healthcheck",
                name="http://10.0.0.1/health",
                status="up",
                check_type=None,
                last_check=datetime.now(timezone.utc),
            )
        ],
    )
    inserted = list(
        repo.HealthCheckHistory.objects.filter(hostname="app-prod").values("check_type")
    )
    assert inserted[0]["check_type"] == "healthcheck"
