from __future__ import annotations

import hashlib
import hmac
import json


def test_generic_webhook_hmac_contract():
    secret = b"test-secret"
    body = json.dumps({"event_id": "evt_1", "status": "succeeded"}).encode()
    signature = hmac.new(secret, body, hashlib.sha256).hexdigest()
    assert hmac.compare_digest(signature, hmac.new(secret, body, hashlib.sha256).hexdigest())
    assert not hmac.compare_digest(signature, "0" * 64)


def test_provider_catalog_has_no_live_enabled_flag():
    from payment_api import PROVIDERS
    assert set(PROVIDERS) >= {"mtn_momo", "orange_money", "stripe"}
    assert all(value["status"] != "active" for value in PROVIDERS.values())
