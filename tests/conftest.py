import pytest


@pytest.fixture
def tmp_config(tmp_path):
    """Create a minimal config.yaml for testing."""
    config_content = """
customers:
  - name: Test Company
    slug: test-co
    projects: [test-project]
  - name: Another Co
    slug: another
    projects: [another-proj]

external_services:
  - project: test-project
    platform: cloudflare
    name: test.com
    description: DNS
    cost_monthly_eur: 0
  - project: test-project
    platform: sentry
    name: test-sentry
    description: Error tracking
    url: https://sentry.io/test

providers:
  - type: hetzner_cloud
    name: test-project
    token_env: TEST_HETZNER_TOKEN
  - type: hetzner_robot
    name: test-robot
    username_env: TEST_ROBOT_USER
    password_env: TEST_ROBOT_PASS

static_hosts:
  - hostname: static-host-1
    project: test-project
    environment: prod
    provider: proxmox
    ip: "10.0.0.10"

infra_repo:
  url: git@example.com:test/infra.git
  branch: main
  hostcfg_path: hostcfg
  peers_path: hostcfg/wg-hub/peers.yml

connectors:
  prometheus:
    enabled: true
    url: http://localhost:9090
    timeout_seconds: 5
  node_metrics:
    enabled: true
    node_exporter_port: 9100
    cadvisor_port: 8080
    timeout_seconds: 3
    skip_hosts:
      - skip-me
  uptime_kuma:
    enabled: true
    url_env: TEST_UPTIME_URL
    api_key_env: TEST_UPTIME_KEY
  healthchecks:
    enabled: true
    timeout_seconds: 3
    endpoints:
      - hostname: test-server
        url: http://10.0.0.1/health
        expected_status: 200

poll_interval_seconds: 60
database_path: {db_path}
"""
    config_file = tmp_path / "config.yaml"
    db_path = tmp_path / "test.db"
    config_file.write_text(config_content.format(db_path=db_path))
    return config_file
