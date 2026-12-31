from fastapi.testclient import TestClient

import google_pay_tlm as tlm
from main import app

client = TestClient(app)


def configure(monkeypatch):
    monkeypatch.setenv("GOOGLE_PAY_ENABLED", "true")
    monkeypatch.setenv("DATABASE_URL", "postgresql://staging.invalid/test")
    monkeypatch.setenv("GOOGLE_PAY_MERCHANT_ID", "merchant-test")
    monkeypatch.setenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8", "test-key-not-real")
    monkeypatch.setenv("GOOGLE_PAY_ENVIRONMENT", "TEST")
    monkeypatch.setenv(
        "GOOGLE_PAY_NOTIFICATION_BASE_URL",
        "https://merchant.example/token/notification",
    )


def encrypted_envelope():
    return {
        "protocolVersion": "ECv2",
        "signature": "placeholder",
        "intermediateSigningKey": {"signedKey": "{}", "signatures": ["placeholder"]},
        "signedMessage": "{}",
    }


def decrypted_message():
    return {
        "messageId": "message-123",
        "targetNotificationUrl": (
            "https://one989shack-gaihp-origin-core-staging.onrender.com/"
            "token/notification/token-123"
        ),
        "timestamp": "2025-03-28T07:53:12.39Z",
        "apiVersion": 1,
        "apiVersionMinor": 0,
        "merchantTokenId": "token-123",
        "cardUpdateInfo": {"tokenState": "DISABLED"},
    }


def test_receiver_fails_closed_when_not_configured(monkeypatch):
    for key in (
        "GOOGLE_PAY_ENABLED",
        "DATABASE_URL",
        "GOOGLE_PAY_MERCHANT_ID",
        "GOOGLE_PAY_PRIVATE_KEY_PKCS8",
        "GOOGLE_PAY_NOTIFICATION_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    response = client.post("/token/notification/token-123", json=encrypted_envelope())
    assert response.status_code == 503


def test_receiver_returns_google_success_acknowledgment(monkeypatch):
    configure(monkeypatch)

    async def fake_decrypt(raw):
        import json
        assert json.loads(raw)["protocolVersion"] == "ECv2"
        return decrypted_message()

    async def fake_persist(**kwargs):
        assert kwargs["merchant_id"] == "merchant-test"
        assert kwargs["message_id"] == "message-123"
        assert kwargs["merchant_token_id"] == "token-123"
        assert kwargs["token_state"] == "DISABLED"
        assert len(kwargs["payload_sha256"]) == 64
        return "SUCCESS"

    monkeypatch.setattr(tlm, "decrypt_google_pay_payload", fake_decrypt)
    monkeypatch.setattr(tlm, "persist_token_notification", fake_persist)
    response = client.post("/token/notification/token-123", json=encrypted_envelope())
    assert response.status_code == 200
    assert response.json() == {
        "requestMessageId": "message-123",
        "status": "SUCCESS",
    }


def test_receiver_rejects_target_url_mismatch(monkeypatch):
    configure(monkeypatch)
    message = decrypted_message()
    message["targetNotificationUrl"] = "https://attacker.invalid/token/notification/token-123"

    async def fake_decrypt(raw):
        return message

    async def unexpected_persist(**kwargs):
        raise AssertionError("Persistence must not run for an invalid target URL")

    monkeypatch.setattr(tlm, "decrypt_google_pay_payload", fake_decrypt)
    monkeypatch.setattr(tlm, "persist_token_notification", unexpected_persist)
    response = client.post("/token/notification/token-123", json=encrypted_envelope())
    assert response.status_code == 401


def test_receiver_rejects_path_token_mismatch(monkeypatch):
    configure(monkeypatch)

    async def fake_decrypt(raw):
        return decrypted_message()

    monkeypatch.setattr(tlm, "decrypt_google_pay_payload", fake_decrypt)
    response = client.post("/token/notification/other-token", json=encrypted_envelope())
    assert response.status_code == 400


def test_receiver_requires_json_content_type(monkeypatch):
    configure(monkeypatch)
    response = client.post(
        "/token/notification/token-123",
        content=b"{}",
        headers={"content-type": "text/plain"},
    )
    assert response.status_code == 415


def test_receiver_rejects_non_ecv2_envelope(monkeypatch):
    configure(monkeypatch)
    payload = encrypted_envelope()
    payload["protocolVersion"] = "ECv1"
    response = client.post("/token/notification/token-123", json=payload)
    assert response.status_code == 400


def test_receiver_rejects_oversized_body(monkeypatch):
    configure(monkeypatch)
    response = client.post(
        "/token/notification/token-123",
        content=b" " * (tlm.MAX_BODY_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


def test_active_fpan_suffix_is_normalized_to_active(monkeypatch):
    configure(monkeypatch)
    message = decrypted_message()
    message["cardUpdateInfo"] = {"fpanSuffix": "1234"}
    captured = {}

    async def fake_decrypt(raw):
        return message

    async def fake_persist(**kwargs):
        captured.update(kwargs)
        return "SUCCESS"

    monkeypatch.setattr(tlm, "decrypt_google_pay_payload", fake_decrypt)
    monkeypatch.setattr(tlm, "persist_token_notification", fake_persist)
    response = client.post("/token/notification/token-123", json=encrypted_envelope())
    assert response.status_code == 200
    assert captured["token_state"] == "ACTIVE"
