import json

from fastapi.testclient import TestClient

import google_pay_lifecycle as lifecycle
from main import app

client = TestClient(app)


def _configure(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://staging.invalid/test")
    monkeypatch.setenv("GOOGLE_PAY_MERCHANT_ID", "merchant-test")
    monkeypatch.setenv("GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64", "test-key-not-real")
    monkeypatch.setenv(
        "GOOGLE_PAY_NOTIFICATION_URL_TEMPLATE",
        "https://api.example.test/token/notification/{merchantTokenId}",
    )
    monkeypatch.setenv("GOOGLE_PAY_ECV2_ENV", "TEST")


def _decrypted():
    return {
        "messageId": "message-123",
        "targetNotificationUrl": "https://api.example.test/token/notification/token-123",
        "timestamp": "2025-03-28T07:53:12.39Z",
        "apiVersion": 1,
        "apiVersionMinor": 0,
        "merchantTokenId": "token-123",
        "cardUpdateInfo": {"tokenState": "DISABLED"},
    }


def _encrypted():
    return {
        "protocolVersion": "ECv2",
        "signature": "not-a-real-signature",
        "intermediateSigningKey": {"signedKey": "{}", "signatures": ["placeholder"]},
        "signedMessage": "{}",
    }


def test_webhook_fails_closed_when_configuration_is_missing(monkeypatch):
    for name in (
        "DATABASE_URL",
        "GOOGLE_PAY_MERCHANT_ID",
        "GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64",
        "GOOGLE_PAY_NOTIFICATION_URL_TEMPLATE",
    ):
        monkeypatch.delenv(name, raising=False)
    response = client.post("/token/notification/token-123", json=_encrypted())
    assert response.status_code == 503


def test_webhook_returns_google_acknowledgment_after_success(monkeypatch):
    _configure(monkeypatch)

    async def fake_decrypt(payload):
        assert payload["protocolVersion"] == "ECv2"
        return _decrypted()

    async def fake_apply(notification, token_id, payload):
        assert token_id == "token-123"
        assert notification["cardUpdateInfo"]["tokenState"] == "DISABLED"
        return notification["messageId"], "SUCCESS"

    monkeypatch.setattr(lifecycle, "decrypt_ecv2", fake_decrypt)
    monkeypatch.setattr(lifecycle, "apply_notification", fake_apply)

    response = client.post("/token/notification/token-123", json=_encrypted())
    assert response.status_code == 200
    assert response.json() == {
        "requestMessageId": "message-123",
        "status": "SUCCESS",
    }


def test_webhook_rejects_target_url_mismatch(monkeypatch):
    _configure(monkeypatch)

    async def fake_decrypt(payload):
        value = _decrypted()
        value["targetNotificationUrl"] = "https://attacker.invalid/token/notification/token-123"
        return value

    async def unexpected_apply(*args):
        raise AssertionError("Persistence must not run for an invalid target URL")

    monkeypatch.setattr(lifecycle, "decrypt_ecv2", fake_decrypt)
    monkeypatch.setattr(lifecycle, "apply_notification", unexpected_apply)

    response = client.post("/token/notification/token-123", json=_encrypted())
    assert response.status_code == 401


def test_webhook_rejects_path_token_mismatch(monkeypatch):
    _configure(monkeypatch)

    async def fake_decrypt(payload):
        return _decrypted()

    monkeypatch.setattr(lifecycle, "decrypt_ecv2", fake_decrypt)
    response = client.post("/token/notification/other-token", json=_encrypted())
    assert response.status_code == 400


def test_webhook_rejects_non_ecv2_envelopes(monkeypatch):
    _configure(monkeypatch)
    payload = _encrypted()
    payload["protocolVersion"] = "ECv1"
    response = client.post("/token/notification/token-123", json=payload)
    assert response.status_code == 400


def test_webhook_rejects_oversized_payload(monkeypatch):
    _configure(monkeypatch)
    response = client.post(
        "/token/notification/token-123",
        content=b" " * (lifecycle.MAX_NOTIFICATION_BYTES + 1),
        headers={"content-type": "application/json"},
    )
    assert response.status_code == 413


def test_notification_parser_accepts_disabled_state():
    parsed = lifecycle._parse_notification(_decrypted(), "token-123")
    assert parsed[0] == "message-123"
    assert parsed[1] == "token-123"
    assert parsed[3] == "DISABLED"


def test_notification_parser_uses_fpan_suffix_as_active_signal():
    notification = _decrypted()
    notification["cardUpdateInfo"] = {"fpanSuffix": "1234"}
    parsed = lifecycle._parse_notification(notification, "token-123")
    assert parsed[3] == "ACTIVE"
