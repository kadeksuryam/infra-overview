"""CORS middleware tests — verifies the same env-var contract as the
legacy FastAPI CORSMiddleware: empty CORS_ORIGINS = no headers, configured
list = headers added when Origin matches, preflight short-circuits."""
import pytest

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def auth_password(monkeypatch):
    monkeypatch.setenv("OVERVIEW_AUTH_PASSWORD", "test-pw")
    yield


def test_no_cors_headers_when_disabled(client, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "")
    resp = client.get("/api/v1/health", HTTP_ORIGIN="https://app.example.com")
    assert "Access-Control-Allow-Origin" not in resp


def test_cors_headers_added_for_allowed_origin(client, monkeypatch):
    monkeypatch.setenv(
        "CORS_ORIGINS", "https://app.example.com,https://other.example.com"
    )
    resp = client.get("/api/v1/health", HTTP_ORIGIN="https://app.example.com")
    assert resp["Access-Control-Allow-Origin"] == "https://app.example.com"
    assert resp["Access-Control-Allow-Credentials"] == "true"
    assert "Origin" in resp["Vary"]


def test_cors_headers_skipped_for_disallowed_origin(client, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    resp = client.get("/api/v1/health", HTTP_ORIGIN="https://evil.example.com")
    assert "Access-Control-Allow-Origin" not in resp


def test_preflight_short_circuits(client, monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com")
    resp = client.options(
        "/api/v1/customers",
        HTTP_ORIGIN="https://app.example.com",
        HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        HTTP_ACCESS_CONTROL_REQUEST_HEADERS="Content-Type, X-CSRFToken",
    )
    assert resp.status_code == 200
    assert resp["Access-Control-Allow-Origin"] == "https://app.example.com"
    assert "POST" in resp["Access-Control-Allow-Methods"]
    assert resp["Access-Control-Allow-Credentials"] == "true"
    assert "Content-Type" in resp["Access-Control-Allow-Headers"]
