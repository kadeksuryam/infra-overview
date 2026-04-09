"""Sync scheduler cycle — port of `app/scheduler.py`.

The orchestration is faithful to the legacy code:

  1. Build merged AppConfig from admin DB rows
  2. Discover servers + resources from all enabled providers (concurrent
     via ThreadPoolExecutor with the same per-stage timeouts)
  3. Collect host configs + WireGuard peers from the infra repo
  4. Run all per-customer connectors against preliminary servers
  5. Reconcile final customer/project/server hierarchy with connector data
  6. Apply cost overrides
  7. Cache utilization + optimizations + trends
  8. Record health history + open/close incidents
  9. Persist customers JSON blobs + collection-run row
 10. Prune stale runs and cache rows

The whole thing runs under a Postgres advisory lock so multi-replica
deployments don't double-collect.
"""
from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from typing import Iterable

import httpx

from admin_panel import repositories as admin_repo
from analytics import repositories as analytics_repo
from analytics.forecaster import compute_trends
from analytics.optimizer import analyze as run_optimizer
from connectors import create_connectors
from connectors.hostcfg import HostcfgCollector
from connectors.prometheus import PrometheusClient
from core.advisory_lock import advisory_lock
from core.app_config import AppConfig, ConnectorsConfig, load_config_from_env
from core.crypto import get_crypto
from core.dtos import (
    ConnectorResult,
    DiscoveredResource,
    DiscoveredServer,
    HostConfig,
)
from core.helpers import flatten_servers
from health import repositories as health_repo
from inventory import repositories as inv_repo
from inventory.reconciler import reconcile
from providers import create_provider

logger = logging.getLogger(__name__)

_SENSITIVE_PATTERN = re.compile(
    r"(token|password|api_key|secret|credentials)['\"]?\s*[:=]\s*['\"]?[^\s,)}'\"]+",
    re.IGNORECASE,
)
_DISCOVERY_TIMEOUT = 120  # seconds per provider discovery
_CONNECTOR_TIMEOUT = 60   # seconds per connector
_PROVIDER_CONCURRENCY = 5

_in_process_lock = threading.Lock()


def _sanitize_error(msg: str) -> str:
    return _SENSITIVE_PATTERN.sub(r"\1=***", msg)


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def run_cycle() -> None:
    """Run a single full collection cycle. Used by:
      - the `run_scheduler` management command (CLI / docker-compose loop)
      - the /api/v1/refresh endpoint (via `run_cycle_async`)
    """
    if not _in_process_lock.acquire(blocking=False):
        logger.info("Skipping run_cycle — another in-process cycle is running")
        return
    try:
        with advisory_lock() as got:
            if not got:
                logger.info(
                    "Skipping run_cycle — another replica holds the advisory lock"
                )
                return
            from inventory.views import set_scheduler_running

            set_scheduler_running(True)
            try:
                _run_cycle_inner()
            finally:
                set_scheduler_running(False)
    finally:
        _in_process_lock.release()


def run_cycle_async() -> None:
    """Spawn run_cycle in a background daemon thread (fire-and-forget)."""
    threading.Thread(target=run_cycle, daemon=True).start()


# ---------------------------------------------------------------------------
# Stage runners
# ---------------------------------------------------------------------------


def _run_cycle_inner() -> None:
    crypto = get_crypto()
    run_id = inv_repo.start_collection_run()
    errors: list[str] = []
    providers_objs: list = []
    try:
        merged_config = _build_app_config(crypto)
        customer_connectors = admin_repo.load_customer_connectors_map(crypto)

        all_servers, all_resources, providers_objs = _discover_from_providers(
            crypto, errors
        )
        host_configs, wg_peers = _collect_host_configs(merged_config, errors)

        # Preliminary reconciliation (no connector data yet)
        preliminary = reconcile(
            merged_config, all_servers, all_resources, host_configs, wg_peers, []
        )

        connector_results = _run_connectors_per_customer(
            preliminary, customer_connectors, errors
        )

        # Final reconciliation with connector data
        customers = reconcile(
            merged_config,
            all_servers,
            all_resources,
            host_configs,
            wg_peers,
            connector_results,
        )

        _apply_cost_overrides(customers)
        _cache_analytics(customers, customer_connectors, providers_objs)
        _record_health(customers, connector_results)

        inv_repo.store_customers(customers)
        inv_repo.prune_collection_runs()
        analytics_repo.prune_stale_cache()

        status = "completed_with_errors" if errors else "completed"
        inv_repo.finish_collection_run(run_id, status, errors or None)
        logger.info("Collection run %d finished: %s", run_id, status)

    except Exception as e:  # noqa: BLE001 — top-level catch-all so we always log
        errors.append(_sanitize_error(str(e)))
        inv_repo.finish_collection_run(run_id, "failed", errors)
        logger.exception("Collection run %d failed", run_id)
    finally:
        for p in providers_objs:
            try:
                p.close()
            except Exception:  # noqa: BLE001 — best-effort cleanup
                pass


def _build_app_config(crypto) -> AppConfig:
    """Build an AppConfig from the env baseline + admin DB rows.

    The legacy code lived in db.build_app_config_from_db; we recreate it
    here from the new repository functions.
    """
    from core.app_config import (
        CustomerConfig,
        ExternalServiceConfig,
        StaticHostConfig,
    )

    base = load_config_from_env()

    # Customers come from admin_customers (slug + name); their projects come
    # from joining with admin_static_hosts.project for that customer slug.
    static_hosts_rows = admin_repo.list_admin_static_hosts()
    by_customer_projects: dict[str, set[str]] = {}
    for row in static_hosts_rows:
        slug = row.get("customer_slug") or ""
        if slug:
            by_customer_projects.setdefault(slug, set()).add(row["project"])
    # Also pull projects from admin_external_services
    for row in admin_repo.list_admin_external_services():
        slug = row.get("customer_slug") or ""
        if slug:
            by_customer_projects.setdefault(slug, set()).add(row["project"])

    # And from active providers' customer_slug → use provider name as project
    for pc in admin_repo.load_admin_provider_configs(crypto):
        # ProviderConfig has no customer_slug attr; pull from raw row
        pass
    provider_customer_map = admin_repo.get_admin_provider_customer_map()
    for prov_name, slug in provider_customer_map.items():
        by_customer_projects.setdefault(slug, set()).add(prov_name)

    customers = [
        CustomerConfig(name=row["name"], slug=row["slug"], projects=sorted(by_customer_projects.get(row["slug"], [])))
        for row in admin_repo.list_admin_customers()
    ]

    static_hosts = [
        StaticHostConfig(
            hostname=row["hostname"],
            project=row["project"],
            environment=row["environment"],
            provider=row["provider"],
            ip=row.get("ip"),
            cost_monthly=row.get("cost_monthly"),
        )
        for row in static_hosts_rows
    ]

    external_services = [
        ExternalServiceConfig(
            project=row["project"],
            platform=row["platform"],
            name=row["name"],
            description=row.get("description"),
            url=row.get("url"),
            cost_monthly_eur=row.get("cost_monthly_eur"),
        )
        for row in admin_repo.list_admin_external_services()
    ]

    base.customers = customers
    base.external_services = external_services
    base.static_hosts = static_hosts
    base.providers = admin_repo.load_admin_provider_configs(crypto)
    return base


def _discover_from_providers(
    crypto, errors: list[str]
) -> tuple[list[DiscoveredServer], list[DiscoveredResource], list]:
    all_servers: list[DiscoveredServer] = []
    all_resources: list[DiscoveredResource] = []

    provider_configs = admin_repo.load_admin_provider_configs(crypto)
    providers: list = []
    active_configs: list = []
    provider_errors: dict[str, str] = {}

    for pc in provider_configs:
        try:
            providers.append(create_provider(pc))
            active_configs.append(pc)
        except Exception as e:  # noqa: BLE001
            sanitized = _sanitize_error(str(e))
            errors.append(f"Failed to create provider {pc.name}: {sanitized}")
            logger.error("Failed to create provider %s: %s", pc.name, sanitized)
            provider_errors[pc.name] = sanitized

    server_results = _parallel_with_timeout(
        [(pc, p.discover_servers) for pc, p in zip(active_configs, providers)],
        max_workers=_PROVIDER_CONCURRENCY,
        timeout=_DISCOVERY_TIMEOUT,
    )
    resource_results = _parallel_with_timeout(
        [(pc, p.discover_resources) for pc, p in zip(active_configs, providers)],
        max_workers=_PROVIDER_CONCURRENCY,
        timeout=_DISCOVERY_TIMEOUT,
    )

    for pc, result in server_results:
        if isinstance(result, Exception):
            sanitized = _sanitize_error(str(result))
            errors.append(sanitized)
            logger.error("Provider server discovery error: %s", sanitized)
            provider_errors[pc.name] = sanitized
        else:
            all_servers.extend(result)

    for pc, result in resource_results:
        if isinstance(result, Exception):
            sanitized = _sanitize_error(str(result))
            errors.append(sanitized)
            logger.error("Provider resource discovery error: %s", sanitized)
            provider_errors[pc.name] = sanitized
        else:
            all_resources.extend(result)

    for pc in provider_configs:
        server_count = sum(1 for s in all_servers if s.provider_name == pc.name)
        if pc.name in provider_errors:
            admin_repo.update_admin_provider_sync(
                pc.name, server_count, "error", provider_errors[pc.name]
            )
        else:
            admin_repo.update_admin_provider_sync(pc.name, server_count, "ok")

    return all_servers, all_resources, providers


def _collect_host_configs(
    config: AppConfig, errors: list[str]
) -> tuple[list[HostConfig], dict[str, str]]:
    host_configs: list[HostConfig] = []
    wg_peers: dict[str, str] = {}
    if config.infra_repo:
        try:
            collector = HostcfgCollector(config.infra_repo.hostcfg_path)
            host_configs = collector.collect_hosts()
            wg_peers = collector.collect_peers(config.infra_repo.peers_path)
        except Exception as e:  # noqa: BLE001
            errors.append(f"Hostcfg collection failed: {e}")
            logger.exception("Hostcfg collection failed")
    return host_configs, wg_peers


def _run_connectors_per_customer(
    customers,
    customer_connectors: dict[str, ConnectorsConfig],
    errors: list[str],
) -> list[ConnectorResult]:
    all_results: list[ConnectorResult] = []
    for c in customers:
        servers = []
        for p in c.projects:
            servers.extend(p.servers)
        if not servers:
            continue

        cfg = customer_connectors.get(c.slug, ConnectorsConfig())
        connectors = create_connectors(cfg)
        if not connectors:
            continue

        outcomes = _parallel_with_timeout(
            [(conn, lambda conn=conn: conn.collect_all(servers)) for conn in connectors],
            max_workers=len(connectors),
            timeout=_CONNECTOR_TIMEOUT,
        )

        for conn, outcome in outcomes:
            if isinstance(outcome, Exception):
                connector_name = type(conn).__name__
                sanitized = _sanitize_error(str(outcome))
                errors.append(f"{connector_name} for {c.slug} failed: {sanitized}")
                logger.warning(
                    "%s for %s failed: %s", connector_name, c.slug, sanitized
                )
            else:
                all_results.extend(outcome)

        for conn in connectors:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    return all_results


def _apply_cost_overrides(customers) -> None:
    overrides = analytics_repo.load_cost_overrides_map()
    if not overrides:
        return
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                if s.hostname in overrides:
                    s.cost_monthly_eur = overrides[s.hostname]
            proj_cost = sum(s.cost_monthly_eur or 0 for s in p.servers)
            proj_cost += sum(r.cost_monthly_eur or 0 for r in p.resources)
            proj_cost += sum(es.cost_monthly_eur or 0 for es in p.external_services)
            p.total_cost_monthly_eur = proj_cost if proj_cost > 0 else None
        cust_cost = sum(p.total_cost_monthly_eur or 0 for p in c.projects)
        c.total_cost_monthly_eur = cust_cost if cust_cost > 0 else None


def _cache_analytics(customers, customer_connectors, providers) -> None:
    # Refresh server type catalog from each provider
    for provider in providers:
        try:
            for st in provider.list_server_types() or []:
                admin_repo.upsert_server_type(st)
        except (httpx.HTTPError, ValueError, TypeError) as e:
            logger.warning(
                "Failed to fetch server types from %s: %s",
                type(provider).__name__,
                e,
            )

    all_utilization: dict = {}
    all_trends: list = []
    final_servers = flatten_servers(customers)

    for c in customers:
        servers = []
        for p in c.projects:
            servers.extend(p.servers)
        if not servers:
            continue

        cfg = customer_connectors.get(c.slug, ConnectorsConfig())
        prom_cfg = cfg.prometheus
        if not prom_cfg.enabled or not prom_cfg.url:
            continue

        try:
            client = PrometheusClient(prom_cfg)

            utilization = client.collect_utilization(servers)
            if utilization:
                all_utilization.update(utilization)

            try:
                weekly_data = client.collect_weekly_trends(servers)
                for hostname, metrics in weekly_data.items():
                    all_trends.extend(compute_trends(hostname, metrics))
            except (httpx.HTTPError, KeyError, ValueError) as e:
                logger.warning(
                    "Failed to compute trends for %s: %s", c.slug, e
                )
        except (httpx.HTTPError, KeyError, ValueError) as e:
            logger.warning("Failed to collect utilization for %s: %s", c.slug, e)

    if all_utilization:
        analytics_repo.store_utilization(all_utilization)
        all_server_types = admin_repo.list_server_types()
        if all_server_types:
            suggestions = run_optimizer(
                final_servers, all_server_types, all_utilization
            )
            analytics_repo.store_optimizations(suggestions)

    if all_trends:
        analytics_repo.store_trends(all_trends)


def _record_health(customers, connector_results: list[ConnectorResult]) -> None:
    """Record health checks per-host and let the tracker logic open/close
    incidents on status transitions.

    The legacy HealthTracker is replaced by a thin inline implementation
    using `health.repositories` directly — same semantics: insert checks,
    detect status transitions, open/close incidents, prune old data.
    """
    from datetime import datetime, timezone

    host_to_customer: dict[str, str] = {}
    for c in customers:
        for p in c.projects:
            for s in p.servers:
                host_to_customer[s.hostname] = c.slug

    for result in connector_results:
        if not result.health_checks:
            continue
        customer_slug = host_to_customer.get(result.hostname, "unknown")

        check_dicts: list[dict] = []
        for hs in result.health_checks:
            check_dicts.append(
                {
                    "hostname": result.hostname,
                    "check_name": hs.name,
                    "check_type": hs.check_type or "http",
                    "status": hs.status,
                    "response_time_ms": hs.response_time_ms,
                    "checked_at": hs.last_check or datetime.now(timezone.utc),
                }
            )

        try:
            health_repo.insert_health_checks(customer_slug, check_dicts)
        except Exception:  # noqa: BLE001
            logger.warning(
                "Failed to record health history for %s",
                result.hostname,
                exc_info=True,
            )
            continue

        # Incident transitions
        for hs in result.health_checks:
            try:
                last = health_repo.get_last_status_before(
                    result.hostname, hs.name, hs.last_check or datetime.now(timezone.utc)
                )
                open_incident = health_repo.get_open_incident_for_check(
                    result.hostname, hs.name
                )
                now = hs.last_check or datetime.now(timezone.utc)

                if hs.status != "up" and last == "up" and not open_incident:
                    health_repo.open_incident(
                        customer_slug=customer_slug,
                        hostname=result.hostname,
                        check_name=hs.name,
                        check_type=hs.check_type or "http",
                        started_at=now,
                        previous_status=last,
                        incident_status=hs.status,
                    )
                elif hs.status == "up" and open_incident:
                    started = open_incident["started_at"]
                    duration = int((now - started).total_seconds()) if started else 0
                    health_repo.close_incident(open_incident["id"], now, duration)
            except Exception:  # noqa: BLE001
                logger.debug(
                    "Health incident bookkeeping failed for %s/%s",
                    result.hostname,
                    hs.name,
                    exc_info=True,
                )

    try:
        health_repo.prune_health_history()
    except Exception:  # noqa: BLE001
        logger.warning("Failed to prune health history", exc_info=True)


# ---------------------------------------------------------------------------
# Concurrency helper — sync replacement for asyncio.gather + Semaphore
# ---------------------------------------------------------------------------


def _parallel_with_timeout(
    items: Iterable[tuple[object, callable]],
    max_workers: int,
    timeout: int,
) -> list[tuple[object, object]]:
    """Run each (key, callable) in parallel, return [(key, result_or_exception)]."""
    items_list = list(items)
    if not items_list:
        return []
    out: list[tuple[object, object]] = []
    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as ex:
        future_to_key = {ex.submit(fn): key for key, fn in items_list}
        for fut, key in list(future_to_key.items()):
            try:
                result = fut.result(timeout=timeout)
            except FuturesTimeoutError as e:
                result = e
            except Exception as e:  # noqa: BLE001
                result = e
            out.append((key, result))
    return out
