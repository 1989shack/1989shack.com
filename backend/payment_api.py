"""GAIHP multi-provider payments foundation.

This module records merchant/payment state. It deliberately does not initiate
provider charges until a verified provider adapter is enabled. Provider
credentials are referenced by environment-variable name and never stored here.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import re
import secrets
import ssl
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import asyncpg
from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["payments"])
_POOL: asyncpg.Pool | None = None
_POOL_LOCK = asyncio.Lock()
PROVIDERS = {
    "mtn_momo": {"name": "MTN Mobile Money Liberia", "country": "LR", "currencies": ["LRD", "USD"], "status": "pending_commercial_onboarding"},
    "orange_money": {"name": "Orange Money Liberia", "country": "LR", "currencies": ["LRD", "USD"], "status": "pending_commercial_onboarding"},
    "stripe": {"name": "Stripe", "country": "US", "currencies": ["USD"], "status": "conditional_account_not_payment_ready"},
}
PAYMENT_STATES = {"requires_provider_setup", "pending", "requires_action", "succeeded", "failed", "cancelled", "partially_refunded", "refunded"}
WEBHOOK_STATES = {"pending", "requires_action", "succeeded", "failed", "cancelled", "partially_refunded", "refunded"}


class MerchantCreate(BaseModel):
    business_name: str = Field(min_length=2, max_length=160)
    legal_name: str = Field(min_length=2, max_length=200)
    country_code: str = Field(default="LR", pattern=r"^[A-Z]{2}$")
    default_currency: str = Field(default="LRD", pattern=r"^[A-Z]{3}$")
    website_url: str | None = Field(default=None, max_length=500)


class ProviderAccountCreate(BaseModel):
    provider_code: str = Field(min_length=2, max_length=40)
    provider_merchant_reference: str | None = Field(default=None, max_length=200)
    secret_ref: str | None = Field(default=None, max_length=80)


class PaymentCreate(BaseModel):
    merchant_id: UUID
    provider_account_id: UUID | None = None
    amount_minor: int = Field(gt=0, le=100_000_000_000)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    channel: str = Field(pattern=r"^(gaihp_web|gaihp_android|gaihp_ios|woocommerce|shopify)$")
    order_reference: str = Field(min_length=1, max_length=160)
    idempotency_key: str = Field(min_length=12, max_length=128)
    return_url: str | None = Field(default=None, max_length=1000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class RefundCreate(BaseModel):
    amount_minor: int | None = Field(default=None, gt=0, le=100_000_000_000)
    reason: str = Field(min_length=3, max_length=500)
    idempotency_key: str = Field(min_length=12, max_length=128)


def _database_url() -> str:
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        raise RuntimeError("DATABASE_URL is not configured")
    return value


async def _pool() -> asyncpg.Pool:
    global _POOL
    if _POOL is not None:
        return _POOL
    async with _POOL_LOCK:
        if _POOL is None:
            _POOL = await asyncpg.create_pool(
                dsn=_database_url(),
                ssl=ssl.create_default_context(),
                min_size=1,
                max_size=5,
                timeout=4,
                command_timeout=8,
                statement_cache_size=0,
            )
    return _POOL


async def close_pool() -> None:
    global _POOL
    if _POOL is not None:
        await _POOL.close()
        _POOL = None


async def _actor_uid(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(401, "A valid GAIHP user session is required")
    # Reuse the existing GAIHP Firebase -> Supabase trust/RLS validation.
    from main import firebase_uid_from_token, user_context_from_token
    context = await user_context_from_token(authorization)
    uid = firebase_uid_from_token(authorization)
    if context.get("authenticated") is not True:
        raise HTTPException(401, "User session was not verified")
    return uid


def _api_key_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def verify_hmac_signature(secret: str, raw_body: bytes, supplied: str) -> bool:
    candidate = supplied.removeprefix("sha256=")
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, candidate)


async def _merchant_from_api_key(api_key: str | None) -> asyncpg.Record:
    if not api_key or not api_key.startswith("gaihp_live_"):
        raise HTTPException(401, "A GAIHP merchant API key is required")
    pool = await _pool()
    row = await pool.fetchrow(
        """SELECT m.id, m.status, k.id AS api_key_id
           FROM gaihp_private.payment_api_keys k
           JOIN gaihp_private.payment_merchants m ON m.id = k.merchant_id
           WHERE k.key_hash = $1 AND k.revoked_at IS NULL""",
        _api_key_hash(api_key),
    )
    if row is None:
        raise HTTPException(401, "Merchant API key is invalid or revoked")
    if row["status"] != "approved":
        raise HTTPException(403, "Merchant is not approved for payment processing")
    return row


def _json(row: asyncpg.Record | dict[str, Any]) -> dict[str, Any]:
    result = dict(row)
    for key, value in list(result.items()):
        if isinstance(value, (UUID, datetime)):
            result[key] = value.isoformat() if isinstance(value, datetime) else str(value)
    return result


@router.get("/payments/providers")
async def list_payment_providers() -> dict[str, Any]:
    return {"providers": PROVIDERS, "live_processing_enabled": False}


@router.post("/merchants", status_code=201)
async def create_merchant(
    payload: MerchantCreate,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    uid = await _actor_uid(authorization)
    pool = await _pool()
    merchant_id = uuid4()
    row = await pool.fetchrow(
        """INSERT INTO gaihp_private.payment_merchants
           (id, owner_firebase_uid, business_name, legal_name, country_code,
            default_currency, website_url, status)
           VALUES ($1,$2,$3,$4,$5,$6,$7,'pending_review')
           RETURNING id, business_name, legal_name, country_code, default_currency,
                     website_url, status, created_at""",
        merchant_id, uid, payload.business_name.strip(), payload.legal_name.strip(),
        payload.country_code, payload.default_currency, payload.website_url,
    )
    return _json(row)


@router.get("/merchants")
async def list_merchants(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    uid = await _actor_uid(authorization)
    pool = await _pool()
    rows = await pool.fetch(
        """SELECT id, business_name, legal_name, country_code, default_currency,
                  website_url, status, created_at
           FROM gaihp_private.payment_merchants
           WHERE owner_firebase_uid = $1 ORDER BY created_at DESC LIMIT 100""",
        uid,
    )
    return {"merchants": [_json(row) for row in rows]}


@router.post("/merchants/{merchant_id}/api-keys", status_code=201)
async def issue_merchant_api_key(
    merchant_id: UUID,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, str]:
    uid = await _actor_uid(authorization)
    raw_key = "gaihp_live_" + secrets.token_urlsafe(32)
    pool = await _pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            owned = await conn.fetchval(
                """SELECT id FROM gaihp_private.payment_merchants
                   WHERE id=$1 AND owner_firebase_uid=$2 FOR UPDATE""",
                merchant_id, uid,
            )
            if owned is None:
                raise HTTPException(404, "Merchant not found")
            await conn.execute(
                """INSERT INTO gaihp_private.payment_api_keys
                   (merchant_id, key_hash, key_prefix, label)
                   VALUES ($1,$2,$3,'Initial integration key')""",
                merchant_id, _api_key_hash(raw_key), raw_key[:18],
            )
    return {"api_key": raw_key, "warning": "Copy this key now. It cannot be retrieved again."}


@router.post("/merchants/{merchant_id}/provider-accounts", status_code=202)
async def register_provider_account(
    merchant_id: UUID,
    payload: ProviderAccountCreate,
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> dict[str, Any]:
    uid = await _actor_uid(authorization)
    provider = PROVIDERS.get(payload.provider_code)
    if provider is None:
        raise HTTPException(422, "Unsupported provider code")
    pool = await _pool()
    async with pool.acquire() as conn:
        merchant = await conn.fetchrow(
            "SELECT id, country_code FROM gaihp_private.payment_merchants WHERE id=$1 AND owner_firebase_uid=$2",
            merchant_id, uid,
        )
        if merchant is None:
            raise HTTPException(404, "Merchant not found")
        if merchant["country_code"] != provider["country"]:
            raise HTTPException(422, "This provider is not qualified for the merchant country")
        row = await conn.fetchrow(
            """INSERT INTO gaihp_private.payment_provider_accounts
               (merchant_id, provider_code, provider_merchant_reference, secret_ref, status)
               VALUES ($1,$2,$3,$4,'pending_verification')
               RETURNING id, merchant_id, provider_code, provider_merchant_reference,
                         status, created_at""",
            merchant_id, payload.provider_code, payload.provider_merchant_reference,
            payload.secret_ref,
        )
    return _json(row)


@router.post("/payments", status_code=202)
async def create_payment(
    payload: PaymentCreate,
    request: Request,
    api_key: str | None = Header(default=None, alias="X-GAIHP-API-Key"),
) -> dict[str, Any]:
    if len(json.dumps(payload.metadata, separators=(",", ":"))) > 8192:
        raise HTTPException(413, "Payment metadata is too large")
    merchant = await _merchant_from_api_key(api_key)
    if str(merchant["id"]) != str(payload.merchant_id):
        raise HTTPException(403, "API key is not authorized for this merchant")
    pool = await _pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            existing = await conn.fetchrow(
                """SELECT id, status, amount_minor, currency, provider_code, provider_account_id, channel, order_reference, created_at
                   FROM gaihp_private.payment_transactions
                   WHERE merchant_id=$1 AND idempotency_key=$2""",
                payload.merchant_id, payload.idempotency_key,
            )
            if existing:
                if (
                    existing["amount_minor"] != payload.amount_minor
                    or existing["currency"].strip() != payload.currency
                    or existing["provider_account_id"] != payload.provider_account_id
                    or existing["channel"] != payload.channel
                    or existing["order_reference"] != payload.order_reference
                ):
                    raise HTTPException(409, "Idempotency key was already used with different payment details")
                return _json(existing)
            if payload.provider_account_id:
                provider_row = await conn.fetchrow(
                    """SELECT provider_code, status FROM gaihp_private.payment_provider_accounts
                       WHERE id=$1 AND merchant_id=$2""",
                    payload.provider_account_id, payload.merchant_id,
                )
                if provider_row is None:
                    raise HTTPException(404, "Provider account not found for this merchant")
                provider_code = provider_row["provider_code"]
                if payload.currency not in PROVIDERS[provider_code]["currencies"]:
                    raise HTTPException(422, "Currency is not supported by this provider")
            else:
                provider_code = None
            payment_id = uuid4()
            row = await conn.fetchrow(
                """INSERT INTO gaihp_private.payment_transactions
                   (id, merchant_id, provider_account_id, provider_code, amount_minor,
                    currency, channel, order_reference, idempotency_key, return_url,
                    metadata, status)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11::jsonb,'requires_provider_setup')
                   RETURNING id, merchant_id, provider_account_id, provider_code,
                             amount_minor, currency, channel, order_reference, status, created_at""",
                payment_id, payload.merchant_id, payload.provider_account_id, provider_code,
                payload.amount_minor, payload.currency, payload.channel,
                payload.order_reference, payload.idempotency_key, payload.return_url,
                json.dumps(payload.metadata),
            )
            await conn.execute(
                """INSERT INTO gaihp_private.payment_events
                   (merchant_id, payment_id, event_type, to_status, event_data)
                   VALUES ($1,$2,'payment.created','requires_provider_setup',$3::jsonb)""",
                payload.merchant_id, payment_id,
                json.dumps({"channel": payload.channel, "provider_code": provider_code}),
            )
    return {**_json(row), "message": "Payment intent recorded. No provider charge was attempted; provider onboarding/adapter activation is required."}


@router.get("/payments/{payment_id}")
async def get_payment(
    payment_id: UUID,
    api_key: str | None = Header(default=None, alias="X-GAIHP-API-Key"),
) -> dict[str, Any]:
    merchant = await _merchant_from_api_key(api_key)
    pool = await _pool()
    row = await pool.fetchrow(
        """SELECT id, merchant_id, provider_account_id, provider_code, amount_minor,
                  currency, channel, order_reference, status, created_at, updated_at
           FROM gaihp_private.payment_transactions WHERE id=$1 AND merchant_id=$2""",
        payment_id, merchant["id"],
    )
    if row is None:
        raise HTTPException(404, "Payment not found")
    return _json(row)


@router.post("/payments/{payment_id}/refunds", status_code=202)
async def request_refund(
    payment_id: UUID,
    payload: RefundCreate,
    api_key: str | None = Header(default=None, alias="X-GAIHP-API-Key"),
) -> dict[str, Any]:
    merchant = await _merchant_from_api_key(api_key)
    pool = await _pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            prior_refund = await conn.fetchrow(
                """SELECT id,payment_id,amount_minor,currency,reason,status,created_at
                   FROM gaihp_private.payment_refunds
                   WHERE merchant_id=$1 AND idempotency_key=$2""",
                merchant["id"], payload.idempotency_key,
            )
            if prior_refund:
                if prior_refund["payment_id"] != payment_id:
                    raise HTTPException(409, "Refund idempotency key was already used for another payment")
                if payload.amount_minor is not None and prior_refund["amount_minor"] != payload.amount_minor:
                    raise HTTPException(409, "Refund idempotency key was already used with a different amount")
                row = prior_refund
            else:
                payment = await conn.fetchrow(
                    """SELECT id, status, amount_minor, currency FROM gaihp_private.payment_transactions
                       WHERE id=$1 AND merchant_id=$2 FOR UPDATE""",
                    payment_id, merchant["id"],
                )
                if payment is None:
                    raise HTTPException(404, "Payment not found")
                if payment["status"] not in {"succeeded", "partially_refunded"}:
                    raise HTTPException(409, "Only a confirmed successful payment can be refunded")
                amount = payload.amount_minor or payment["amount_minor"]
                refunded = await conn.fetchval(
                    """SELECT COALESCE(SUM(amount_minor),0) FROM gaihp_private.payment_refunds
                       WHERE payment_id=$1 AND status NOT IN ('rejected','failed')""",
                    payment_id,
                )
                if amount + refunded > payment["amount_minor"]:
                    raise HTTPException(422, "Refund exceeds the remaining captured amount")
                row = await conn.fetchrow(
                    """INSERT INTO gaihp_private.payment_refunds
                       (merchant_id,payment_id,amount_minor,currency,reason,idempotency_key,status)
                       VALUES ($1,$2,$3,$4,$5,$6,'requested')
                       RETURNING id,payment_id,amount_minor,currency,reason,status,created_at""",
                    merchant["id"], payment_id, amount, payment["currency"],
                    payload.reason.strip(), payload.idempotency_key,
                )
    return {**_json(row), "message": "Refund request recorded; provider execution is not enabled until a verified refund adapter is configured."}


@router.post("/webhooks/{provider_code}")
async def receive_provider_webhook(provider_code: str, request: Request) -> dict[str, Any]:
    """Verify a GAIHP partner HMAC envelope and apply an account-scoped event.

    PSP-native signature schemes must be implemented by their own adapters;
    this generic contract is only for partners that sign the exact raw body.
    """
    if provider_code not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 262144:
            raise HTTPException(413, "Webhook body too large")
    raw = bytes(body)
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, "Invalid JSON webhook") from exc
    if not isinstance(payload, dict):
        raise HTTPException(400, "Webhook must be a JSON object")
    try:
        merchant_id = UUID(str(payload["merchant_id"]))
        provider_account_id = UUID(str(payload["provider_account_id"]))
        payment_id = UUID(str(payload["payment_id"]))
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(400, "Invalid or missing merchant/provider/payment ID") from exc
    event_id = payload.get("event_id")
    status = payload.get("status")
    if not isinstance(event_id, str) or not 1 <= len(event_id) <= 200:
        raise HTTPException(400, "Invalid provider event ID")
    if status not in WEBHOOK_STATES:
        raise HTTPException(422, "Unsupported payment status")

    pool = await _pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            account = await conn.fetchrow(
                """SELECT secret_ref, status FROM gaihp_private.payment_provider_accounts
                   WHERE id=$1 AND merchant_id=$2 AND provider_code=$3 FOR SHARE""",
                provider_account_id, merchant_id, provider_code,
            )
            if account is None or account["status"] != "active":
                raise HTTPException(403, "Provider account is not active for this merchant")
            secret_ref = account["secret_ref"]
            if not isinstance(secret_ref, str) or not re.fullmatch(r"[A-Za-z0-9_]{1,60}", secret_ref):
                raise HTTPException(503, "Provider webhook secret reference is not configured")
            secret = os.getenv(f"GAIHP_WEBHOOK_SECRET_{secret_ref}")
            if not secret:
                raise HTTPException(503, "Provider webhook secret is not configured")
            supplied = request.headers.get("x-gaihp-signature", "")
            if not verify_hmac_signature(secret, raw, supplied):
                raise HTTPException(401, "Webhook signature verification failed")

            inserted = await conn.fetchval(
                """INSERT INTO gaihp_private.payment_webhook_events
                   (provider_code, provider_event_id, merchant_id, payload_sha256, received_at)
                   VALUES ($1,$2,$3,$4,NOW())
                   ON CONFLICT (provider_code,merchant_id,provider_event_id) DO NOTHING
                   RETURNING provider_event_id""",
                provider_code, event_id, merchant_id, hashlib.sha256(raw).hexdigest(),
            )
            if inserted is None:
                return {"received": True, "duplicate": True}
            payment = await conn.fetchrow(
                """SELECT status FROM gaihp_private.payment_transactions
                   WHERE id=$1 AND merchant_id=$2 AND provider_account_id=$3 FOR UPDATE""",
                payment_id, merchant_id, provider_account_id,
            )
            if payment is None:
                raise HTTPException(404, "Payment not found for this provider account")
            previous = payment["status"]
            transitions = {
                "requires_provider_setup": {"pending", "requires_action", "succeeded", "failed", "cancelled"},
                "pending": {"requires_action", "succeeded", "failed", "cancelled"},
                "requires_action": {"pending", "succeeded", "failed", "cancelled"},
                "succeeded": {"partially_refunded", "refunded"},
                "partially_refunded": {"refunded"},
                "failed": set(), "cancelled": set(), "refunded": set(),
            }
            if status != previous and status not in transitions.get(previous, set()):
                raise HTTPException(409, "Invalid payment state transition")
            if status != previous:
                await conn.execute(
                    """UPDATE gaihp_private.payment_transactions
                       SET status=$3, updated_at=NOW()
                       WHERE id=$1 AND merchant_id=$2""",
                    payment_id, merchant_id, status,
                )
                await conn.execute(
                    """INSERT INTO gaihp_private.payment_events
                       (merchant_id,payment_id,event_type,from_status,to_status,event_data)
                       VALUES ($1,$2,'provider.webhook',$3,$4,$5::jsonb)""",
                    merchant_id, payment_id, previous, status,
                    json.dumps({"provider": provider_code, "event_id": event_id}),
                )
            await conn.execute(
                """UPDATE gaihp_private.payment_webhook_events
                   SET processed_at=NOW()
                   WHERE provider_code=$1 AND provider_event_id=$2""",
                provider_code, event_id,
            )
    return {"received": True, "duplicate": False, "status": status}
