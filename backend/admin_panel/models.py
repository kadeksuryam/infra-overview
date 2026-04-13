"""Admin-configurable entities: providers, customers, static hosts,
external services, cost overrides, and the read-only server-type catalog.

Encrypted columns (prometheus_token, uptime_kuma_api_key,
healthcheck_endpoints, credentials) stay as plain `TextField`s — the
repository layer is responsible for encrypting before save and decrypting
after load, so tests can construct unencrypted fixtures and the models stay
dumb. This mirrors the legacy behaviour in `app/db/_admin_customers.py` and
`app/db/_providers.py`.
"""
from __future__ import annotations

from django.db import models


class AdminProvider(models.Model):
    type = models.TextField()
    name = models.TextField(unique=True)
    customer_slug = models.TextField(null=True, blank=True)
    credentials = models.TextField()  # encrypted JSON
    enabled = models.BooleanField(default=True)
    last_sync_status = models.TextField(null=True, blank=True)
    last_sync_error = models.TextField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    server_count = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "admin_providers"
        indexes = [
            models.Index(fields=["name"], name="idx_admin_providers_name"),
            models.Index(fields=["customer_slug"], name="idx_admin_providers_cust"),
        ]

    def __str__(self) -> str:
        return f"{self.type}:{self.name}"


class AdminCustomer(models.Model):
    name = models.TextField()
    slug = models.TextField(unique=True)
    prometheus_url = models.TextField(null=True, blank=True)
    prometheus_token = models.TextField(null=True, blank=True)  # encrypted
    grafana_url = models.TextField(null=True, blank=True)
    grafana_dashboard_uid = models.TextField(default="node-exporter")
    uptime_kuma_url = models.TextField(null=True, blank=True)
    uptime_kuma_api_key = models.TextField(null=True, blank=True)  # encrypted
    healthcheck_endpoints = models.TextField(null=True, blank=True)  # encrypted JSON
    healthcheck_timeout = models.IntegerField(default=5)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "admin_customers"

    def __str__(self) -> str:
        return self.slug


class AdminStaticHost(models.Model):
    hostname = models.TextField(unique=True)
    customer_slug = models.TextField(null=True, blank=True)
    project = models.TextField()
    environment = models.TextField()
    provider = models.TextField()
    ip = models.TextField(null=True, blank=True)
    cost_monthly = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "admin_static_hosts"
        indexes = [
            models.Index(fields=["hostname"], name="idx_admin_stat_host_hostname"),
            models.Index(fields=["customer_slug"], name="idx_admin_stat_host_cust"),
        ]

    def __str__(self) -> str:
        return self.hostname


class AdminExternalService(models.Model):
    customer_slug = models.TextField(null=True, blank=True)
    project = models.TextField()
    platform = models.TextField()
    name = models.TextField()
    description = models.TextField(null=True, blank=True)
    url = models.TextField(null=True, blank=True)
    cost_monthly_eur = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "admin_external_services"
        indexes = [
            models.Index(fields=["customer_slug"], name="idx_admin_ext_srv_cust"),
        ]


class ServerCostOverride(models.Model):
    hostname = models.TextField(primary_key=True)
    cost_monthly_eur = models.FloatField()
    note = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "server_cost_overrides"


class ServerTypeCatalog(models.Model):
    """Composite PK (name, provider) — mirror of legacy `server_type_catalog`."""

    name = models.TextField()
    provider = models.TextField()
    cpu_cores = models.IntegerField()
    ram_gb = models.FloatField()
    disk_gb = models.IntegerField(null=True, blank=True)
    cpu_type = models.TextField(default="shared")
    cost_monthly = models.FloatField(null=True, blank=True)
    cost_currency = models.TextField(default="EUR")
    location = models.TextField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "server_type_catalog"
        constraints = [
            models.UniqueConstraint(
                fields=["name", "provider"], name="server_type_catalog_pk"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.provider}:{self.name}"


class AppSetting(models.Model):
    """Simple key-value store for app-level configuration."""

    key = models.TextField(primary_key=True)
    value = models.TextField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "app_settings"

    def __str__(self) -> str:
        return self.key
