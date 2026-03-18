"""Tests for the probe-targets API endpoint (Prometheus http_sd_configs)."""
import json
import pytest
from unittest.mock import AsyncMock, MagicMock

from app.api.probe_targets import collect_probe_targets


@pytest.mark.asyncio
async def test_http_targets_with_labels():
    """HTTP targets should include per-target labels."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app-prod", "target": "http://10.0.0.1/health", "module": "http_2xx",
                 "project": "pv-site", "env": "prod", "service": "web"},
                {"hostname": "db-prod", "target": "10.0.0.2:5432", "module": "tcp_connect",
                 "project": "pv-site", "env": "prod", "service": "postgres"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert len(result) == 1
    assert result[0]["targets"] == ["http://10.0.0.1/health"]
    assert result[0]["labels"] == {"project": "pv-site", "env": "prod", "service": "web"}


@pytest.mark.asyncio
async def test_tcp_targets_per_target_groups():
    """Each TCP target should be its own group with labels."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "db-prod", "target": "10.0.0.2:5432", "module": "tcp_connect",
                 "project": "pv-site", "env": "prod", "service": "postgres"},
                {"hostname": "db-prod", "target": "10.0.0.2:22", "module": "tcp_connect",
                 "project": "pv-site", "env": "prod", "service": "ssh"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "tcp_connect")
    assert len(result) == 2
    assert result[0]["targets"] == ["10.0.0.2:5432"]
    assert result[0]["labels"]["service"] == "postgres"
    assert result[1]["targets"] == ["10.0.0.2:22"]
    assert result[1]["labels"]["service"] == "ssh"


@pytest.mark.asyncio
async def test_icmp_targets_from_multiple_customers():
    """ICMP targets from multiple customers should each be their own group."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app-prod", "target": "10.0.0.1", "module": "icmp",
                 "project": "pv-site", "env": "prod", "service": "app"},
            ]),
        },
        {
            "slug": "customer-b",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "web-prod", "target": "10.0.0.5", "module": "icmp",
                 "project": "ei-site", "env": "prod", "service": "web"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "icmp")
    assert len(result) == 2
    assert result[0]["targets"] == ["10.0.0.1"]
    assert result[0]["labels"]["project"] == "pv-site"
    assert result[1]["targets"] == ["10.0.0.5"]
    assert result[1]["labels"]["project"] == "ei-site"


@pytest.mark.asyncio
async def test_unknown_module_returns_empty():
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "unknown_module")
    assert result == []


@pytest.mark.asyncio
async def test_no_customers():
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[])
    crypto = MagicMock()

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert result == []


@pytest.mark.asyncio
async def test_no_endpoints():
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {"slug": "customer-a", "healthcheck_endpoints": None},
    ])
    crypto = MagicMock()

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert result == []


@pytest.mark.asyncio
async def test_deduplicates_same_target():
    """Duplicate targets across customers should be deduplicated."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx",
                 "project": "pv-site", "env": "prod", "service": "web"},
            ]),
        },
        {
            "slug": "customer-b",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app-mirror", "target": "http://10.0.0.1/health", "module": "http_2xx",
                 "project": "pv-site", "env": "staging", "service": "web"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert len(result) == 1  # first one wins


@pytest.mark.asyncio
async def test_encrypted_data():
    db = MagicMock()
    encrypted_data = "encrypted-blob"
    db.list_admin_customers = AsyncMock(return_value=[
        {"slug": "customer-a", "healthcheck_endpoints": encrypted_data},
    ])
    crypto = MagicMock()
    crypto.decrypt.return_value = json.dumps([
        {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx",
         "project": "pv-site", "env": "prod", "service": "web"},
    ])

    result = await collect_probe_targets(db, crypto, "http_2xx")
    crypto.decrypt.assert_called_once_with(encrypted_data)
    assert result[0]["targets"] == ["http://10.0.0.1/health"]
    assert result[0]["labels"]["service"] == "web"


@pytest.mark.asyncio
async def test_partial_labels():
    """Targets without all labels should only include the ones present."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx",
                 "service": "web"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert result[0]["labels"] == {"service": "web"}
    assert "project" not in result[0]["labels"]
    assert "env" not in result[0]["labels"]


@pytest.mark.asyncio
async def test_no_labels():
    """Targets without any labels should have empty labels dict."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert result[0]["labels"] == {}


@pytest.mark.asyncio
async def test_malformed_json_skipped():
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {"slug": "bad", "healthcheck_endpoints": "not-json{{{"},
        {
            "slug": "good",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx",
                 "project": "pv-site", "env": "prod", "service": "web"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert len(result) == 1
    assert result[0]["targets"] == ["http://10.0.0.1/health"]


@pytest.mark.asyncio
async def test_default_module():
    """Targets without explicit module default to http_2xx."""
    db = MagicMock()
    db.list_admin_customers = AsyncMock(return_value=[
        {
            "slug": "customer-a",
            "healthcheck_endpoints": json.dumps([
                {"hostname": "app", "target": "http://10.0.0.1/health",
                 "project": "pv-site", "env": "prod", "service": "web"},
            ]),
        },
    ])
    crypto = MagicMock()
    crypto.decrypt.side_effect = Exception("not encrypted")

    result = await collect_probe_targets(db, crypto, "http_2xx")
    assert len(result) == 1
