import base64
import hashlib
import json
import time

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


async def _ready_google_pay_probe():
    return {"status": "disabled", "ok": True}


def firebase_token(uid="firebase-user-123", project_id="shack-4649d"):
    claims = {
        "sub": uid,
        "iss": f"https://securetoken.google.com/{project_id}",
        "aud": project_id,
        "exp": int(time.time()) + 3600,
    }
    segment = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"header.{segment}.signature"


def config(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    fingerprint = hashlib.sha256(b"shack-4649d\nhttps://example.supabase.co").hexdigest()
    monkeypatch.setenv("FIREBASE_SUPABASE_TRUST_CONFIGURED_FINGERPRINT", fingerprint)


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
    assert body["version"] == "0.4.1"


def test_platform_catalog_reports_capability_boundaries(monkeypatch):
    config(monkeypatch)
    body = main.platform_catalog()
    components = {item["id"]: item for item in body["components"]}
    assert components["identity"]["status"] == "operator_confirmed_for_current_configuration"
    assert components["business_operations"]["status"] == "rls_guarded_api_available"
    assert components["orchestration"]["status"] == "monitoring_and_lifecycle_setup_pending"
    assert body["capabilities"]["control_plane_mutations"] is False
    assert body["capabilities"]["service_orchestration"] is False


def test_platform_endpoint_reports_live_data_probe(monkeypatch):
    config(monkeypatch)

    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/service_catalog"
        assert headers["apikey"] == "sb_publishable_example"
        assert params == {"select": "id", "limit": "1"}
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/platform")
    assert response.status_code == 200
    assert response.json()["dependencies"]["database"] == {"status": "connected", "ok": True}


def test_readiness_does_not_depend_on_a_user_login_session(monkeypatch):
    config(monkeypatch)

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "google_pay_decryptor_probe", _ready_google_pay_probe)
    response = client.get("/api/v1/ready")
    assert response.status_code == 200
    body = response.json()
    assert body["ready"] is True
    assert body["dependencies"]["database"]["status"] == "connected"
    assert body["dependencies"]["identity"]["status"] == "operator_confirmed_for_current_configuration"
    assert body["dependencies"]["identity"]["trust_confirmation"] == "operator_acknowledgement_not_live_token_proof"
    assert body["dependencies"]["identity"]["token_validation"] == "per_request_by_supabase"
    assert body["dependencies"]["identity"]["end_to_end_token_acceptance"] == "not_verified_by_readiness"


def test_readiness_stays_blocked_until_firebase_trust_is_configured(monkeypatch):
    config(monkeypatch)
    monkeypatch.delenv("FIREBASE_SUPABASE_TRUST_CONFIGURED_FINGERPRINT", raising=False)

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "google_pay_decryptor_probe", _ready_google_pay_probe)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    body = response.json()
    assert body["dependencies"]["database"]["status"] == "connected"
    assert body["dependencies"]["identity"]["status"] == "trust_configuration_pending"


def test_readiness_rejects_stale_confirmation_when_identity_configuration_changes(monkeypatch):
    config(monkeypatch)
    monkeypatch.setenv("SUPABASE_URL", "https://different-project.supabase.co")

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "google_pay_decryptor_probe", _ready_google_pay_probe)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"]["identity"]["status"] == "trust_configuration_pending"


def test_identity_endpoint_requires_bearer_token():
    assert client.get("/api/v1/identity/me").status_code == 401


def test_identity_context_forwards_token_to_supabase_without_readiness_flag(monkeypatch):
    config(monkeypatch)
    monkeypatch.delenv("FIREBASE_SUPABASE_TRUST_CONFIGURED_FINGERPRINT", raising=False)
    token = firebase_token()

    async def fake_get(path, *, headers, params=None):
        assert headers["Authorization"] == f"Bearer {token}"
        if path.endswith("/profiles"):
            return FakeResponse(200, [{"firebase_uid": "firebase-user-123", "email": "member@example.test", "display_name": "Member", "avatar_url": None}])
        return FakeResponse(200, [{"role": "platform_operator"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/identity/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["firebase_uid"] == "firebase-user-123"
    assert response.json()["roles"] == ["platform_operator"]


def test_identity_context_rejects_supabase_authentication_denial(monkeypatch):
    config(monkeypatch)

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(401, {"message": "invalid JWT"})

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get(
        "/api/v1/identity/me",
        headers={"Authorization": f"Bearer {firebase_token()}"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Firebase session was not accepted by Supabase."


def test_control_plane_access_is_role_gated_and_read_only(monkeypatch):
    config(monkeypatch)

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "customer"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/control-plane/access", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert response.json()["allowed"] is False
    assert response.json()["mutations_enabled"] is False


def test_project_creation_is_uid_scoped_and_rls_enforced(monkeypatch):
    config(monkeypatch)
    captured = {}

    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, params=params, payload=payload)
        return FakeResponse(201, [{"id": "project-1", "name": "Demo", "status": "planning"}])

    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {firebase_token()}"},
        json={"name": "Demo", "description": "A caller-owned project"},
    )
    assert response.status_code == 201
    assert captured["payload"]["owner_firebase_uid"] == "firebase-user-123"
    assert captured["headers"]["Authorization"].startswith("Bearer ")
    assert captured["headers"]["apikey"] == "sb_publishable_example"


def test_project_creation_rejects_invalid_firebase_claims(monkeypatch):
    config(monkeypatch)
    token = firebase_token(project_id="wrong-project")
    response = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Demo"},
    )
    assert response.status_code == 401


def test_support_ticket_creation_uses_fixed_safe_defaults(monkeypatch):
    config(monkeypatch)
    captured = {}

    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, payload=payload)
        return FakeResponse(201, [{"id": "ticket-1", "status": "open", "priority": "normal"}])

    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/support/tickets",
        headers={"Authorization": f"Bearer {firebase_token('customer-42')}"},
        json={"subject": "Need help", "initial_message": "Please help me with my account."},
    )
    assert response.status_code == 201
    assert captured["path"] == "/rest/v1/support_tickets"
    assert captured["payload"]["customer_firebase_uid"] == "customer-42"
    assert captured["payload"]["status"] == "open"
    assert captured["payload"]["priority"] == "normal"
    assert captured["payload"]["assigned_to_firebase_uid"] is None


def test_rls_denial_is_not_bypassed(monkeypatch):
    config(monkeypatch)

    async def fake_post(path, *, headers, params=None, payload):
        return FakeResponse(403, {"message": "row level security denied"})

    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/projects",
        headers={"Authorization": f"Bearer {firebase_token()}"},
        json={"name": "Demo"},
    )
    assert response.status_code == 403
