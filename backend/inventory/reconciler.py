"""Customer/Project/Server hierarchy reconciler.

Direct port of `app/reconciler.py`. Imports point at `core.dtos` and
`core.app_config` instead of `app.models` / `app.config`. Logic and
ipaddress-based private-IP detection are unchanged.
"""
from __future__ import annotations

import ipaddress
import logging
from datetime import datetime, timezone

from core.app_config import AppConfig
from core.dtos import (
    ConnectorResult,
    CustomerDTO,
    DiscoveredResource,
    DiscoveredServer,
    ExternalServiceDTO,
    HostConfig,
    Project,
    Resource,
    Server,
)

logger = logging.getLogger(__name__)

_PRIVATE_NETWORKS = (
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("::1/128"),
)


def _is_private_ip(ip_str: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str)
        return any(addr in net for net in _PRIVATE_NETWORKS)
    except ValueError:
        return False


def _merge_connector_results(
    connector_results: list[ConnectorResult],
) -> dict[str, ConnectorResult]:
    cr_by_host: dict[str, ConnectorResult] = {}
    for cr in connector_results:
        if cr.hostname in cr_by_host:
            existing = cr_by_host[cr.hostname]
            errors = [e for e in (existing.error, cr.error) if e]
            cr_by_host[cr.hostname] = ConnectorResult(
                hostname=cr.hostname,
                containers=existing.containers + cr.containers,
                health_checks=existing.health_checks + cr.health_checks,
                metrics=existing.metrics or cr.metrics,
                success=existing.success and cr.success,
                error="; ".join(errors) if errors else None,
            )
        else:
            cr_by_host[cr.hostname] = cr
    return cr_by_host


def _build_servers(
    config: AppConfig,
    discovered_servers: list[DiscoveredServer],
    hc_by_host: dict[str, HostConfig],
    wg_peers: dict[str, str],
    cr_by_host: dict[str, ConnectorResult],
) -> list[Server]:
    servers: list[Server] = []
    seen_hostnames: set[str] = set()

    for ds in discovered_servers:
        hc = hc_by_host.get(ds.hostname)
        project = hc.project if hc else ds.project
        environment = hc.environment if hc else None
        roles = hc.roles if hc else []
        wg_ip = wg_peers.get(ds.hostname)

        cr = cr_by_host.get(ds.hostname)
        containers = cr.containers if cr else []
        health_checks = cr.health_checks if cr else []
        metrics = cr.metrics if cr else None

        servers.append(
            Server(
                hostname=ds.hostname,
                project=project,
                environment=environment,
                provider=ds.provider,
                status=ds.status,
                ip_public=ds.ip_public,
                ip_private=ds.ip_private,
                ip_wireguard=wg_ip,
                server_type=ds.server_type,
                location=ds.location,
                location_city=ds.location_city,
                location_country=ds.location_country,
                network_zone=ds.network_zone,
                cpu_cores=ds.cpu_cores,
                ram_gb=ds.ram_gb,
                disk_gb=ds.disk_gb,
                included_traffic_gb=ds.included_traffic_gb,
                outgoing_traffic_gb=ds.outgoing_traffic_gb,
                current_usage_eur=ds.current_usage_eur,
                roles=roles,
                containers=containers,
                health_checks=health_checks,
                metrics=metrics,
                cost_monthly_eur=ds.cost_monthly_eur,
                cost_currency=ds.cost_currency,
                last_seen=datetime.now(timezone.utc),
                created=ds.created,
            )
        )
        seen_hostnames.add(ds.hostname)

    for sh in config.static_hosts:
        if sh.hostname in seen_hostnames:
            continue
        hc = hc_by_host.get(sh.hostname)
        roles = hc.roles if hc else []
        wg_ip = wg_peers.get(sh.hostname)
        cr = cr_by_host.get(sh.hostname)
        containers = cr.containers if cr else []
        health_checks = cr.health_checks if cr else []

        is_private = _is_private_ip(sh.ip) if sh.ip else False
        metrics = cr.metrics if cr else None
        servers.append(
            Server(
                hostname=sh.hostname,
                project=sh.project,
                environment=sh.environment,
                provider=sh.provider,
                status="unknown",
                ip_public=sh.ip if sh.ip and not is_private else None,
                ip_private=sh.ip if sh.ip and is_private else None,
                ip_wireguard=wg_ip,
                roles=roles,
                containers=containers,
                health_checks=health_checks,
                metrics=metrics,
                cost_monthly_eur=sh.cost_monthly,
                last_seen=datetime.now(timezone.utc),
            )
        )
        seen_hostnames.add(sh.hostname)

    for s in servers:
        if s.hostname not in hc_by_host and s.provider not in ("manual", "proxmox"):
            if not s.project:
                logger.warning(
                    "Unconfigured server: %s (provider: %s)", s.hostname, s.provider
                )

    return servers


def _attach_resources(
    servers: list[Server],
    discovered_servers: list[DiscoveredServer],
    discovered_resources: list[DiscoveredResource],
) -> tuple[list[Resource], dict[str, list[Resource]]]:
    resources: list[Resource] = []
    for dr in discovered_resources:
        resources.append(
            Resource(
                type=dr.type,
                name=dr.name,
                details=dr.details,
                cost_monthly_eur=dr.cost_monthly_eur,
                provider=dr.provider,
                attached_to=dr.attached_to,
            )
        )

    servers_by_hostname: dict[str, Server] = {s.hostname: s for s in servers}
    provider_id_to_hostname: dict[str, str] = {}
    for ds in discovered_servers:
        if ds.provider_id:
            provider_id_to_hostname[ds.provider_id] = ds.hostname

    for r in resources:
        if r.attached_to:
            hostname = r.attached_to
            if hostname not in servers_by_hostname:
                hostname = provider_id_to_hostname.get(r.attached_to, r.attached_to)
            target = servers_by_hostname.get(hostname)
            if target:
                target.resources.append(r)

    resources_by_project: dict[str, list[Resource]] = {}
    for i, dr in enumerate(discovered_resources):
        r = resources[i]
        if not r.attached_to:
            proj = dr.project or "__unassigned__"
            resources_by_project.setdefault(proj, []).append(r)

    return resources, resources_by_project


def _build_customer_hierarchy(
    config: AppConfig,
    servers: list[Server],
    resources_by_project: dict[str, list[Resource]],
) -> list[CustomerDTO]:
    servers_by_project: dict[str, list[Server]] = {}
    for s in servers:
        proj = s.project or "__unassigned__"
        servers_by_project.setdefault(proj, []).append(s)

    ext_services_by_project: dict[str, list[ExternalServiceDTO]] = {}
    for es_cfg in config.external_services:
        if not config.customer_for_project(es_cfg.project):
            logger.warning(
                "External service '%s' references unknown project: %s",
                es_cfg.name,
                es_cfg.project,
            )
        ext_services_by_project.setdefault(es_cfg.project, []).append(
            ExternalServiceDTO(
                name=es_cfg.name,
                platform=es_cfg.platform,
                description=es_cfg.description,
                url=es_cfg.url,
                cost_monthly_eur=es_cfg.cost_monthly_eur,
            )
        )

    customers: list[CustomerDTO] = []
    for cc in config.customers:
        projects: list[Project] = []
        customer_total = 0.0
        for proj_name in cc.projects:
            proj_servers = servers_by_project.get(proj_name, [])
            proj_resources = resources_by_project.get(proj_name, [])
            proj_ext_services = ext_services_by_project.get(proj_name, [])
            proj_cost = sum(s.cost_monthly_eur or 0 for s in proj_servers)
            proj_cost += sum(r.cost_monthly_eur or 0 for r in proj_resources)
            proj_cost += sum(es.cost_monthly_eur or 0 for es in proj_ext_services)
            projects.append(
                Project(
                    name=proj_name,
                    customer=cc.slug,
                    servers=proj_servers,
                    resources=proj_resources,
                    external_services=proj_ext_services,
                    total_cost_monthly_eur=proj_cost if proj_cost > 0 else None,
                )
            )
            customer_total += proj_cost
        customers.append(
            CustomerDTO(
                name=cc.name,
                slug=cc.slug,
                projects=projects,
                total_cost_monthly_eur=customer_total if customer_total > 0 else None,
            )
        )

    return customers


def reconcile(
    config: AppConfig,
    discovered_servers: list[DiscoveredServer],
    discovered_resources: list[DiscoveredResource],
    host_configs: list[HostConfig],
    wg_peers: dict[str, str],
    connector_results: list[ConnectorResult],
) -> list[CustomerDTO]:
    hc_by_host: dict[str, HostConfig] = {hc.hostname: hc for hc in host_configs}
    cr_by_host = _merge_connector_results(connector_results)

    servers = _build_servers(config, discovered_servers, hc_by_host, wg_peers, cr_by_host)
    _resources, resources_by_project = _attach_resources(
        servers, discovered_servers, discovered_resources
    )

    return _build_customer_hierarchy(config, servers, resources_by_project)


def group_by_provider(customers: list[CustomerDTO]) -> dict[str, list[Server]]:
    result: dict[str, list[Server]] = {}
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                result.setdefault(s.provider, []).append(s)
    return result
