from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

KNOWN_PROVIDER_TYPES = {"hetzner_cloud", "hetzner_robot", "cloudflare"}
SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
NAME_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9 _\-\.]*$")

MAX_NAME_LENGTH = 255
MAX_SLUG_LENGTH = 100
MAX_URL_LENGTH = 2048
MAX_DESCRIPTION_LENGTH = 1000


def _check_length(value: str | None, field: str, max_len: int, errors: list[str]) -> None:
    if value and len(value) > max_len:
        errors.append(f"{field} must be at most {max_len} characters")


def validate_provider(ptype: str, name: str, creds: dict,
                      skip_creds: bool = False) -> list[str]:
    errors = []
    if ptype not in KNOWN_PROVIDER_TYPES:
        errors.append(f"Unknown provider type: {ptype}")
    if not name:
        errors.append("Name is required")
    elif not NAME_PATTERN.match(name):
        errors.append("Name must start with a letter or digit and contain only letters, digits, spaces, hyphens, underscores, or dots")
    _check_length(name, "Name", MAX_NAME_LENGTH, errors)
    if not skip_creds:
        if ptype == "hetzner_cloud" and not creds.get("token"):
            errors.append("API token is required for Hetzner Cloud")
        if ptype == "hetzner_robot":
            if not creds.get("username"):
                errors.append("Username is required for Hetzner Robot")
            if not creds.get("password"):
                errors.append("Password is required for Hetzner Robot")
        if ptype == "cloudflare":
            if not creds.get("api_token"):
                errors.append("API token is required for Cloudflare")
            if not creds.get("account_id"):
                errors.append("Account ID is required for Cloudflare")
    return errors


def validate_provider_fields(ptype: str, name: str, creds: dict,
                              skip_creds: bool = False) -> dict[str, str]:
    """Return {field_name: error_message} for field-level validation."""
    field_errors: dict[str, str] = {}
    if ptype not in KNOWN_PROVIDER_TYPES:
        field_errors["type"] = f"Unknown provider type: {ptype}"
    if not name:
        field_errors["name"] = "Name is required"
    elif not NAME_PATTERN.match(name):
        field_errors["name"] = "Must start with a letter or digit (letters, digits, spaces, hyphens, underscores, dots allowed)"
    if not skip_creds:
        if ptype == "hetzner_cloud" and not creds.get("token"):
            field_errors["token"] = "API token is required"
        if ptype == "hetzner_robot":
            if not creds.get("username"):
                field_errors["username"] = "Username is required"
            if not creds.get("password"):
                field_errors["password"] = "Password is required"
        if ptype == "cloudflare":
            if not creds.get("api_token"):
                field_errors["api_token"] = "API token is required"
            if not creds.get("account_id"):
                field_errors["account_id"] = "Account ID is required"
    return field_errors


def validate_customer(name: str, slug: str) -> list[str]:
    errors = []
    if not name:
        errors.append("Name is required")
    _check_length(name, "Name", MAX_NAME_LENGTH, errors)
    if not slug:
        errors.append("Slug is required")
    elif not SLUG_PATTERN.match(slug):
        errors.append("Slug must match pattern: lowercase letters, digits, hyphens (starting with letter/digit)")
    _check_length(slug, "Slug", MAX_SLUG_LENGTH, errors)
    return errors


def validate_static_host(hostname: str, project: str, environment: str,
                          provider: str, ip: str | None,
                          cost: float | None = None) -> list[str]:
    errors = []
    if not hostname:
        errors.append("Hostname is required")
    _check_length(hostname, "Hostname", MAX_NAME_LENGTH, errors)
    if not project:
        errors.append("Project is required")
    _check_length(project, "Project", MAX_SLUG_LENGTH, errors)
    if not environment:
        errors.append("Environment is required")
    _check_length(environment, "Environment", MAX_SLUG_LENGTH, errors)
    if not provider:
        errors.append("Provider is required")
    _check_length(provider, "Provider", MAX_SLUG_LENGTH, errors)
    if ip:
        try:
            ipaddress.ip_address(ip)
        except ValueError:
            errors.append(f"Invalid IP address: {ip}")
    if cost is not None and cost < 0:
        errors.append("Cost must be >= 0")
    return errors


def validate_external_service(project: str, platform: str, name: str,
                               url: str | None, cost: float | None) -> list[str]:
    errors = []
    if not project:
        errors.append("Project is required")
    _check_length(project, "Project", MAX_SLUG_LENGTH, errors)
    if not platform:
        errors.append("Platform is required")
    _check_length(platform, "Platform", MAX_SLUG_LENGTH, errors)
    if not name:
        errors.append("Name is required")
    _check_length(name, "Name", MAX_NAME_LENGTH, errors)
    if url:
        _check_length(url, "URL", MAX_URL_LENGTH, errors)
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            errors.append(f"Invalid URL: {url}")
    if cost is not None and cost < 0:
        errors.append("Cost must be >= 0")
    return errors


def validate_connector_prometheus(enabled: bool, config: dict) -> list[str]:
    errors = []
    if enabled and not config.get("url"):
        errors.append("Prometheus URL is required when enabled")
    if config.get("url"):
        parsed = urlparse(config["url"])
        if parsed.scheme not in ("http", "https"):
            errors.append("Prometheus URL must be http or https")
    return errors


def validate_connector_grafana(enabled: bool, config: dict) -> list[str]:
    errors = []
    if config.get("url"):
        parsed = urlparse(config["url"])
        if parsed.scheme not in ("http", "https"):
            errors.append("Grafana URL must be http or https")
    return errors


def validate_connector_uptime_kuma(enabled: bool, config: dict) -> list[str]:
    errors = []
    if enabled and not config.get("url"):
        errors.append("URL is required when Uptime Kuma connector is enabled")
    return errors


VALID_PROBE_MODULES = {"http_2xx", "tcp_connect", "icmp"}


def validate_connector_healthchecks(enabled: bool, config: dict) -> list[str]:
    """Validate probe targets for blackbox_exporter."""
    errors = []
    for ep in config.get("endpoints", []):
        module = ep.get("module", "http_2xx")
        if module not in VALID_PROBE_MODULES:
            errors.append(f"Unknown probe module: {module}")
        target = ep.get("target", "")
        if module == "http_2xx" and target:
            parsed = urlparse(target)
            if parsed.scheme not in ("http", "https"):
                errors.append(f"HTTP probe target must be http or https: {target}")
    return errors
