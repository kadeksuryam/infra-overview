"""Sync port of legacy tests/test_file_sd.py.

Locks the contract of the probe-targets endpoint that Prometheus scrapes
every 30 seconds. Tests both the function `collect_probe_targets`-style
behaviour (against the DB) and the HTTP endpoint via Django's test client.
"""
import json

import pytest
from cryptography.fernet import Fernet
from django.test import Client

import core.crypto as crypto_module
from admin_panel.repositories import create_admin_customer
from core.crypto import Crypto, reset_crypto

pytestmark = pytest.mark.django_db


@pytest.fixture
def crypto_singleton():
    reset_crypto()
    crypto = Crypto.__new__(Crypto)
    crypto._fernet = Fernet(Fernet.generate_key())  # type: ignore[attr-defined]
    crypto_module._default = crypto
    yield crypto
    reset_crypto()


def _seed(crypto: Crypto, slug: str, endpoints: list[dict]) -> None:
    blob = crypto.encrypt(json.dumps(endpoints))
    create_admin_customer(name=slug.title(), slug=slug, healthcheck_endpoints=blob)


def _seed_plain(slug: str, endpoints: list[dict]) -> None:
    """Legacy fall-through: an unencrypted JSON blob in the column."""
    create_admin_customer(
        name=slug.title(), slug=slug, healthcheck_endpoints=json.dumps(endpoints)
    )


def _get(module: str) -> list[dict]:
    return Client().get(f"/api/probe-targets/{module}").json()


def test_http_targets_with_labels(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app-prod",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
                "project": "pv-site",
                "env": "prod",
                "service": "web",
            },
            {
                "hostname": "db-prod",
                "target": "10.0.0.2:5432",
                "module": "tcp_connect",
                "project": "pv-site",
                "env": "prod",
                "service": "postgres",
            },
        ],
    )

    result = _get("http_2xx")
    assert len(result) == 1
    assert result[0]["targets"] == ["http://10.0.0.1/health"]
    assert result[0]["labels"] == {
        "project": "pv-site",
        "env": "prod",
        "service": "web",
    }


def test_tcp_targets_per_target_groups(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "db-prod",
                "target": "10.0.0.2:5432",
                "module": "tcp_connect",
                "project": "pv-site",
                "env": "prod",
                "service": "postgres",
            },
            {
                "hostname": "db-prod",
                "target": "10.0.0.2:22",
                "module": "tcp_connect",
                "project": "pv-site",
                "env": "prod",
                "service": "ssh",
            },
        ],
    )

    result = _get("tcp_connect")
    assert len(result) == 2
    assert result[0]["targets"] == ["10.0.0.2:5432"]
    assert result[0]["labels"]["service"] == "postgres"
    assert result[1]["targets"] == ["10.0.0.2:22"]
    assert result[1]["labels"]["service"] == "ssh"


def test_icmp_targets_from_multiple_customers(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app-prod",
                "target": "10.0.0.1",
                "module": "icmp",
                "project": "pv-site",
                "env": "prod",
                "service": "app",
            }
        ],
    )
    _seed(
        crypto_singleton,
        "customer-b",
        [
            {
                "hostname": "web-prod",
                "target": "10.0.0.5",
                "module": "icmp",
                "project": "ei-site",
                "env": "prod",
                "service": "web",
            }
        ],
    )

    result = _get("icmp")
    assert len(result) == 2
    targets = {r["targets"][0] for r in result}
    assert targets == {"10.0.0.1", "10.0.0.5"}


def test_unknown_module_returns_empty(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [{"hostname": "app", "target": "http://10.0.0.1/health", "module": "http_2xx"}],
    )
    assert _get("unknown_module") == []


def test_no_customers():
    assert _get("http_2xx") == []


def test_no_endpoints():
    create_admin_customer(name="Empty", slug="empty")
    assert _get("http_2xx") == []


def test_deduplicates_same_target(crypto_singleton):
    """Duplicate targets across customers should be deduplicated."""
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
                "project": "pv-site",
                "env": "prod",
                "service": "web",
            }
        ],
    )
    _seed(
        crypto_singleton,
        "customer-b",
        [
            {
                "hostname": "app-mirror",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
                "project": "pv-site",
                "env": "staging",
                "service": "web",
            }
        ],
    )
    result = _get("http_2xx")
    assert len(result) == 1


def test_partial_labels(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
                "service": "web",
            }
        ],
    )
    result = _get("http_2xx")
    assert result[0]["labels"] == {"service": "web"}


def test_no_labels(crypto_singleton):
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
            }
        ],
    )
    result = _get("http_2xx")
    assert result[0]["labels"] == {}


def test_malformed_json_skipped(crypto_singleton):
    _seed_plain("bad", [])  # placeholder, will be replaced
    # Overwrite with invalid JSON
    from admin_panel.models import AdminCustomer

    AdminCustomer.objects.filter(slug="bad").update(healthcheck_endpoints="not-json{{{")

    _seed(
        crypto_singleton,
        "good",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.1/health",
                "module": "http_2xx",
                "project": "pv-site",
                "env": "prod",
                "service": "web",
            }
        ],
    )
    result = _get("http_2xx")
    assert len(result) == 1
    assert result[0]["targets"] == ["http://10.0.0.1/health"]


def test_default_module_is_http_2xx(crypto_singleton):
    """Endpoints without explicit module default to http_2xx."""
    _seed(
        crypto_singleton,
        "customer-a",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.1/health",
                "project": "pv-site",
                "env": "prod",
                "service": "web",
            }
        ],
    )
    assert len(_get("http_2xx")) == 1


def test_plaintext_fallthrough_when_decrypt_fails(crypto_singleton):
    """If a row's healthcheck_endpoints column is plain JSON (not Fernet-
    encrypted), the endpoint should still parse it — matches legacy fall-through."""
    _seed_plain(
        "plain",
        [
            {
                "hostname": "app",
                "target": "http://10.0.0.99/health",
                "module": "http_2xx",
                "service": "plain",
            }
        ],
    )
    result = _get("http_2xx")
    assert any(r["labels"].get("service") == "plain" for r in result)
