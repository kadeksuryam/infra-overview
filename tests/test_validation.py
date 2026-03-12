import pytest

from app.admin.validation import (
    MAX_NAME_LENGTH,
    MAX_SLUG_LENGTH,
    MAX_URL_LENGTH,
    validate_connector_grafana,
    validate_connector_healthchecks,
    validate_connector_node_metrics,
    validate_connector_prometheus,
    validate_connector_uptime_kuma,
    validate_customer,
    validate_external_service,
    validate_provider,
    validate_static_host,
)


# --- Provider ---

def test_validate_provider_valid():
    errors = validate_provider("hetzner_cloud", "my-project", {"token": "abc123"})
    assert errors == []


def test_validate_provider_valid_human_readable():
    errors = validate_provider("hetzner_cloud", "Hetzner Cloud Prod", {"token": "abc123"})
    assert errors == []


def test_validate_provider_unknown_type():
    errors = validate_provider("aws", "proj", {"token": "x"})
    assert any("Unknown provider type" in e for e in errors)


def test_validate_provider_empty_name():
    errors = validate_provider("hetzner_cloud", "", {"token": "x"})
    assert any("Name is required" in e for e in errors)


def test_validate_provider_bad_name():
    errors = validate_provider("hetzner_cloud", "!Bad@Name#", {"token": "x"})
    assert any("must start with" in e.lower() for e in errors)


def test_validate_provider_name_starts_with_hyphen():
    errors = validate_provider("hetzner_cloud", "-bad", {"token": "x"})
    assert any("must start with" in e.lower() for e in errors)


def test_validate_provider_hetzner_cloud_no_token():
    errors = validate_provider("hetzner_cloud", "proj", {})
    assert any("API token is required" in e for e in errors)


def test_validate_provider_hetzner_robot_no_creds():
    errors = validate_provider("hetzner_robot", "proj", {})
    assert any("Username is required" in e for e in errors)
    assert any("Password is required" in e for e in errors)


def test_validate_provider_skip_creds():
    errors = validate_provider("hetzner_cloud", "proj", {}, skip_creds=True)
    assert errors == []


# --- Customer ---

def test_validate_customer_valid():
    assert validate_customer("Test Co", "test-co") == []


def test_validate_customer_empty_name():
    errors = validate_customer("", "slug")
    assert any("Name is required" in e for e in errors)


def test_validate_customer_empty_slug():
    errors = validate_customer("Name", "")
    assert any("Slug is required" in e for e in errors)


def test_validate_customer_bad_slug():
    errors = validate_customer("Name", "Bad Slug!")
    assert any("must match pattern" in e for e in errors)


# --- Static Host ---

def test_validate_static_host_valid():
    assert validate_static_host("my-host", "proj", "prod", "proxmox", "10.0.0.1") == []


def test_validate_static_host_no_hostname():
    errors = validate_static_host("", "proj", "prod", "proxmox", None)
    assert any("Hostname is required" in e for e in errors)


def test_validate_static_host_bad_ip():
    errors = validate_static_host("host", "proj", "prod", "proxmox", "not-an-ip")
    assert any("Invalid IP address" in e for e in errors)


def test_validate_static_host_no_ip_ok():
    assert validate_static_host("host", "proj", "prod", "proxmox", None) == []


def test_validate_static_host_missing_fields():
    errors = validate_static_host("", "", "", "", None)
    assert len(errors) == 4  # hostname, project, environment, provider


def test_validate_static_host_negative_cost():
    errors = validate_static_host("host", "proj", "prod", "proxmox", None, cost=-10.0)
    assert any("Cost must be >= 0" in e for e in errors)


def test_validate_static_host_zero_cost_ok():
    assert validate_static_host("host", "proj", "prod", "proxmox", None, cost=0.0) == []


# --- External Service ---

def test_validate_external_service_valid():
    assert validate_external_service("proj", "cloudflare", "test.com",
                                      "https://example.com", 0) == []


def test_validate_external_service_missing_fields():
    errors = validate_external_service("", "", "", None, None)
    assert len(errors) == 3


def test_validate_external_service_bad_url():
    errors = validate_external_service("proj", "cf", "name", "not-a-url", None)
    assert any("Invalid URL" in e for e in errors)


def test_validate_external_service_negative_cost():
    errors = validate_external_service("proj", "cf", "name", None, -5.0)
    assert any("Cost must be >= 0" in e for e in errors)


def test_validate_external_service_no_url_ok():
    assert validate_external_service("proj", "cf", "name", None, None) == []


# --- Connector: Prometheus ---

def test_validate_prometheus_enabled_with_url():
    assert validate_connector_prometheus(True, {"url": "http://prom:9090"}) == []


def test_validate_prometheus_enabled_no_url():
    errors = validate_connector_prometheus(True, {})
    assert any("Prometheus URL is required" in e for e in errors)


def test_validate_prometheus_bad_scheme():
    errors = validate_connector_prometheus(True, {"url": "ftp://prom:9090"})
    assert any("http or https" in e for e in errors)


def test_validate_prometheus_disabled_no_url():
    assert validate_connector_prometheus(False, {}) == []


def test_validate_prometheus_https_url():
    assert validate_connector_prometheus(True, {"url": "https://prom.example.com"}) == []


# --- Connector: Node Metrics ---

def test_validate_node_metrics_valid():
    assert validate_connector_node_metrics(True, {"node_exporter_port": 9100, "cadvisor_port": 8080}) == []


def test_validate_node_metrics_bad_port():
    errors = validate_connector_node_metrics(True, {"node_exporter_port": 0})
    assert any("node_exporter_port must be 1-65535" in e for e in errors)


def test_validate_node_metrics_port_too_high():
    errors = validate_connector_node_metrics(True, {"cadvisor_port": 70000})
    assert any("cadvisor_port must be 1-65535" in e for e in errors)


def test_validate_node_metrics_bad_timeout():
    errors = validate_connector_node_metrics(True, {"timeout_seconds": 0})
    assert any("Timeout must be >= 1" in e for e in errors)


def test_validate_node_metrics_defaults():
    assert validate_connector_node_metrics(True, {}) == []


# --- Connector: Grafana ---

def test_validate_grafana_valid():
    assert validate_connector_grafana(False, {"url": "https://grafana.example.com"}) == []


def test_validate_grafana_bad_scheme():
    errors = validate_connector_grafana(False, {"url": "ftp://grafana.example.com"})
    assert any("http or https" in e for e in errors)


def test_validate_grafana_no_url_ok():
    assert validate_connector_grafana(False, {}) == []


# --- Connector: Uptime Kuma ---

def test_validate_uptime_kuma_enabled_with_url():
    assert validate_connector_uptime_kuma(True, {"url": "https://status.example.com"}) == []


def test_validate_uptime_kuma_enabled_no_url():
    errors = validate_connector_uptime_kuma(True, {})
    assert any("URL is required" in e for e in errors)


def test_validate_uptime_kuma_disabled_no_url():
    assert validate_connector_uptime_kuma(False, {}) == []


# --- Connector: Healthchecks ---

def test_validate_healthchecks_valid():
    config = {"endpoints": [{"url": "http://10.0.0.1/health", "expected_status": 200}]}
    assert validate_connector_healthchecks(True, config) == []


def test_validate_healthchecks_bad_scheme():
    config = {"endpoints": [{"url": "ftp://10.0.0.1/health", "expected_status": 200}]}
    errors = validate_connector_healthchecks(True, config)
    assert any("http or https" in e for e in errors)


def test_validate_healthchecks_bad_status():
    config = {"endpoints": [{"url": "http://10.0.0.1/health", "expected_status": 999}]}
    errors = validate_connector_healthchecks(True, config)
    assert any("100-599" in e for e in errors)


def test_validate_healthchecks_no_endpoints():
    assert validate_connector_healthchecks(True, {}) == []


# --- Length validation ---

def test_customer_name_too_long():
    errors = validate_customer("x" * (MAX_NAME_LENGTH + 1), "ok")
    assert any("Name" in e and "characters" in e for e in errors)


def test_customer_slug_too_long():
    errors = validate_customer("Ok", "x" * (MAX_SLUG_LENGTH + 1))
    assert any("Slug" in e and "characters" in e for e in errors)


def test_provider_name_too_long():
    errors = validate_provider("hetzner_cloud", "a" * (MAX_NAME_LENGTH + 1), {"token": "x"})
    assert any("Name" in e and "characters" in e for e in errors)


def test_static_host_hostname_too_long():
    errors = validate_static_host("h" * (MAX_NAME_LENGTH + 1), "proj", "prod", "hetzner", None)
    assert any("Hostname" in e and "characters" in e for e in errors)


def test_static_host_project_too_long():
    errors = validate_static_host("host", "p" * (MAX_SLUG_LENGTH + 1), "prod", "hetzner", None)
    assert any("Project" in e and "characters" in e for e in errors)


def test_external_service_name_too_long():
    errors = validate_external_service("proj", "cf", "n" * (MAX_NAME_LENGTH + 1), None, None)
    assert any("Name" in e and "characters" in e for e in errors)


def test_external_service_url_too_long():
    url = "https://example.com/" + "x" * MAX_URL_LENGTH
    errors = validate_external_service("proj", "cf", "ok", url, None)
    assert any("URL" in e and "characters" in e for e in errors)
