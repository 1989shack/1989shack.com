import base64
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
    assert body["version"] == "0.4.0"


def test_platform_catalog_reports_capability_boundaries(monkeypatch):
    config(monkeypatch)
    body = main.platform_catalog()
    components = {item["id"]: item for item in body["components"]}
    assert components["identity"]["status"] == "project_configured_verification_pending"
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


def test_readiness_fails_closed_until_firebase_session_is_verified(monkeypatch):
    config(monkeypatch)
    monkeypatch.setattr(main, "IDENTITY_TOKEN_VERIFIED", False)

    async def fake_get(path, *, headers, params=None):
        return FakeResponse(200, [])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/ready")
    assert response.status_code == 503
    assert response.json()["dependencies"]["identity"]["status"] == "awaiting_valid_firebase_session"


def test_identity_endpoint_requires_bearer_token():
    assert client.get("/api/v1/identity/me").status_code == 401


def test_identity_context_uses_supabase_rls(monkeypatch):
    config(monkeypatch)
    monkeypatch.setattr(main, "IDENTITY_TOKEN_VERIFIED", False)

    async def fake_get(path, *, headers, params=None):
        assert headers["Authorization"] == "Bearer test-token"
        if path.endswith("/profiles"):
            return FakeResponse(200, [{"firebase_uid": "firebase-user-123", "email": "member@example.test", "display_name": "Member", "avatar_url": None}])
        return FakeResponse(200, [{"role": "platform_operator"}])

    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/identity/me", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert response.json()["firebase_uid"] == "firebase-user-123"
    assert response.json()["roles"] == ["platform_operator"]
    assert main.IDENTITY_TOKEN_VERIFIED is True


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


def test_control_plane_overview_requires_operator_role(monkeypatch):
    config(monkeypatch)
    monkeypatch.setenv("GAIHP_CONTROL_PLANE_READ_ENABLED", "true")

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "customer"}])

    async def unexpected_post(*args, **kwargs):
        raise AssertionError("control-plane RPC must not be called for a customer")

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "supabase_post", unexpected_post)
    response = client.get("/api/v1/control-plane/overview", headers={"Authorization": f"Bearer {firebase_token()}"})
    assert response.status_code == 403


def test_control_plane_overview_uses_operator_snapshot_rpc(monkeypatch):
    config(monkeypatch)
    monkeypatch.setenv("GAIHP_CONTROL_PLANE_READ_ENABLED", "true")
    captured = {}

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "platform_operator"}])

    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, payload=payload)
        return FakeResponse(200, {"service_instances": [], "deployments": [], "resources": [], "domains": [], "audit_events": []})

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.get("/api/v1/control-plane/overview", headers={"Authorization": f"Bearer {firebase_token()}"})
    assert response.status_code == 200
    assert captured["path"] == "/rest/v1/rpc/gaihp_control_plane_snapshot"
    assert captured["payload"] == {}
    assert captured["headers"]["apikey"] == "sb_publishable_example"
    assert response.json()["service_instances"] == []


def test_control_plane_deployment_request_requires_operator_role(monkeypatch):
    config(monkeypatch)
    monkeypatch.setenv("GAIHP_CONTROL_PLANE_QUEUE_ENABLED", "true")

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "customer"}])

    async def unexpected_post(*args, **kwargs):
        raise AssertionError("deployment RPC must not be called for a customer")

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "supabase_post", unexpected_post)
    response = client.post(
        "/api/v1/control-plane/deployment-requests",
        headers={"Authorization": f"Bearer {firebase_token()}"},
        json={"service_slug": "builderhub-v12-staging", "environment": "staging", "idempotency_key": "request-key-20261230"},
    )
    assert response.status_code == 403


def test_control_plane_deployment_request_is_staging_only():
    response = client.post(
        "/api/v1/control-plane/deployment-requests",
        headers={"Authorization": f"Bearer {firebase_token()}"},
        json={"service_slug": "gaihp-api-production", "environment": "production", "idempotency_key": "request-key-20261230"},
    )
    assert response.status_code == 422


def test_control_plane_deployment_request_queues_with_idempotency(monkeypatch):
    config(monkeypatch)
    monkeypatch.setenv("GAIHP_CONTROL_PLANE_QUEUE_ENABLED", "true")
    captured = {}

    async def fake_get(path, *, headers, params=None):
        if path.endswith("/profiles"):
            return FakeResponse(200, [])
        return FakeResponse(200, [{"role": "admin"}])

    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, payload=payload)
        return FakeResponse(200, {"deployment_id": "deployment-1", "status": "queued", "dispatch_state": "queued_for_worker"})

    monkeypatch.setattr(main, "supabase_get", fake_get)
    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/control-plane/deployment-requests",
        headers={"Authorization": f"Bearer {firebase_token()}"},
        json={
            "service_slug": "builderhub-v12-staging",
            "environment": "staging",
            "version": "1.2.0",
            "source": "github",
            "commit_sha": "abcdef1234567",
            "commit_message": "Stage BuilderHub V1.2",
            "idempotency_key": "request-key-20261230",
        },
    )
    assert response.status_code == 202
    assert captured["path"] == "/rest/v1/rpc/gaihp_request_deployment"
    assert captured["payload"]["p_service_slug"] == "builderhub-v12-staging"
    assert captured["payload"]["p_environment"] == "staging"
    assert captured["payload"]["p_idempotency_key"] == "request-key-20261230"
    assert response.json()["dispatch_state"] == "queued_for_worker"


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
