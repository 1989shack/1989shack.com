import main
from fastapi.testclient import TestClient


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def test_readiness_fails_closed_when_database_is_unavailable(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_example")
    monkeypatch.setenv("FIREBASE_PROJECT_ID", "shack-4649d")
    monkeypatch.setenv("FIREBASE_SUPABASE_TRUST_CONFIGURED", "true")

    async def unavailable_database(*args, **kwargs):
        return FakeResponse(503, {"error": "database unavailable"})

    monkeypatch.setattr(main, "supabase_get", unavailable_database)
    response = TestClient(main.app).get("/api/v1/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["dependencies"]["database"] == {
        "status": "unavailable",
        "ok": False,
    }
    assert body["dependencies"]["identity"]["ok"] is True
