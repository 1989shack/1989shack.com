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
    assert body["version"] == "0.4.0"


def test_version_endpoint_is_explicit():
    response = client.get("/api/v1/version")
    assert response.status_code == 200
    assert response.json()["api_version"] == "0.4.0"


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
    assert captured["payload"]["status"] == "published"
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
