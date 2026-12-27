from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


def test_liveness_is_healthy():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_versioned_health_has_service_identity():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["ok"] is True
    assert body["service"] == "1989shack-gaihp-api"
    assert body["version"] == "0.1.0"


def test_version_endpoint_is_explicit():
    response = client.get("/api/v1/version")
    assert response.status_code == 200
    assert response.json()["api_version"] == "0.1.0"


def test_readiness_fails_closed_without_database_contract(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["ready"] is False
