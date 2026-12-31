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
    assert body["version"] == "0.3.0"


def test_version_endpoint_is_explicit():
    response = client.get("/api/v1/version")
    assert response.status_code == 200
    assert response.json()["api_version"] == "0.3.0"


def test_public_platform_catalog_reports_incomplete_dependencies(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("FIREBASE_PROJECT_ID", raising=False)
    response = client.get("/api/v1/platform")
    assert response.status_code == 200
    body = response.json()
    assert body["platform"] == "GAIHP"
    components = {item["id"]: item for item in body["components"]}
    assert components["database"]["status"] == "not_configured"
    assert components["identity"]["status"] == "not_configured"
    assert components["control_plane"]["status"] == "disabled_pending_identity_and_rbac"
    assert body["capabilities"]["authenticated_control_plane"] is False


def test_service_catalog_is_machine_readable():
    response = client.get("/api/v1/services")
    assert response.status_code == 200
    assert {item["id"] for item in response.json()["services"]} >= {
        "origin_api", "public_web", "database", "identity", "control_plane"
    }


def test_readiness_fails_closed_without_database_and_identity(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["dependencies"]["database"]["status"] == "not_configured"
    assert body["dependencies"]["identity"]["status"] == "not_implemented"


def test_readiness_runs_a_bounded_read_only_database_probe(monkeypatch):
    import main

    class FakeConnection:
        async def fetchval(self, query):
            assert query == "SELECT 1"
            return 1

        async def close(self):
            return None

    async def fake_connect(**kwargs):
        assert kwargs["timeout"] == 2.0
        assert kwargs["command_timeout"] == 2.0
        assert kwargs["ssl"] == "require"
        return FakeConnection()

    monkeypatch.setenv("DATABASE_URL", "postgresql://example.invalid/test")
    monkeypatch.setattr(main.asyncpg, "connect", fake_connect)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["dependencies"]["database"] == {"status": "connected", "ok": True}
    assert body["dependencies"]["identity"]["status"] == "not_implemented"
    assert "example.invalid" not in response.text


def _configure_google_pay(monkeypatch):
    monkeypatch.setenv("GOOGLE_PAY_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql://test.invalid/db")
    monkeypatch.setenv("GOOGLE_PAY_MERCHANT_ID", "test-merchant")
    monkeypatch.setenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8", "test-private-key")
    monkeypatch.setenv("GOOGLE_PAY_NOTIFICATION_BASE_URL", "https://staging.example.com/token/notification")


def test_google_pay_notification_returns_matching_success_ack(monkeypatch):
    import google_pay_tlm

    _configure_google_pay(monkeypatch)

    async def fake_decrypt(_raw):
        return {
            "messageId": "msg-123",
            "targetNotificationUrl": "https://staging.example.com/token/notification/token-123",
            "timestamp": "2025-03-28T07:53:12.39Z",
            "apiVersion": 1,
            "apiVersionMinor": 0,
            "merchantTokenId": "token-123",
            "cardUpdateInfo": {"tokenState": "DISABLED"},
        }

    async def fake_persist(**kwargs):
        assert kwargs["message_id"] == "msg-123"
        assert kwargs["merchant_token_id"] == "token-123"
        assert kwargs["token_state"] == "DISABLED"
        return "SUCCESS"

    monkeypatch.setattr(google_pay_tlm, "decrypt_google_pay_payload", fake_decrypt)
    monkeypatch.setattr(google_pay_tlm, "persist_token_notification", fake_persist)
    response = client.post(
        "/token/notification/token-123",
        json={"protocolVersion": "ECv2", "signature": "test", "signedMessage": "test"},
    )
    assert response.status_code == 200
    assert response.json() == {"requestMessageId": "msg-123", "status": "SUCCESS"}


def test_google_pay_notification_rejects_wrong_target(monkeypatch):
    import google_pay_tlm

    _configure_google_pay(monkeypatch)

    async def fake_decrypt(_raw):
        return {
            "messageId": "msg-123",
            "targetNotificationUrl": "https://attacker.example/token/notification/token-123",
            "timestamp": "2025-03-28T07:53:12.39Z",
            "apiVersion": 1,
            "apiVersionMinor": 0,
            "merchantTokenId": "token-123",
            "cardUpdateInfo": {"tokenState": "DISABLED"},
        }

    monkeypatch.setattr(google_pay_tlm, "decrypt_google_pay_payload", fake_decrypt)
    response = client.post(
        "/token/notification/token-123",
        json={"protocolVersion": "ECv2", "signature": "test", "signedMessage": "test"},
    )
    assert response.status_code == 401


def test_google_pay_notification_fails_closed_when_disabled(monkeypatch):
    monkeypatch.delenv("GOOGLE_PAY_ENABLED", raising=False)
    response = client.post(
        "/token/notification/token-123",
        json={"protocolVersion": "ECv2", "signature": "test", "signedMessage": "test"},
    )
    assert response.status_code == 503
