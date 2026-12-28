import main
from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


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


def test_platform_catalog_reports_configured_boundaries(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    body = main.platform_catalog()
    components = {item["id"]: item for item in body["components"]}
    assert components["database"]["status"] == "data_api_configured_probe_pending"
    assert components["identity"]["status"] == "project_configured_verification_pending"
    assert components["control_plane"]["status"] == "access_check_available_mutations_disabled"
    assert body["capabilities"]["control_plane_mutations"] is False


def test_platform_endpoint_reports_live_data_probe(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")

    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/service_catalog"
        assert headers["apikey"] == "sb_publishable_example"
        assert params == {"select": "id", "limit": "1"}
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/platform")
    assert response.status_code == 200
    body = response.json()
    assert body["dependencies"]["database"] == {"status": "connected", "ok": True}


def test_readiness_fails_closed_until_firebase_session_is_verified(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    monkeypatch.setattr(main, "IDENTITY_TOKEN_VERIFIED", False)

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["dependencies"]["database"]["status"] == "connected"
    assert body["dependencies"]["identity"]["status"] == "awaiting_valid_firebase_session"


def test_identity_endpoint_requires_bearer_token():
    response = client.get("/api/v1/identity/me")
    assert response.status_code == 401


def test_identity_endpoint_requires_configuration(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_PUBLISHABLE_KEY", raising=False)
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    response = client.get("/api/v1/identity/me", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 503


def test_identity_context_uses_supabase_rls(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    monkeypatch.setattr(main, "IDENTITY_TOKEN_VERIFIED", False)

    async def fake_get(path, *, headers, params=None):
        assert headers["Authorization"] == "Bearer test-token"
        if path.endswith("/profiles"):
            return FakeResponse(200, [{
                "firebase_uid": "firebase-user-123",
                "email": "member@example.test",
                "display_name": "Member",
                "avatar_url": None,
            }])
        assert path.endswith("/user_roles")
        return FakeResponse(200, [{"role": "platform_operator"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/identity/me", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    body = response.json()
    assert body["authenticated"] is True
    assert body["firebase_uid"] == "firebase-user-123"
    assert body["roles"] == ["platform_operator"]
    assert main.IDENTITY_TOKEN_VERIFIED is True


def test_control_plane_access_is_role_gated_and_read_only(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "customer"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/control-plane/access", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert response.json()["allowed"] is False
    assert response.json()["mutations_enabled"] is False


def test_control_plane_operator_role_is_recognized(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "platform_operator"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/control-plane/access", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert response.json()["allowed"] is True
    assert response.json()["mutations_enabled"] is False
