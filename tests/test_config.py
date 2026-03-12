import os

import pytest

from app.config import load_bootstrap_config, load_config


def test_load_config_basic(tmp_config):
    config = load_config(tmp_config)
    assert len(config.customers) == 2
    assert config.customers[0].name == "Test Company"
    assert config.customers[0].slug == "test-co"
    assert config.customers[0].projects == ["test-project"]


def test_load_config_external_services(tmp_config):
    config = load_config(tmp_config)
    assert len(config.external_services) == 2
    assert config.external_services[0].platform == "cloudflare"
    assert config.external_services[0].name == "test.com"
    assert config.external_services[0].cost_monthly_eur == 0
    assert config.external_services[1].platform == "sentry"
    assert config.external_services[1].url == "https://sentry.io/test"


def test_load_config_providers(tmp_config):
    config = load_config(tmp_config)
    assert len(config.providers) == 2
    assert config.providers[0].type == "hetzner_cloud"
    assert config.providers[0].name == "test-project"
    assert config.providers[0].extras["token_env"] == "TEST_HETZNER_TOKEN"


def test_provider_resolve_env(tmp_config, monkeypatch):
    monkeypatch.setenv("TEST_HETZNER_TOKEN", "my-secret-token")
    config = load_config(tmp_config)
    assert config.providers[0].resolve_env("token_env") == "my-secret-token"


def test_provider_resolve_env_missing(tmp_config):
    config = load_config(tmp_config)
    # Env var not set
    assert config.providers[0].resolve_env("token_env") is None


def test_load_config_static_hosts(tmp_config):
    config = load_config(tmp_config)
    assert len(config.static_hosts) == 1
    assert config.static_hosts[0].hostname == "static-host-1"
    assert config.static_hosts[0].provider == "proxmox"
    assert config.static_hosts[0].ip == "10.0.0.10"


def test_load_config_infra_repo(tmp_config):
    config = load_config(tmp_config)
    assert config.infra_repo is not None
    assert config.infra_repo.branch == "main"
    assert config.infra_repo.hostcfg_path == "hostcfg"


def test_load_config_connectors(tmp_config):
    config = load_config(tmp_config)
    assert config.connectors.prometheus.enabled is True
    assert config.connectors.prometheus.url == "http://localhost:9090"
    assert config.connectors.prometheus.timeout_seconds == 5
    assert config.connectors.node_metrics.enabled is True
    assert config.connectors.node_metrics.node_exporter_port == 9100
    assert config.connectors.node_metrics.cadvisor_port == 8080
    assert config.connectors.node_metrics.timeout_seconds == 3
    assert "skip-me" in config.connectors.node_metrics.skip_hosts
    assert config.connectors.uptime_kuma.enabled is True
    assert config.connectors.healthchecks.enabled is True
    assert len(config.connectors.healthchecks.endpoints) == 1
    assert config.connectors.healthchecks.endpoints[0].hostname == "test-server"


def test_customer_for_project(tmp_config):
    config = load_config(tmp_config)
    c = config.customer_for_project("test-project")
    assert c is not None
    assert c.slug == "test-co"
    assert config.customer_for_project("nonexistent") is None


def test_external_services_for_project(tmp_config):
    config = load_config(tmp_config)
    services = config.external_services_for_project("test-project")
    assert len(services) == 2
    assert services[0].platform == "cloudflare"


def test_load_config_poll_interval(tmp_config):
    config = load_config(tmp_config)
    assert config.poll_interval_seconds == 60


def test_invalid_config(tmp_path):
    bad_file = tmp_path / "bad.yaml"
    bad_file.write_text("not a mapping")
    with pytest.raises(ValueError, match="Config must be a YAML mapping"):
        load_config(bad_file)


def test_minimal_config(tmp_path):
    minimal = tmp_path / "minimal.yaml"
    minimal.write_text("customers: []\nproviders: []\n")
    config = load_config(minimal)
    assert config.customers == []
    assert config.providers == []
    assert config.external_services == []
    assert config.static_hosts == []
    assert config.infra_repo is None


# --- load_bootstrap_config ---

def test_bootstrap_config_empty_entities(tmp_config):
    config = load_bootstrap_config(tmp_config)
    assert config.customers == []
    assert config.providers == []
    assert config.external_services == []
    assert config.static_hosts == []


def test_bootstrap_config_preserves_infra_repo(tmp_config):
    config = load_bootstrap_config(tmp_config)
    assert config.infra_repo is not None
    assert config.infra_repo.branch == "main"


def test_bootstrap_config_preserves_poll_interval(tmp_config):
    config = load_bootstrap_config(tmp_config)
    assert config.poll_interval_seconds == 60


def test_bootstrap_config_connectors_disabled(tmp_config):
    config = load_bootstrap_config(tmp_config)
    assert config.connectors.prometheus.enabled is False
    assert config.connectors.node_metrics.enabled is True  # on by default
    assert config.connectors.uptime_kuma.enabled is False
    assert config.connectors.healthchecks.enabled is False
