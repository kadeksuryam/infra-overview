from __future__ import annotations

import logging

import httpx

from app.config import ProviderConfig
from app.models import DiscoveredResource, DiscoveredServer
from app.providers.base import CloudProvider
from app.retry import retry_async

logger = logging.getLogger(__name__)

HETZNER_ROBOT_API = "https://robot-ws.your-server.de"
_RETRYABLE_EXCEPTIONS = (httpx.TimeoutException, httpx.ConnectError)


class HetznerRobotProvider(CloudProvider):
    def __init__(self, config: ProviderConfig) -> None:
        super().__init__(config)
        self._username = config.extras.get("username") or config.resolve_env("username_env")
        self._password = config.extras.get("password") or config.resolve_env("password_env")

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "username", "label": "Username", "type": "text", "required": True},
            {"name": "password", "label": "Password", "type": "password", "required": True},
        ]

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        username = credentials.get("username", "")
        password = credentials.get("password", "")
        if not username or not password:
            return {"ok": False, "error": "Username and password required"}
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    f"{HETZNER_ROBOT_API}/server",
                    auth=httpx.BasicAuth(username, password),
                )
                resp.raise_for_status()
                servers = len(resp.json())
                # Also check storage boxes
                sb_resp = await client.get(
                    f"{HETZNER_ROBOT_API}/storagebox",
                    auth=httpx.BasicAuth(username, password),
                )
                storageboxes = len(sb_resp.json()) if sb_resp.status_code == 200 else 0
                parts = []
                if servers:
                    parts.append(f"{servers} server{'s' if servers != 1 else ''}")
                if storageboxes:
                    parts.append(f"{storageboxes} storage box{'es' if storageboxes != 1 else ''}")
                msg = f"Connected. Found {', '.join(parts)}." if parts else "Connected. No resources found."
                return {"ok": True, "message": msg}
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 401:
                return {"ok": False, "error": "Invalid credentials"}
            return {"ok": False, "error": f"HTTP {e.response.status_code}"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def _auth(self) -> httpx.BasicAuth | None:
        if self._username and self._password:
            return httpx.BasicAuth(self._username, self._password)
        return None

    async def discover_servers(self) -> list[DiscoveredServer]:
        auth = self._auth()
        if not auth:
            logger.warning("No credentials for Hetzner Robot provider %s", self.config.name)
            return []
        return await retry_async(
            self._discover_servers_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    async def _discover_servers_inner(self) -> list[DiscoveredServer]:
        auth = self._auth()
        servers: list[DiscoveredServer] = []
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{HETZNER_ROBOT_API}/server",
                    auth=auth,
                )
                resp.raise_for_status()
                for entry in resp.json():
                    s = entry.get("server", {})
                    ip_list = s.get("ip", [])
                    ip_public = ip_list[0] if isinstance(ip_list, list) and ip_list else (ip_list if isinstance(ip_list, str) else None)
                    servers.append(DiscoveredServer(
                        hostname=s.get("server_name", s.get("server_ip", "unknown")),
                        provider="hetzner_robot",
                        provider_name=self.config.name,
                        project=self.config.name,
                        status="running" if s.get("status") == "ready" else "unknown",
                        ip_public=ip_public,
                        server_type=s.get("product"),
                        location=s.get("dc"),
                    ))
        except httpx.HTTPError:
            logger.exception("Failed to discover servers from Hetzner Robot provider %s", self.config.name)
        return servers

    async def discover_resources(self) -> list[DiscoveredResource]:
        auth = self._auth()
        if not auth:
            return []
        return await retry_async(
            self._discover_resources_inner,
            max_retries=2,
            base_delay=2.0,
            retryable_exceptions=_RETRYABLE_EXCEPTIONS,
        )

    async def _discover_resources_inner(self) -> list[DiscoveredResource]:
        auth = self._auth()
        resources: list[DiscoveredResource] = []
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(
                    f"{HETZNER_ROBOT_API}/storagebox",
                    auth=auth,
                )
                resp.raise_for_status()
                for entry in resp.json():
                    sb = entry.get("storagebox", {})
                    resources.append(DiscoveredResource(
                        type="storage_box",
                        name=sb.get("name", f"storagebox-{sb.get('id', 'unknown')}"),
                        provider="hetzner_robot",
                        provider_name=self.config.name,
                        project=self.config.name,
                        details={
                            "disk_quota_tb": sb.get("disk_quota", 0) / 1024 if sb.get("disk_quota") else None,
                            "disk_usage_gb": sb.get("disk_usage"),
                            "location": sb.get("location"),
                        },
                    ))
        except httpx.HTTPError:
            logger.exception("Failed to discover storage boxes from Hetzner Robot provider %s", self.config.name)
        return resources
