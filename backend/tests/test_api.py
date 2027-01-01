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


def marketplace_firebase_token(uid="builderhub-user-1", project_id="shack-4649d"):
    import base64
    import json
    import time
    claims = {
        "sub": uid,
        "iss": f"https://securetoken.google.com/{project_id}",
        "aud": project_id,
        "exp": int(time.time()) + 3600,
    }
    segment = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return f"header.{segment}.signature"


def marketplace_config(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")


def test_public_marketplace_projects_are_read_only_and_published_only(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_projects"
        assert headers["apikey"] == "sb_publishable_example"
        assert "Authorization" not in headers
        assert params["status"] == "eq.published"
        return FakeResponse(200, [{"id": "p-1", "title": "Community Hall", "status": "published"}])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/projects")
    assert response.status_code == 200
    assert response.json()[0]["id"] == "p-1"


def test_public_marketplace_project_detail_never_exposes_owner_firebase_uid(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_projects"
        assert "owner_firebase_uid" not in params["select"]
        return FakeResponse(200, [{
            "id": "p-1",
            "title": "Community Hall",
            "owner_firebase_uid": "private-firebase-uid",
            "status": "published",
        }])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/projects/p-1")
    assert response.status_code == 200
    assert "owner_firebase_uid" not in response.json()
    assert response.json()["id"] == "p-1"


def test_public_marketplace_builder_detail_never_exposes_firebase_uid(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_profiles"
        assert "firebase_uid" not in params["select"]
        return FakeResponse(200, [{
            "id": "profile-77",
            "display_name": "Builder 77",
            "firebase_uid": "private-firebase-uid",
        }])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/builders/profile-77")
    assert response.status_code == 200
    assert "firebase_uid" not in response.json()
    assert response.json()["id"] == "profile-77"


def test_marketplace_project_creation_is_bound_to_verified_firebase_uid(monkeypatch):
    marketplace_config(monkeypatch)
    token = marketplace_firebase_token()
    monkeypatch.setattr(main, "user_context_from_token", lambda authorization: None)
    async def fake_context(authorization):
        assert authorization == f"Bearer {token}"
        return {"authenticated": True, "roles": []}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    captured = {}
    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, params=params, payload=payload)
        return FakeResponse(201, [{"id": "p-2", "title": "House Build", "status": "published"}])
    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/marketplace/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Residential House Build",
            "category": "Construction",
            "project_type": "Residential",
            "description": "A detailed project description long enough for validation.",
            "location": "Monrovia, Liberia",
            "budget": 15000,
            "currency": "USD",
            "duration": "4 months",
            "required_skills": ["Masonry", "Carpentry"],
        },
    )
    assert response.status_code == 201
    assert captured["payload"]["owner_firebase_uid"] == "builderhub-user-1"
    assert "status" not in captured["payload"]  # database default owns initial publication state
    assert captured["headers"]["Authorization"] == f"Bearer {token}"


def test_marketplace_project_creation_rejects_invalid_firebase_project(monkeypatch):
    marketplace_config(monkeypatch)
    token = marketplace_firebase_token(project_id="wrong-project")
    async def fake_context(authorization):
        return {"authenticated": True, "roles": []}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    response = client.post(
        "/api/v1/marketplace/projects",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "title": "Residential House Build",
            "category": "Construction",
            "project_type": "Residential",
            "description": "A detailed project description long enough for validation.",
            "location": "Monrovia, Liberia",
            "budget": 15000,
            "duration": "4 months",
        },
    )
    assert response.status_code == 401


def test_marketplace_profile_upsert_is_owner_scoped(monkeypatch):
    marketplace_config(monkeypatch)
    token = marketplace_firebase_token("builder-77")
    async def fake_context(authorization):
        return {"authenticated": True, "roles": []}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    captured = {}
    async def fake_post(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, params=params, payload=payload)
        return FakeResponse(201, [{"firebase_uid": "builder-77", "display_name": "Builder 77"}])
    monkeypatch.setattr(main, "supabase_post", fake_post)
    response = client.post(
        "/api/v1/marketplace/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"account_type": "builder", "display_name": "Builder 77", "location": "Monrovia", "skills": ["Masonry"]},
    )
    assert response.status_code == 200
    assert captured["payload"]["firebase_uid"] == "builder-77"
    assert captured["params"]["on_conflict"] == "firebase_uid"
    assert captured["headers"]["Prefer"].startswith("resolution=merge-duplicates")


def test_marketplace_builder_directory_is_public_and_filtered(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_profiles"
        assert params["account_type"] == "eq.builder"
        assert params["is_public"] == "eq.true"
        return FakeResponse(200, [{"id": "profile-77", "display_name": "Builder 77"}])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/builders")
    assert response.status_code == 200
    assert response.json()[0]["id"] == "profile-77"


def test_marketplace_moderation_requires_staff_role(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_context(authorization):
        return {"authenticated": True, "roles": ["customer"]}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    response = client.patch(
        "/api/v1/marketplace/projects/p-1/status?status=removed",
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 403


def test_marketplace_moderation_uses_rls_and_staff_role(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_context(authorization):
        return {"authenticated": True, "roles": ["platform_operator"]}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    captured = {}
    async def fake_patch(path, *, headers, params=None, payload):
        captured.update(path=path, headers=headers, params=params, payload=payload)
        return FakeResponse(200, [{"id": "p-1", "status": "removed"}])
    monkeypatch.setattr(main, "supabase_patch", fake_patch)
    response = client.patch(
        "/api/v1/marketplace/projects/p-1/status?status=removed",
        headers={"Authorization": "Bearer test-token"},
    )
    assert response.status_code == 200
    assert captured["payload"] == {"status": "removed"}
    assert captured["headers"]["Authorization"] == "Bearer test-token"


def test_marketplace_profile_read_is_owner_scoped(monkeypatch):
    marketplace_config(monkeypatch)
    token = marketplace_firebase_token("builder-88")
    async def fake_context(authorization):
        return {"authenticated": True, "roles": []}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_profiles"
        assert headers["Authorization"] == f"Bearer {token}"
        assert params["firebase_uid"] == "eq.builder-88"
        assert "firebase_uid" not in params["select"]
        return FakeResponse(200, [{"id": "profile-88", "display_name": "Builder 88"}])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/me/profile", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json()["id"] == "profile-88"


def test_marketplace_reports_missing_schema_as_staging_setup(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_get(path, *, headers, params=None):
        return FakeResponse(404, {"message": "relation not found"})
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/projects")
    assert response.status_code == 503
    assert "schema is not installed" in response.json()["detail"]


def test_marketplace_admin_queue_rejects_non_admin(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_context(authorization):
        return {"authenticated": True, "roles": ["support"]}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    response = client.get("/api/v1/marketplace/admin/projects", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 403


def test_marketplace_admin_queue_returns_all_statuses_to_platform_operator(monkeypatch):
    marketplace_config(monkeypatch)
    async def fake_context(authorization):
        return {"authenticated": True, "roles": ["platform_operator"]}
    monkeypatch.setattr(main, "user_context_from_token", fake_context)
    async def fake_get(path, *, headers, params=None):
        assert path == "/rest/v1/builderhub_projects"
        assert headers["Authorization"] == "Bearer test-token"
        assert "status" not in params
        return FakeResponse(200, [{"id": "p-3", "status": "closed"}])
    monkeypatch.setattr(main, "supabase_get", fake_get)
    response = client.get("/api/v1/marketplace/admin/projects", headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200
    assert response.json()[0]["status"] == "closed"
