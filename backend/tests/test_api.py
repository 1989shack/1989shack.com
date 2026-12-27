from unittest.mock import MagicMock

import psycopg
from fastapi.testclient import TestClient

import main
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
    assert response.json() == {
        "ready": False,
        "service": "1989shack-gaihp-api",
        "reason": "database_not_configured",
    }


def test_readiness_executes_bounded_read_only_query(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/test")
    connection = MagicMock()
    connection.execute.return_value.fetchone.return_value = (1,)
    connect = MagicMock()
    connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr(main.psycopg, "connect", connect)

    response = client.get("/api/v1/ready")

    assert response.status_code == 200
    assert response.json() == {"ready": True, "service": "1989shack-gaihp-api"}
    connect.assert_called_once_with(
        "postgresql://test.invalid/test",
        connect_timeout=main.DATABASE_CONNECT_TIMEOUT_SECONDS,
        options=(
            "-c default_transaction_read_only=on "
            f"-c statement_timeout={main.DATABASE_STATEMENT_TIMEOUT_MS}"
        ),
    )
    connection.execute.assert_called_once_with("SELECT 1")


def test_readiness_hides_database_connection_details(monkeypatch):
    secret_url = "postgresql://user:super-secret@db.example.invalid/app"
    monkeypatch.setenv("DATABASE_URL", secret_url)

    def fail_connect(*args, **kwargs):
        raise psycopg.OperationalError(f"could not connect to {secret_url}")

    monkeypatch.setattr(main.psycopg, "connect", fail_connect)

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json()["reason"] == "database_unavailable"
    assert secret_url not in response.text
    assert "super-secret" not in response.text


def test_readiness_hides_query_failure_details(monkeypatch, caplog):
    secret_url = "postgresql://user:super-secret@db.example.invalid/app"
    monkeypatch.setenv("DATABASE_URL", secret_url)
    connection = MagicMock()
    connection.execute.side_effect = psycopg.OperationalError(
        f"query failed for {secret_url}"
    )
    connect = MagicMock()
    connect.return_value.__enter__.return_value = connection
    monkeypatch.setattr(main.psycopg, "connect", connect)

    response = client.get("/api/v1/ready")

    assert response.status_code == 503
    assert response.json()["reason"] == "database_unavailable"
    assert secret_url not in response.text
    assert "super-secret" not in response.text
    assert secret_url not in caplog.text
    assert "super-secret" not in caplog.text
