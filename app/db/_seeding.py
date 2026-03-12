from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from app.db._schema import _utc_now

if TYPE_CHECKING:
    from app.config import AppConfig, ProviderConfig
    from app.crypto import Crypto

logger = logging.getLogger(__name__)


class SeedingMixin:
    async def is_seeded(self) -> bool:
        if not self._pool and not self._db:
            return False
        count = await self._fetchval("SELECT COUNT(*) FROM admin_customers")
        return count > 0

    async def seed_from_config(self, config: AppConfig, crypto: Crypto) -> None:
        """One-time seed: insert customers, static hosts, external services,
        providers (encrypt creds from env vars) from config.yaml.
        Connector config is applied to each customer."""
        from app.config import _resolve_env

        if not self._pool and not self._db:
            return

        # Build connector kwargs from global config to apply to each customer
        conn = config.connectors
        connector_kwargs: dict = {}
        if conn.prometheus.url:
            connector_kwargs["prometheus_url"] = conn.prometheus.url
            if conn.prometheus.token:
                connector_kwargs["prometheus_token"] = crypto.encrypt(conn.prometheus.token)
        if conn.node_metrics.node_exporter_port != 9100:
            connector_kwargs["node_exporter_port"] = conn.node_metrics.node_exporter_port
        if conn.node_metrics.cadvisor_port != 8080:
            connector_kwargs["cadvisor_port"] = conn.node_metrics.cadvisor_port
        if conn.grafana.url:
            connector_kwargs["grafana_url"] = conn.grafana.url
            connector_kwargs["grafana_dashboard_uid"] = conn.grafana.dashboard_uid
        if conn.uptime_kuma.url:
            connector_kwargs["uptime_kuma_url"] = conn.uptime_kuma.url
            if conn.uptime_kuma.api_key:
                connector_kwargs["uptime_kuma_api_key"] = crypto.encrypt(conn.uptime_kuma.api_key)
        if conn.healthchecks.endpoints:
            eps = [
                {"hostname": ep.hostname, "url": ep.url, "expected_status": ep.expected_status}
                for ep in conn.healthchecks.endpoints
            ]
            connector_kwargs["healthcheck_endpoints"] = crypto.encrypt(json.dumps(eps))
            connector_kwargs["healthcheck_timeout"] = conn.healthchecks.timeout_seconds

        # Customers (with connector config)
        for c in config.customers:
            await self.create_admin_customer(c.name, c.slug, **connector_kwargs)

        # Build a slug lookup for associating entities with customers
        customer_by_project: dict[str, str] = {}
        for c in config.customers:
            for proj in c.projects:
                customer_by_project[proj] = c.slug

        # Static hosts
        for sh in config.static_hosts:
            slug = customer_by_project.get(sh.project)
            await self.create_admin_static_host(
                sh.hostname, sh.project, sh.environment, sh.provider, sh.ip,
                customer_slug=slug,
            )

        # External services
        for es in config.external_services:
            slug = customer_by_project.get(es.project)
            await self.create_admin_external_service(
                es.project, es.platform, es.name, es.description, es.url,
                es.cost_monthly_eur, customer_slug=slug,
            )

        # Providers (resolve _env credentials)
        for p in config.providers:
            creds: dict = {}
            enabled = True
            if p.type == "hetzner_cloud":
                token = _resolve_env(p.extras["token_env"]) if "token_env" in p.extras else None
                if token:
                    creds["token"] = token
                else:
                    enabled = False
            elif p.type == "hetzner_robot":
                username = _resolve_env(p.extras["username_env"]) if "username_env" in p.extras else None
                password = _resolve_env(p.extras["password_env"]) if "password_env" in p.extras else None
                if username and password:
                    creds["username"] = username
                    creds["password"] = password
                else:
                    enabled = False

            encrypted = crypto.encrypt(json.dumps(creds)) if creds else crypto.encrypt("{}")
            slug = customer_by_project.get(p.name)
            pid = await self.create_admin_provider(p.type, p.name, encrypted, customer_slug=slug)
            if not enabled:
                await self._execute(
                    "UPDATE admin_providers SET enabled = FALSE WHERE id = $1", pid,
                )

    async def _build_customers_from_db(self) -> tuple[list, dict]:
        """Build CustomerConfig list and slug lookup from admin DB."""
        from app.config import CustomerConfig
        admin_customers = await self.list_admin_customers()
        customer_by_slug: dict[str, CustomerConfig] = {}
        customers: list[CustomerConfig] = []
        for ac in admin_customers:
            cc = CustomerConfig(name=ac["name"], slug=ac["slug"], projects=[])
            customers.append(cc)
            customer_by_slug[ac["slug"]] = cc

        # Derive projects from providers with customer_slug
        admin_providers = await self.list_admin_providers()
        for ap in admin_providers:
            slug = ap.get("customer_slug")
            if slug and slug in customer_by_slug:
                cc = customer_by_slug[slug]
                if ap["name"] not in cc.projects:
                    cc.projects.append(ap["name"])
        return customers, customer_by_slug

    async def _build_static_hosts_from_db(self, customer_by_slug: dict) -> list:
        """Build StaticHostConfig list from admin DB."""
        from app.config import StaticHostConfig
        admin_hosts = await self.list_admin_static_hosts()
        static_hosts = []
        for ah in admin_hosts:
            slug = ah.get("customer_slug")
            if slug and slug in customer_by_slug:
                cc = customer_by_slug[slug]
                if ah["project"] not in cc.projects:
                    cc.projects.append(ah["project"])
            static_hosts.append(StaticHostConfig(
                hostname=ah["hostname"], project=ah["project"],
                environment=ah["environment"], provider=ah["provider"],
                ip=ah.get("ip"), cost_monthly=ah.get("cost_monthly"),
            ))
        return static_hosts

    async def _build_external_services_from_db(self, customer_by_slug: dict) -> list:
        """Build ExternalServiceConfig list from admin DB."""
        from app.config import ExternalServiceConfig
        admin_ext = await self.list_admin_external_services()
        external_services = []
        for ae in admin_ext:
            slug = ae.get("customer_slug")
            if slug and slug in customer_by_slug:
                cc = customer_by_slug[slug]
                if ae["project"] not in cc.projects:
                    cc.projects.append(ae["project"])
            external_services.append(ExternalServiceConfig(
                project=ae["project"], platform=ae["platform"],
                name=ae["name"], description=ae.get("description"),
                url=ae.get("url"), cost_monthly_eur=ae.get("cost_monthly_eur"),
            ))
        return external_services

    async def build_app_config_from_db(self, crypto: Crypto, bootstrap: AppConfig) -> AppConfig:
        """Construct a full AppConfig from admin DB, using bootstrap's
        infra_repo/poll_interval/database_path.
        Connectors are per-customer and loaded separately by the scheduler."""
        from app.config import AppConfig, ConnectorsConfig

        customers, customer_by_slug = await self._build_customers_from_db()
        static_hosts = await self._build_static_hosts_from_db(customer_by_slug)
        external_services = await self._build_external_services_from_db(customer_by_slug)

        return AppConfig(
            customers=customers,
            external_services=external_services,
            providers=[],  # providers loaded separately via load_admin_provider_configs
            static_hosts=static_hosts,
            infra_repo=bootstrap.infra_repo,
            connectors=ConnectorsConfig(),  # empty — connectors are per-customer now
            poll_interval_seconds=bootstrap.poll_interval_seconds,
            database_path=bootstrap.database_path,
        )
