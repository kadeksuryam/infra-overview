"""Environment-variable configuration.

Legacy env var names are preserved so existing .env files keep working
(`DATABASE_URL`, `OVERVIEW_AUTH_PASSWORD`, `ENCRYPTION_KEY`,
`POLL_INTERVAL_SECONDS`, `INFRA_REPO_*`, rate-limit envs, etc).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache


@dataclass(frozen=True)
class AppSettings:
    database_url: str = ""
    auth_password: str = ""
    encryption_key: str = ""
    poll_interval_seconds: int = 300
    infra_repo_url: str = ""
    infra_repo_branch: str = "main"
    infra_repo_hostcfg_path: str = "hostcfg"
    infra_repo_peers_path: str = "wireguard/peers.yml"
    login_rate_limit: int = 5
    login_rate_window: int = 60
    api_rate_limit: int = 60
    api_rate_window: int = 60
    admin_rate_limit: int = 30
    admin_rate_window: int = 60
    cors_origins: tuple[str, ...] = field(default_factory=tuple)


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


@lru_cache(maxsize=1)
def settings() -> AppSettings:
    return AppSettings(
        database_url=os.environ.get("DATABASE_URL", ""),
        auth_password=os.environ.get("OVERVIEW_AUTH_PASSWORD", ""),
        encryption_key=os.environ.get("ENCRYPTION_KEY", ""),
        poll_interval_seconds=_int("POLL_INTERVAL_SECONDS", 300),
        infra_repo_url=os.environ.get("INFRA_REPO_URL", ""),
        infra_repo_branch=os.environ.get("INFRA_REPO_BRANCH", "main"),
        infra_repo_hostcfg_path=os.environ.get("INFRA_REPO_HOSTCFG_PATH", "hostcfg"),
        infra_repo_peers_path=os.environ.get(
            "INFRA_REPO_PEERS_PATH", "wireguard/peers.yml"
        ),
        login_rate_limit=_int("LOGIN_RATE_LIMIT", 5),
        login_rate_window=_int("LOGIN_RATE_WINDOW", 60),
        api_rate_limit=_int("API_RATE_LIMIT", 60),
        api_rate_window=_int("API_RATE_WINDOW", 60),
        admin_rate_limit=_int("ADMIN_RATE_LIMIT", 30),
        admin_rate_window=_int("ADMIN_RATE_WINDOW", 60),
        cors_origins=tuple(
            o.strip()
            for o in os.environ.get("CORS_ORIGINS", "").split(",")
            if o.strip()
        ),
    )


def reload_settings() -> AppSettings:
    """Clear the cache — used in tests when env vars change."""
    settings.cache_clear()
    return settings()
