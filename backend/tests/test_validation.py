"""Sync port of legacy tests/test_validation.py.

Locks the validation contracts for provider/customer/static-host/external-
service forms in the admin panel.
"""
from admin_panel.validation import (
    MAX_NAME_LENGTH,
    MAX_SLUG_LENGTH,
    MAX_URL_LENGTH,
    validate_customer,
    validate_external_service,
    validate_provider,
    validate_static_host,
)


# --- Provider ---


def test_validate_provider_valid():
    assert validate_provider("hetzner_cloud", "my-project", {"token": "abc123"}) == []


def test_validate_provider_valid_human_readable():
    assert validate_provider("hetzner_cloud", "Hetzner Cloud Prod", {"token": "abc"}) == []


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


def test_validate_provider_cloudflare_no_creds():
    errors = validate_provider("cloudflare", "proj", {})
    assert any("API token is required" in e for e in errors)
    assert any("Account ID is required" in e for e in errors)


def test_validate_provider_skip_creds():
    assert validate_provider("hetzner_cloud", "proj", {}, skip_creds=True) == []


def test_validate_provider_name_too_long():
    name = "x" * (MAX_NAME_LENGTH + 1)
    errors = validate_provider("hetzner_cloud", name, {"token": "x"})
    assert any("at most" in e for e in errors)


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


def test_validate_customer_slug_uppercase_rejected():
    assert any("must match pattern" in e for e in validate_customer("X", "BAD"))


def test_validate_customer_slug_starts_with_hyphen():
    assert any("must match pattern" in e for e in validate_customer("X", "-bad"))


def test_validate_customer_name_too_long():
    errors = validate_customer("x" * (MAX_NAME_LENGTH + 1), "ok")
    assert any("at most" in e for e in errors)


def test_validate_customer_slug_too_long():
    errors = validate_customer("ok", "a" * (MAX_SLUG_LENGTH + 1))
    assert any("at most" in e for e in errors)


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


def test_validate_static_host_ipv6_ok():
    assert validate_static_host("host", "proj", "prod", "proxmox", "2a01::1") == []


# --- External Service ---


def test_validate_external_service_valid():
    assert (
        validate_external_service("proj", "cloudflare", "DNS", "https://example.com", 5.0)
        == []
    )


def test_validate_external_service_no_url_ok():
    assert validate_external_service("proj", "cloudflare", "DNS", None, 5.0) == []


def test_validate_external_service_bad_url():
    errors = validate_external_service("proj", "cloudflare", "DNS", "not a url", 5.0)
    assert any("Invalid URL" in e for e in errors)


def test_validate_external_service_negative_cost():
    errors = validate_external_service("proj", "cloudflare", "DNS", None, -5.0)
    assert any("Cost must be >= 0" in e for e in errors)


def test_validate_external_service_url_too_long():
    long_url = "https://example.com/" + "x" * MAX_URL_LENGTH
    errors = validate_external_service("proj", "platform", "name", long_url, None)
    assert any("at most" in e for e in errors)


def test_validate_external_service_missing_fields():
    errors = validate_external_service("", "", "", None, None)
    assert len(errors) == 3  # project, platform, name


def test_validate_external_service_name_too_long():
    errors = validate_external_service(
        "p", "platform", "x" * (MAX_NAME_LENGTH + 1), None, None
    )
    assert any("at most" in e for e in errors)
