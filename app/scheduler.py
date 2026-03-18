from __future__ import annotations

import asyncio
import logging

import httpx

from app.collectors.hostcfg import HostcfgCollector
from app.config import AppConfig, ConnectorsConfig
from app.connectors import create_connectors
from app.crypto import Crypto
from app.db import Database
from app.health.tracker import HealthTracker
from app.helpers import flatten_servers
from app.models import ConnectorResult, Customer, DiscoveredResource, DiscoveredServer, HostConfig, Server
from app.providers import create_provider
from app.reconciler import reconcile

logger = logging.getLogger(__name__)

_SENSITIVE_KEYS = {"token", "password", "api_key", "secret", "credentials"}
_DISCOVERY_TIMEOUT = 120  # seconds per provider discovery phase
_CONNECTOR_TIMEOUT = 60   # seconds per connector phase
_PROVIDER_CONCURRENCY = 5  # max concurrent provider discovery tasks


def _sanitize_error(msg: str) -> str:
    """Remove potential credential values from error messages."""
    import re
    # Mask anything that looks like a token/key value after common patterns
    sanitized = re.sub(
        r"(token|password|api_key|secret|credentials)['\"]?\s*[:=]\s*['\"]?[^\s,)}'\"]+",
        r"\1=***",
        msg,
        flags=re.IGNORECASE,
    )
    return sanitized


class Scheduler:
    def __init__(
        self,
        config: AppConfig,
        db: Database,
        crypto: Crypto,
    ) -> None:
        self.config = config
        self.db = db
        self.crypto = crypto
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._syncing = False

    @property
    def is_syncing(self) -> bool:
        return self._syncing

    async def run_once(self) -> None:
        """Run a single collection cycle, skipping if one is already running.

        Uses a local asyncio.Lock for in-process reentrancy and a PostgreSQL
        advisory lock so only one replica in a multi-replica K8s deployment
        runs collection at a time.
        """
        if self._lock.locked():
            logger.info("Skipping run_once — already in progress")
            return
        async with self._lock:
            acquired = await self.db.acquire_advisory_lock()
            if not acquired:
                logger.info("Skipping run_once — another replica holds the advisory lock")
                return
            self._syncing = True
            try:
                await self._run_once_inner()
            finally:
                self._syncing = False
                await self.db.release_advisory_lock()

    async def _discover_from_providers(
        self, errors: list[str],
    ) -> tuple[list[DiscoveredServer], list[DiscoveredResource], list]:
        """Discover servers and resources from all configured providers."""
        all_servers: list[DiscoveredServer] = []
        all_resources: list[DiscoveredResource] = []

        provider_configs = await self.db.load_admin_provider_configs(self.crypto)
        providers = []
        active_configs: list = []
        provider_errors: dict[str, str] = {}

        for pc in provider_configs:
            try:
                providers.append(create_provider(pc))
                active_configs.append(pc)
            except Exception as e:
                errors.append(f"Failed to create provider {pc.name}: {_sanitize_error(str(e))}")
                logger.error("Failed to create provider %s: %s", pc.name, _sanitize_error(str(e)))
                provider_errors[pc.name] = str(e)

        sem = asyncio.Semaphore(_PROVIDER_CONCURRENCY)

        async def _limited_discover_servers(p):
            async with sem:
                return await asyncio.wait_for(p.discover_servers(), timeout=_DISCOVERY_TIMEOUT)

        async def _limited_discover_resources(p):
            async with sem:
                return await asyncio.wait_for(p.discover_resources(), timeout=_DISCOVERY_TIMEOUT)

        server_results = await asyncio.gather(
            *[_limited_discover_servers(p) for p in providers],
            return_exceptions=True,
        )
        resource_results = await asyncio.gather(
            *[_limited_discover_resources(p) for p in providers],
            return_exceptions=True,
        )

        for pc, result in zip(active_configs, server_results, strict=True):
            if isinstance(result, Exception):
                sanitized = _sanitize_error(str(result))
                errors.append(sanitized)
                logger.error("Provider server discovery error: %s", sanitized)
                provider_errors[pc.name] = sanitized
            else:
                all_servers.extend(result)

        for pc, result in zip(active_configs, resource_results, strict=True):
            if isinstance(result, Exception):
                sanitized = _sanitize_error(str(result))
                errors.append(sanitized)
                logger.error("Provider resource discovery error: %s", sanitized)
                provider_errors[pc.name] = sanitized
            else:
                all_resources.extend(result)

        # Update admin provider sync status
        for pc in provider_configs:
            server_count = sum(1 for s in all_servers if s.provider_name == pc.name)
            if pc.name in provider_errors:
                await self.db.update_admin_provider_sync(
                    pc.name, server_count, "error", provider_errors[pc.name],
                )
            else:
                await self.db.update_admin_provider_sync(pc.name, server_count, "ok")

        return all_servers, all_resources, providers

    async def _collect_host_configs(self, errors: list[str]) -> tuple[list[HostConfig], dict[str, str]]:
        """Collect host configs and WireGuard peers from infra repo."""
        host_configs: list[HostConfig] = []
        wg_peers: dict[str, str] = {}
        if self.config.infra_repo:
            try:
                collector = HostcfgCollector(self.config.infra_repo.hostcfg_path)
                host_configs = await collector.collect_hosts()
                wg_peers = await collector.collect_peers(self.config.infra_repo.peers_path)
            except Exception as e:
                errors.append(f"Hostcfg collection failed: {e}")
                logger.exception("Hostcfg collection failed")
        return host_configs, wg_peers

    async def _run_connectors_per_customer(
        self,
        customers,
        customer_connectors: dict[str, ConnectorsConfig],
        errors: list[str],
    ) -> list[ConnectorResult]:
        """Run all connectors per-customer (Prometheus, direct scrape, Uptime Kuma, healthchecks)."""
        all_results: list[ConnectorResult] = []

        for c in customers:
            servers: list[Server] = []
            for p in c.projects:
                servers.extend(p.servers)
            if not servers:
                continue

            cfg = customer_connectors.get(c.slug, ConnectorsConfig())
            connectors = create_connectors(cfg)
            if not connectors:
                continue

            outcomes = await asyncio.gather(
                *[asyncio.wait_for(conn.collect_all(servers), timeout=_CONNECTOR_TIMEOUT)
                  for conn in connectors],
                return_exceptions=True,
            )
            for i, outcome in enumerate(outcomes):
                if isinstance(outcome, Exception):
                    connector_name = type(connectors[i]).__name__
                    sanitized = _sanitize_error(str(outcome))
                    errors.append(f"{connector_name} for {c.slug} failed: {sanitized}")
                    logger.warning("%s for %s failed: %s", connector_name, c.slug, sanitized)
                else:
                    all_results.extend(outcome)

            # Close connector HTTP clients
            for conn in connectors:
                await conn.close()

        return all_results

    async def _cache_optimizations(self, customers, customer_connectors, providers) -> None:
        """Fetch server types and compute optimization suggestions per-customer."""
        from app.forecaster import compute_trends
        from app.metrics.prometheus import PrometheusClient
        from app.optimizer import analyze as run_optimizer

        for provider in providers:
            try:
                server_types = await provider.list_server_types()
                if server_types:
                    await self.db.store_server_types(server_types)
            except (httpx.HTTPError, ValueError, TypeError) as e:
                logger.warning("Failed to fetch server types from %s: %s",
                               type(provider).__name__, e)

        all_utilization: dict = {}
        all_trends = []
        final_servers = flatten_servers(customers)

        # Collect utilization and trends per-customer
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

                # Utilization
                utilization = await client.collect_utilization(servers)
                if utilization:
                    all_utilization.update(utilization)

                # Trends
                try:
                    weekly_data = await client.collect_weekly_trends(servers)
                    for hostname, metrics in weekly_data.items():
                        all_trends.extend(compute_trends(hostname, metrics))
                except (httpx.HTTPError, KeyError, ValueError) as e:
                    logger.warning("Failed to compute trends for %s: %s", c.slug, e)

            except (httpx.HTTPError, KeyError, ValueError) as e:
                logger.warning("Failed to collect utilization for %s: %s", c.slug, e)

        # Store aggregated results
        if all_utilization:
            await self.db.store_utilization(all_utilization)
            all_server_types = await self.db.load_server_types()
            if all_server_types:
                suggestions = await run_optimizer(final_servers, all_server_types, all_utilization)
                await self.db.store_optimizations(suggestions)

        if all_trends:
            await self.db.store_trends(all_trends)

    async def _record_health_history(
        self,
        customers: list[Customer],
        connector_results: list[ConnectorResult],
    ) -> None:
        """Record health check results and track incidents."""
        # Build hostname -> customer_slug map
        host_to_customer: dict[str, str] = {}
        for c in customers:
            for p in c.projects:
                for s in p.servers:
                    host_to_customer[s.hostname] = c.slug

        # Filter results that have health_checks
        tracker = HealthTracker(self.db)
        for result in connector_results:
            if not result.health_checks:
                continue
            customer_slug = host_to_customer.get(result.hostname, "unknown")
            try:
                await tracker.record_and_track(customer_slug, result.hostname, result.health_checks)
            except Exception:
                logger.warning(
                    "Failed to record health history for %s", result.hostname, exc_info=True,
                )

        try:
            await tracker.prune()
        except Exception:
            logger.warning("Failed to prune health history", exc_info=True)

    async def _run_once_inner(self) -> None:
        run_id = await self.db.log_collection_run("running")
        errors: list[str] = []
        providers: list = []
        try:
            merged_config = await self.db.build_app_config_from_db(self.crypto, self.config)
            customer_connectors = await self.db.load_customer_connectors_map(self.crypto)

            all_servers, all_resources, providers = await self._discover_from_providers(errors)
            host_configs, wg_peers = await self._collect_host_configs(errors)

            # Build preliminary server list
            preliminary = reconcile(
                merged_config, all_servers, all_resources, host_configs, wg_peers, [],
            )
            preliminary_servers = flatten_servers(preliminary)

            # Run all connectors per-customer
            connector_results = await self._run_connectors_per_customer(
                preliminary, customer_connectors, errors,
            )

            # Final reconciliation with connector data
            customers = reconcile(
                merged_config, all_servers, all_resources,
                host_configs, wg_peers, connector_results,
            )

            # Apply cost overrides from admin settings
            cost_overrides = await self.db.load_cost_overrides_map()
            if cost_overrides:
                for c in customers:
                    for p in c.projects:
                        for s in p.servers:
                            if s.hostname in cost_overrides:
                                s.cost_monthly_eur = cost_overrides[s.hostname]
                        # Recalculate project total
                        proj_cost = sum(s.cost_monthly_eur or 0 for s in p.servers)
                        proj_cost += sum(r.cost_monthly_eur or 0 for r in p.resources)
                        proj_cost += sum(es.cost_monthly_eur or 0 for es in p.external_services)
                        p.total_cost_monthly_eur = proj_cost if proj_cost > 0 else None
                    cust_cost = sum(p.total_cost_monthly_eur or 0 for p in c.projects)
                    c.total_cost_monthly_eur = cust_cost if cust_cost > 0 else None

            await self._cache_optimizations(customers, customer_connectors, providers)

            await self._record_health_history(customers, connector_results)

            await self.db.store_customers(customers)
            await self.db.prune_collection_runs()
            await self.db.prune_stale_cache()
            status = "completed_with_errors" if errors else "completed"
            await self.db.finish_collection_run(run_id, status, errors if errors else None)
            logger.info("Collection run %d finished: %s", run_id, status)

        except Exception as e:  # catch-all: persist any failure to the collection_runs table
            errors.append(str(e))
            await self.db.finish_collection_run(run_id, "failed", errors)
            logger.exception("Collection run %d failed", run_id)
        finally:
            # Close provider HTTP clients
            for p in providers:
                try:
                    await p.close()
                except Exception:  # best-effort cleanup
                    pass

    async def _loop(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception:  # catch-all: scheduler loop must not die on transient errors
                logger.exception("Scheduler loop error")
            await asyncio.sleep(self.config.poll_interval_seconds)

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
