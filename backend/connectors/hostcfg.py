"""Sync HostcfgCollector — port of `app/collectors/hostcfg.py`.

Drops the `asyncio.to_thread` wrapper since we're already sync. The
directory walk pattern (`hostcfg/<project>/<env>/<hostname>/host_roles.yml`)
and the peers.yml parser are unchanged.
"""
from __future__ import annotations

import logging
from pathlib import Path

import yaml

from core.dtos import HostConfig

logger = logging.getLogger(__name__)


def _read_yaml(path: Path):
    with open(path) as f:
        return yaml.safe_load(f)


class HostcfgCollector:
    def __init__(self, base_path: str | Path) -> None:
        self.base_path = Path(base_path)

    def collect_hosts(self) -> list[HostConfig]:
        hosts: list[HostConfig] = []
        hostcfg_dir = self.base_path
        if not hostcfg_dir.is_dir():
            logger.warning("hostcfg directory not found: %s", hostcfg_dir)
            return hosts

        for project_dir in sorted(hostcfg_dir.iterdir()):
            if not project_dir.is_dir() or project_dir.name.startswith("."):
                continue
            for env_dir in sorted(project_dir.iterdir()):
                if not env_dir.is_dir() or env_dir.name.startswith("."):
                    continue
                for host_dir in sorted(env_dir.iterdir()):
                    if not host_dir.is_dir() or host_dir.name.startswith("."):
                        continue
                    roles_file = host_dir / "host_roles.yml"
                    roles: list[str] = []
                    if roles_file.exists():
                        try:
                            data = _read_yaml(roles_file)
                            if isinstance(data, list):
                                roles = [str(r) for r in data]
                            elif isinstance(data, dict) and "roles" in data:
                                roles = [str(r) for r in data["roles"]]
                        except Exception:  # noqa: BLE001
                            logger.exception("Failed to parse %s", roles_file)
                    hosts.append(
                        HostConfig(
                            hostname=host_dir.name,
                            project=project_dir.name,
                            environment=env_dir.name,
                            roles=roles,
                        )
                    )
        return hosts

    def collect_peers(self, peers_path: str | Path) -> dict[str, str]:
        peers_file = Path(peers_path)
        if not peers_file.exists():
            logger.warning("peers.yml not found: %s", peers_file)
            return {}

        mapping: dict[str, str] = {}
        try:
            data = _read_yaml(peers_file)
            if not isinstance(data, (list, dict)):
                return mapping
            peers = data if isinstance(data, list) else data.get("peers", [])
            for peer in peers:
                if isinstance(peer, dict):
                    name = peer.get("name") or peer.get("hostname")
                    ip = peer.get("ip") or peer.get("allowed_ips", "").split("/")[0]
                    if name and ip:
                        mapping[name] = ip
        except Exception:  # noqa: BLE001
            logger.exception("Failed to parse peers file: %s", peers_file)
        return mapping
