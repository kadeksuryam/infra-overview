import pytest

from app.config import AppConfig, CustomerConfig, ExternalServiceConfig, load_config
from app.models import DiscoveredServer, ExternalService
from app.reconciler import reconcile


@pytest.fixture
def config_with_services():
    return AppConfig(
        customers=[
            CustomerConfig(name="Test Co", slug="test-co", projects=["proj-a"]),
            CustomerConfig(name="Other", slug="other", projects=["proj-b"]),
        ],
        external_services=[
            ExternalServiceConfig(project="proj-a", platform="cloudflare", name="test.com", description="DNS", cost_monthly_eur=0),
            ExternalServiceConfig(project="proj-a", platform="sentry", name="test-sentry", description="Error tracking", url="https://sentry.io"),
            ExternalServiceConfig(project="proj-b", platform="mailgun", name="mg.other.com", description="Email", cost_monthly_eur=35),
            ExternalServiceConfig(project="unknown-proj", platform="github", name="repo", description="CI"),
        ],
        providers=[],
        static_hosts=[],
        infra_repo=None,
        connectors=__import__("app.config", fromlist=["ConnectorsConfig"]).ConnectorsConfig(),
    )


def test_external_services_mapped_to_projects(config_with_services):
    customers = reconcile(config_with_services, [], [], [], {}, [])

    # proj-a should have 2 services
    test_co = next(c for c in customers if c.slug == "test-co")
    proj_a = next(p for p in test_co.projects if p.name == "proj-a")
    assert len(proj_a.external_services) == 2
    assert proj_a.external_services[0].platform == "cloudflare"
    assert proj_a.external_services[0].name == "test.com"
    assert proj_a.external_services[1].platform == "sentry"

    # proj-b should have 1 service
    other = next(c for c in customers if c.slug == "other")
    proj_b = next(p for p in other.projects if p.name == "proj-b")
    assert len(proj_b.external_services) == 1
    assert proj_b.external_services[0].platform == "mailgun"
    assert proj_b.external_services[0].cost_monthly_eur == 35


def test_external_services_optional_fields(config_with_services):
    customers = reconcile(config_with_services, [], [], [], {}, [])
    test_co = next(c for c in customers if c.slug == "test-co")
    proj_a = next(p for p in test_co.projects if p.name == "proj-a")
    cf = proj_a.external_services[0]
    assert cf.url is None
    assert cf.cost_monthly_eur == 0
    sentry = proj_a.external_services[1]
    assert sentry.url == "https://sentry.io"
    assert sentry.cost_monthly_eur is None


def test_external_services_cost_in_totals(config_with_services):
    customers = reconcile(config_with_services, [], [], [], {}, [])
    other = next(c for c in customers if c.slug == "other")
    proj_b = next(p for p in other.projects if p.name == "proj-b")
    # proj-b has mailgun at 35/mo
    assert proj_b.total_cost_monthly_eur == 35
    assert other.total_cost_monthly_eur == 35


def test_unknown_project_warns_no_crash(config_with_services):
    """External service referencing unknown project should not crash."""
    customers = reconcile(config_with_services, [], [], [], {}, [])
    # Should have 2 customers, no crash
    assert len(customers) == 2


def test_load_external_services_from_yaml(tmp_config):
    config = load_config(tmp_config)
    assert len(config.external_services) == 2
    assert config.external_services[0].platform == "cloudflare"
    assert config.external_services[0].name == "test.com"
