import os

import pytest

from app.config import (
    AppConfig,
    ConnectorsConfig,
    CustomerConfig,
    ExternalServiceConfig,
    InfraRepoConfig,
    ProviderConfig,
    StaticHostConfig,
    load_config_from_env,
)


def _make_config(**overrides):
    defaults = dict(
        customers=[
            CustomerConfig(name="Test Company", slug="test-co", projects=["test-project"]),
            CustomerConfig(name="Another Co", slug="another", projects=["another-proj"]),
        ],
        external_services=[
            ExternalServiceConfig(project="test-project", platform="cloudflare", name="test.com", cost_monthly_eur=0),
            ExternalServiceConfig(project="test-project", platform="sentry", name="test-sentry", url="https://sentry.io/test"),
        ],
        providers=[
            ProviderConfig(type="hetzner_cloud", name="test-project", extras={"token_env": "TEST_HETZNER_TOKEN"}),
        ],
        static_hosts=[],
        infra_repo=None,
        connectors=ConnectorsConfig(),
    )
    defaults.update(overrides)
    return AppConfig(**defaults)


def test_customer_for_project():
    config = _make_config()
    c = config.customer_for_project("test-project")
    assert c is not None
    assert c.slug == "test-co"
    assert config.customer_for_project("nonexistent") is None


def test_external_services_for_project():
    config = _make_config()
    services = config.external_services_for_project("test-project")
    assert len(services) == 2
    assert services[0].platform == "cloudflare"


def test_provider_resolve_env(monkeypatch):
    monkeypatch.setenv("TEST_HETZNER_TOKEN", "my-secret-token")
    config = _make_config()
    assert config.providers[0].resolve_env("token_env") == "my-secret-token"


def test_provider_resolve_env_missing():
    config = _make_config()
    assert config.providers[0].resolve_env("token_env") is None


def test_load_config_from_env_defaults(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("INFRA_REPO_URL", raising=False)
    monkeypatch.delenv("POLL_INTERVAL_SECONDS", raising=False)
    config = load_config_from_env()
    assert config.database_url == ""
    assert config.infra_repo is None
    assert config.poll_interval_seconds == 300
    assert config.customers == []
    assert config.providers == []


def test_load_config_from_env_with_values(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://localhost/test")
    monkeypatch.setenv("POLL_INTERVAL_SECONDS", "120")
    monkeypatch.setenv("INFRA_REPO_URL", "git@example.com:test/infra.git")
    monkeypatch.setenv("INFRA_REPO_BRANCH", "develop")
    config = load_config_from_env()
    assert config.database_url == "postgresql://localhost/test"
    assert config.poll_interval_seconds == 120
    assert config.infra_repo is not None
    assert config.infra_repo.url == "git@example.com:test/infra.git"
    assert config.infra_repo.branch == "develop"
