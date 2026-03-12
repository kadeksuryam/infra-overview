# Plan 03: Proxmox Provider

## Context

The infrastructure includes on-premises Proxmox environments (mentioned in the workspace overview), but these servers are currently managed only via `static_hosts` — manually entered with no auto-discovery, no resource tracking, and no live status. Proxmox has a full REST API that can provide this data automatically.

## Goal

A new provider that discovers VMs, LXC containers, storage, and networks from Proxmox VE clusters via its REST API. Follows the same pattern as `HetznerCloudProvider`.

## Design

### Proxmox API Overview

- Auth: API token (`PVEAPIToken=USER@REALM!TOKENID=SECRET`) or username/password → ticket
- Base URL: `https://<proxmox-host>:8006/api2/json`
- Key endpoints:
  - `GET /nodes` — list cluster nodes
  - `GET /nodes/{node}/qemu` — list VMs on a node
  - `GET /nodes/{node}/lxc` — list LXC containers on a node
  - `GET /nodes/{node}/qemu/{vmid}/status/current` — VM status and resource usage
  - `GET /nodes/{node}/qemu/{vmid}/config` — VM configuration (CPU, RAM, disks)
  - `GET /nodes/{node}/storage` — storage pools
  - `GET /cluster/resources` — cluster-wide resource overview

### New Provider: `app/providers/proxmox.py`

Implements `CloudProvider` ABC from `app/providers/base.py`.

```python
class ProxmoxProvider(CloudProvider):
    def __init__(self, config: ProviderConfig):
        # config.extras: {"url", "token_id", "token_secret"} or {"url", "username", "password"}
        # Prefer API token auth (no session management needed)

    async def discover_servers(self) -> list[DiscoveredServer]:
        # 1. GET /nodes to list cluster nodes
        # 2. For each node: GET /nodes/{node}/qemu + /nodes/{node}/lxc
        # 3. For each VM/CT: extract name, status, IPs, CPU, RAM, disk
        # 4. Map Proxmox status: "running" → "running", "stopped" → "off"
        # Return DiscoveredServer with:
        #   - hostname: VM/CT name
        #   - provider_name: config.name
        #   - provider_id: "qemu/{vmid}" or "lxc/{vmid}"
        #   - server_type: e.g. "4cpu-8gb" (constructed from config)
        #   - ip_public/ip_private: from VM's network config or QEMU agent

    async def discover_resources(self) -> list[DiscoveredResource]:
        # Discover storage pools, ISO images, backup volumes
        # GET /nodes/{node}/storage/{storage}/content for each storage
        # Return DiscoveredResource for notable items (large disks, backups)

    @staticmethod
    async def test_connection(credentials: dict) -> dict:
        # Try GET /version with provided credentials
        # Return {"ok": True, "message": "Proxmox VE 8.x"} or error

    @classmethod
    def credential_fields(cls) -> list[dict]:
        return [
            {"name": "url", "label": "Proxmox URL", "type": "url", "required": True,
             "placeholder": "https://proxmox.example.com:8006"},
            {"name": "token_id", "label": "API Token ID", "type": "text", "required": True,
             "placeholder": "user@pam!mytoken"},
            {"name": "token_secret", "label": "API Token Secret", "type": "password", "required": True},
            {"name": "verify_ssl", "label": "Verify SSL", "type": "checkbox", "required": False},
        ]
```

### IP Discovery Strategy

Proxmox VM IPs can be obtained from:
1. **QEMU Guest Agent** (`GET /nodes/{node}/qemu/{vmid}/agent/network-get-interfaces`) — most reliable but requires agent installed
2. **Cloud-init config** — if VM uses cloud-init, IP is in config
3. **VM config** (`net0` field) — shows MAC but not IP
4. **Firewall/DHCP** — external, not available via API

**Approach:** Try QEMU agent first (with short timeout), fall back to cloud-init config, then skip IP if neither available. Log warning for VMs without discoverable IPs.

### Registration

In `app/providers/__init__.py`:
```python
from app.providers.proxmox import ProxmoxProvider

_PROVIDER_TYPES = {
    "hetzner_cloud": HetznerCloudProvider,
    "hetzner_robot": HetznerRobotProvider,
    "proxmox": ProxmoxProvider,
}
```

### Admin UI

The admin provider form already dynamically renders `credential_fields()` — no template changes needed. The Proxmox provider just needs to implement `credential_fields()` correctly.

### SSL Verification

Proxmox often uses self-signed certs. The provider should support `verify_ssl: false` in credentials, passed to `httpx.AsyncClient(verify=False)`.

## Files to Create/Modify

| File | Action |
|------|--------|
| `app/providers/proxmox.py` | **Create** — new provider |
| `app/providers/__init__.py` | **Modify** — register in `_PROVIDER_TYPES` |
| `tests/test_proxmox.py` | **Create** — unit tests |

## Testing

1. **Unit tests** (mock httpx responses via respx):
   - Discover VMs and LXC containers across multiple nodes
   - Handle offline nodes gracefully
   - IP extraction from QEMU agent vs fallback
   - Status mapping (running, stopped, paused)
   - Resource discovery (storage pools)
   - `test_connection` with valid/invalid credentials
   - Self-signed cert handling
2. **Integration:** Add proxmox provider config to scheduler test, verify servers flow through reconciler
3. **Manual:** Connect to a real Proxmox cluster, verify VMs appear on dashboard with correct specs and status
