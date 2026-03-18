import pytest
import yaml

from app.collectors.hostcfg import HostcfgCollector


@pytest.fixture
def mock_hostcfg(tmp_path):
    """Create a mock hostcfg directory structure."""
    # pv-site-v2/prod/pvapp-v2-prod/
    host_dir = tmp_path / "pv-site-v2" / "prod" / "pvapp-v2-prod"
    host_dir.mkdir(parents=True)
    (host_dir / "host_roles.yml").write_text(yaml.dump(["docker", "ssh", "passwd", "systemd"]))

    # pv-site-v2/demo/pvapp-v2-demo/
    host_dir2 = tmp_path / "pv-site-v2" / "demo" / "pvapp-v2-demo"
    host_dir2.mkdir(parents=True)
    (host_dir2 / "host_roles.yml").write_text(yaml.dump({"roles": ["docker", "ssh"]}))

    # pv-site/prod/pvapp-prod/ (no host_roles.yml)
    host_dir3 = tmp_path / "pv-site" / "prod" / "pvapp-prod"
    host_dir3.mkdir(parents=True)

    return tmp_path


@pytest.fixture
def mock_peers(tmp_path):
    peers_file = tmp_path / "peers.yml"
    peers_data = [
        {"name": "pvapp-v2-prod", "ip": "10.10.100.1"},
        {"name": "pvapp-v2-demo", "ip": "10.10.100.2"},
        {"name": "pvapp-prod", "ip": "10.10.100.3"},
    ]
    peers_file.write_text(yaml.dump(peers_data))
    return peers_file


@pytest.mark.asyncio
async def test_collect_hosts(mock_hostcfg):
    collector = HostcfgCollector(mock_hostcfg)
    hosts = await collector.collect_hosts()
    assert len(hosts) == 3

    # Sort by hostname for deterministic checks
    hosts.sort(key=lambda h: h.hostname)

    assert hosts[0].hostname == "pvapp-prod"
    assert hosts[0].project == "pv-site"
    assert hosts[0].environment == "prod"
    assert hosts[0].roles == []  # no host_roles.yml

    assert hosts[1].hostname == "pvapp-v2-demo"
    assert hosts[1].project == "pv-site-v2"
    assert hosts[1].environment == "demo"
    assert hosts[1].roles == ["docker", "ssh"]

    assert hosts[2].hostname == "pvapp-v2-prod"
    assert hosts[2].project == "pv-site-v2"
    assert hosts[2].environment == "prod"
    assert hosts[2].roles == ["docker", "ssh", "passwd", "systemd"]


@pytest.mark.asyncio
async def test_collect_hosts_missing_directory(tmp_path):
    collector = HostcfgCollector(tmp_path / "nonexistent")
    hosts = await collector.collect_hosts()
    assert hosts == []


@pytest.mark.asyncio
async def test_collect_hosts_malformed_yaml(tmp_path):
    host_dir = tmp_path / "proj" / "env" / "host1"
    host_dir.mkdir(parents=True)
    (host_dir / "host_roles.yml").write_text("{{invalid yaml")

    collector = HostcfgCollector(tmp_path)
    hosts = await collector.collect_hosts()
    assert len(hosts) == 1
    assert hosts[0].roles == []  # graceful fallback


@pytest.mark.asyncio
async def test_collect_hosts_empty_roles_file(tmp_path):
    host_dir = tmp_path / "proj" / "env" / "host1"
    host_dir.mkdir(parents=True)
    (host_dir / "host_roles.yml").write_text("")

    collector = HostcfgCollector(tmp_path)
    hosts = await collector.collect_hosts()
    assert len(hosts) == 1
    assert hosts[0].roles == []


@pytest.mark.asyncio
async def test_collect_peers(mock_peers):
    collector = HostcfgCollector("/unused")
    peers = await collector.collect_peers(mock_peers)
    assert len(peers) == 3
    assert peers["pvapp-v2-prod"] == "10.10.100.1"
    assert peers["pvapp-v2-demo"] == "10.10.100.2"
    assert peers["pvapp-prod"] == "10.10.100.3"


@pytest.mark.asyncio
async def test_collect_peers_missing_file(tmp_path):
    collector = HostcfgCollector("/unused")
    peers = await collector.collect_peers(tmp_path / "nonexistent.yml")
    assert peers == {}


@pytest.mark.asyncio
async def test_collect_peers_dict_format(tmp_path):
    peers_file = tmp_path / "peers.yml"
    peers_data = {
        "peers": [
            {"name": "host-a", "ip": "10.0.0.1"},
            {"name": "host-b", "ip": "10.0.0.2"},
        ]
    }
    peers_file.write_text(yaml.dump(peers_data))

    collector = HostcfgCollector("/unused")
    peers = await collector.collect_peers(peers_file)
    assert peers == {"host-a": "10.0.0.1", "host-b": "10.0.0.2"}


@pytest.mark.asyncio
async def test_collect_peers_with_allowed_ips(tmp_path):
    peers_file = tmp_path / "peers.yml"
    peers_data = [
        {"name": "host-c", "allowed_ips": "10.0.0.3/32"},
    ]
    peers_file.write_text(yaml.dump(peers_data))

    collector = HostcfgCollector("/unused")
    peers = await collector.collect_peers(peers_file)
    assert peers["host-c"] == "10.0.0.3"


@pytest.mark.asyncio
async def test_skips_dotfiles(tmp_path):
    """Directories starting with . should be skipped."""
    (tmp_path / ".git").mkdir()
    (tmp_path / ".DS_Store").touch()
    host_dir = tmp_path / "proj" / "env" / "host1"
    host_dir.mkdir(parents=True)

    collector = HostcfgCollector(tmp_path)
    hosts = await collector.collect_hosts()
    assert len(hosts) == 1
    assert hosts[0].hostname == "host1"
