import hashlib
import hmac
import json

from payment_api import PROVIDERS, verify_hmac_signature


def test_generic_webhook_hmac_verifies_exact_raw_body():
    secret = "test-secret"
    body = json.dumps({"event_id": "evt_1", "status": "succeeded"}).encode()
    signature = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify_hmac_signature(secret, body, signature)
    assert verify_hmac_signature(secret, body, "sha256=" + signature)
    assert not verify_hmac_signature(secret, body + b" ", signature)
    assert not verify_hmac_signature("wrong-secret", body, signature)


def test_provider_catalog_is_fail_closed_and_country_scoped():
    assert PROVIDERS["mtn_momo"]["country"] == "LR"
    assert PROVIDERS["orange_money"]["country"] == "LR"
    assert PROVIDERS["stripe"]["country"] == "US"
    assert all(item["status"] != "active" for item in PROVIDERS.values())
