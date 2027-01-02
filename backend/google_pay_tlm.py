"""Google Pay ECv2 merchant token lifecycle notification receiver."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import ssl
from datetime import datetime
from typing import Any
from urllib.parse import urlparse

import asyncpg
import httpx2 as httpx
from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
DECRYPTOR_URL = "http://127.0.0.1:18080/decrypt"
DECRYPTOR_HEALTH_URL = "http://127.0.0.1:18080/health"
MAX_BODY_BYTES = 65536
TOKEN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
_POOL: asyncpg.Pool | None = None
_POOL_LOCK = asyncio.Lock()


def is_configured() -> bool:
    environment = os.getenv("GOOGLE_PAY_ENVIRONMENT", "").strip().upper()
    return (
        os.getenv("GOOGLE_PAY_ENABLED", "").strip().lower() == "true"
        and bool(os.getenv("DATABASE_URL", "").strip())
        and bool(os.getenv("GOOGLE_PAY_MERCHANT_ID", "").strip())
        and bool(os.getenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8", "").strip())
        and bool(os.getenv("GOOGLE_PAY_NOTIFICATION_BASE_URL", "").strip())
        and environment in {"TEST", "PRODUCTION"}
    )


async def decryptor_probe() -> dict[str, Any]:
    if not is_configured():
        return {"status": "disabled", "ok": True}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.0, connect=1.0)) as client:
            response = await client.get(DECRYPTOR_HEALTH_URL)
        if response.status_code == 200 and response.json().get("ok") is True:
            return {"status": "available", "ok": True}
    except (httpx.HTTPError, ValueError):
        pass
    return {"status": "unavailable", "ok": False}


async def decrypt_google_pay_payload(raw_body: bytes) -> dict[str, Any]:
    """Pass the exact original ECv2 envelope to the local Tink decryptor."""
    if not is_configured():
        raise RuntimeError("Receiver not configured")
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=2.0)) as client:
        response = await client.post(
            DECRYPTOR_URL,
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
    if response.status_code == 503:
        raise RuntimeError("Decryptor temporarily unavailable")
    if response.status_code != 200:
        raise ValueError("ECv2 verification/decryption failed")
    try:
        decoded = response.json()
    except ValueError as exc:
        raise ValueError("Decryptor returned invalid JSON") from exc
    if not isinstance(decoded, dict):
        raise ValueError("Decrypted message is not an object")
    return decoded


def validate_target(url: str, token_id: str) -> bool:
    base = os.getenv("GOOGLE_PAY_NOTIFICATION_BASE_URL", "").strip().rstrip("/")
    parsed = urlparse(base)
    return bool(
        base
        and parsed.scheme == "https"
        and parsed.netloc
        and not parsed.query
        and not parsed.fragment
        and url == f"{base}/{token_id}"
    )


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return parsed


def is_newer_notification(
    request_timestamp: datetime,
    message_id: str,
    previous_timestamp: datetime | None,
    previous_message_id: str | None,
) -> bool:
    """Order same-time notifications deterministically by message ID."""
    if previous_timestamp is None:
        return True
    if request_timestamp > previous_timestamp:
        return True
    return (
        request_timestamp == previous_timestamp
        and (previous_message_id is None or message_id > previous_message_id)
    )


async def _get_pool() -> asyncpg.Pool:
    global _POOL
    if _POOL is not None:
        return _POOL
    async with _POOL_LOCK:
        if _POOL is None:
            dsn = os.getenv("DATABASE_URL", "").strip()
            if not dsn:
                raise RuntimeError("Database not configured")
            # A default SSL context verifies the CA chain and hostname; ssl='require'
            # alone encrypts without authenticating the PostgreSQL server.
            context = ssl.create_default_context()
            _POOL = await asyncpg.create_pool(
                dsn=dsn,
                ssl=context,
                min_size=1,
                max_size=10,
                timeout=4.0,
                command_timeout=5.0,
                statement_cache_size=0,
            )
    return _POOL


async def close_database_pool() -> None:
    global _POOL
    if _POOL is not None:
        await _POOL.close()
        _POOL = None


async def persist_token_notification(
    *,
    merchant_id: str,
    message_id: str,
    merchant_token_id: str,
    request_timestamp: datetime,
    token_state: str | None,
    payload_sha256: str,
) -> str:
    """Persist a verified event with merchant-scoped idempotency and monotonic state."""
    pool = await _get_pool()
    async with pool.acquire() as conn:
        async with conn.transaction():
            inserted = await conn.fetchval(
                """
                INSERT INTO gaihp_private.gaihp_google_pay_notification_events
                    (merchant_id, message_id, merchant_token_id, notification_timestamp,
                     payload_sha256, response_status)
                VALUES ($1, $2, $3, $4, $5, 'PROCESSING')
                ON CONFLICT (merchant_id, message_id) DO NOTHING
                RETURNING message_id
                """,
                merchant_id,
                message_id,
                merchant_token_id,
                request_timestamp,
                payload_sha256,
            )
            if inserted is None:
                prior_event = await conn.fetchrow(
                    """
                    SELECT response_status, merchant_token_id, notification_timestamp, payload_sha256
                    FROM gaihp_private.gaihp_google_pay_notification_events
                    WHERE merchant_id = $1 AND message_id = $2
                    FOR UPDATE
                    """,
                    merchant_id,
                    message_id,
                )
                if prior_event is None:
                    raise RuntimeError("Conflicting notification record could not be read")
                if (
                    prior_event["merchant_token_id"] != merchant_token_id
                    or prior_event["notification_timestamp"] != request_timestamp
                    or prior_event["payload_sha256"].strip() != payload_sha256
                ):
                    raise ValueError("Message ID was reused with different notification content")
                if prior_event["response_status"] == "SUCCESS":
                    return "SUCCESS"
                # TOKEN_NOT_FOUND and TOKEN_NOT_IN_USE are deliberately reevaluated:
                # a later enrollment or merchant re-enable may make the retry eligible.
                if prior_event["response_status"] == "PROCESSING":
                    raise RuntimeError("Duplicate event is still processing")

            token = await conn.fetchrow(
                """
                SELECT is_in_use, token_state, last_notification_timestamp, last_message_id
                FROM gaihp_private.gaihp_google_pay_merchant_tokens
                WHERE merchant_id = $1 AND merchant_token_id = $2
                FOR UPDATE
                """,
                merchant_id,
                merchant_token_id,
            )
            if token is None:
                status = "TOKEN_NOT_FOUND"
            else:
                newer = is_newer_notification(
                    request_timestamp,
                    message_id,
                    token["last_notification_timestamp"],
                    token["last_message_id"],
                )
                if newer:
                    if token_state is None:
                        await conn.execute(
                            """
                            UPDATE gaihp_private.gaihp_google_pay_merchant_tokens
                            SET last_notification_timestamp = $3,
                                last_message_id = $4,
                                updated_at = NOW()
                            WHERE merchant_id = $1 AND merchant_token_id = $2
                            """,
                            merchant_id,
                            merchant_token_id,
                            request_timestamp,
                            message_id,
                        )
                    else:
                        await conn.execute(
                            """
                            UPDATE gaihp_private.gaihp_google_pay_merchant_tokens
                            SET token_state = $3,
                                last_notification_timestamp = $4,
                                last_message_id = $5,
                                updated_at = NOW()
                            WHERE merchant_id = $1 AND merchant_token_id = $2
                            """,
                            merchant_id,
                            merchant_token_id,
                            token_state,
                            request_timestamp,
                            message_id,
                        )
                # Lifecycle state is always advanced for a known token. is_in_use
                # is merchant-owned and controls the response, not whether Google
                # state/timestamp updates are recorded.
                status = "SUCCESS" if token["is_in_use"] else "TOKEN_NOT_IN_USE"

            await conn.execute(
                """
                UPDATE gaihp_private.gaihp_google_pay_notification_events
                SET response_status = $3, processed_at = NOW()
                WHERE merchant_id = $1 AND message_id = $2
                """,
                merchant_id,
                message_id,
                status,
            )
            return status


async def read_bounded_body(request: Request) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_BODY_BYTES:
                raise HTTPException(413, "Notification body is too large")
        except ValueError:
            raise HTTPException(400, "Invalid Content-Length")
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(413, "Notification body is too large")
    return bytes(body)


@router.post("/token/notification/{merchant_token_id}", tags=["google-pay"])
async def google_pay_token_notification(
    merchant_token_id: str, request: Request
) -> dict[str, str]:
    if not TOKEN_ID_PATTERN.fullmatch(merchant_token_id):
        raise HTTPException(400, "Invalid merchant token ID")
    if not is_configured():
        raise HTTPException(503, "Notification receiver is not configured")
    if request.headers.get("content-type", "").split(";")[0].lower().strip() != "application/json":
        raise HTTPException(415, "Content-Type must be application/json")

    raw = await read_bounded_body(request)
    if not raw:
        raise HTTPException(400, "Notification body is empty")
    try:
        envelope = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, "Invalid JSON notification") from exc
    if not isinstance(envelope, dict) or envelope.get("protocolVersion") != "ECv2":
        raise HTTPException(400, "Unsupported encrypted notification")

    try:
        message = await decrypt_google_pay_payload(raw)
    except (RuntimeError, httpx.HTTPError) as exc:
        raise HTTPException(503, "Notification verification unavailable") from exc
    except ValueError as exc:
        raise HTTPException(400, "Notification verification failed") from exc

    message_id = message.get("messageId")
    token_id = message.get("merchantTokenId")
    target = message.get("targetNotificationUrl")
    # Google documents this field as 'timestamp'; do not rename it to
    # 'notificationTimestamp' (that is not the provider's wire field).
    timestamp = message.get("timestamp")
    card = message.get("cardUpdateInfo")
    if not isinstance(card, dict):
        raise HTTPException(400, "Missing cardUpdateInfo")
    token_state = card.get("tokenState")
    fpan_suffix = card.get("fpanSuffix")

    if not isinstance(message_id, str) or not message_id or len(message_id) > 256:
        raise HTTPException(400, "Invalid message ID")
    if not isinstance(token_id, str) or not TOKEN_ID_PATTERN.fullmatch(token_id):
        raise HTTPException(400, "Invalid merchant token ID")
    if not isinstance(target, str) or not isinstance(timestamp, str):
        raise HTTPException(400, "Missing decrypted notification fields")
    if token_id != merchant_token_id:
        raise HTTPException(400, "Token ID does not match endpoint")
    if not validate_target(target, token_id):
        raise HTTPException(400, "Notification target URL is not configured")
    if type(message.get("apiVersion")) is not int or message["apiVersion"] != 1:
        raise HTTPException(400, "Unsupported notification API version")
    if type(message.get("apiVersionMinor")) is not int or message["apiVersionMinor"] < 0:
        raise HTTPException(400, "Invalid notification API minor version")
    # Google currently specifies DISABLED as the only explicit tokenState.
    # An omitted tokenState plus fpanSuffix implies ACTIVE.
    if token_state not in (None, "DISABLED"):
        raise HTTPException(400, "Unsupported token state")
    if fpan_suffix is not None and (
        not isinstance(fpan_suffix, str) or not re.fullmatch(r"[0-9]{4}", fpan_suffix)
    ):
        raise HTTPException(400, "Invalid FPAN suffix")
    if token_state is None and fpan_suffix is not None:
        token_state = "ACTIVE"

    try:
        when = parse_timestamp(timestamp)
    except ValueError as exc:
        raise HTTPException(400, "Invalid notification timestamp") from exc

    try:
        status = await persist_token_notification(
            merchant_id=os.getenv("GOOGLE_PAY_MERCHANT_ID", "").strip(),
            message_id=message_id,
            merchant_token_id=token_id,
            request_timestamp=when,
            token_state=token_state,
            payload_sha256=hashlib.sha256(raw).hexdigest(),
        )
    except Exception as exc:
        raise HTTPException(503, "Notification persistence unavailable") from exc
    return {"requestMessageId": message_id, "status": status}
