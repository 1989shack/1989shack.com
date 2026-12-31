"""Google Pay ECv2 merchant token lifecycle notification receiver."""
from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import datetime
from urllib.parse import urlparse
from typing import Any

import asyncpg
import httpx
from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
DECRYPTOR_URL = "http://127.0.0.1:18080/decrypt"
MAX_BODY_BYTES = 65536
TOKEN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
DB_SCHEMA = "gaihp_private"


def is_configured() -> bool:
    environment = os.getenv("GOOGLE_PAY_ENVIRONMENT", "").strip().upper()
    return (
        os.getenv("GOOGLE_PAY_ENABLED", "").lower() == "true"
        and bool(os.getenv("DATABASE_URL", "").strip())
        and bool(os.getenv("GOOGLE_PAY_MERCHANT_ID", "").strip())
        and bool(os.getenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8", "").strip())
        and bool(os.getenv("GOOGLE_PAY_NOTIFICATION_BASE_URL", "").strip())
        and environment in {"TEST", "PRODUCTION"}
    )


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
        raise RuntimeError("Decryptor not configured")
    if response.status_code != 200:
        raise ValueError("ECv2 verification/decryption failed")
    decoded = response.json()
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


async def persist_token_notification(
    *,
    merchant_id: str,
    message_id: str,
    merchant_token_id: str,
    request_timestamp: datetime,
    token_state: str | None,
    payload_sha256: str,
) -> str:
    """Persist a verified event with message idempotency and monotonic state."""
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("Database not configured")
    conn = await asyncpg.connect(
        dsn=dsn,
        ssl="require",
        timeout=4.0,
        command_timeout=5.0,
        statement_cache_size=0,
    )
    try:
        async with conn.transaction():
            inserted = await conn.fetchval(
                """
                INSERT INTO gaihp_private.gaihp_google_pay_notification_events
                    (merchant_id, message_id, merchant_token_id, notification_timestamp,
                     payload_sha256, response_status)
                VALUES ($1, $2, $3, $4, $5, 'PROCESSING')
                ON CONFLICT (message_id) DO NOTHING
                RETURNING message_id
                """,
                merchant_id,
                message_id,
                merchant_token_id,
                request_timestamp,
                payload_sha256,
            )
            if inserted is None:
                prior = await conn.fetchval(
                    """
                    SELECT response_status
                    FROM gaihp_private.gaihp_google_pay_notification_events
                    WHERE merchant_id = $1 AND message_id = $2
                    """,
                    merchant_id,
                    message_id,
                )
                if prior in {"SUCCESS", "TOKEN_NOT_FOUND", "TOKEN_NOT_IN_USE"}:
                    return prior
                raise RuntimeError("Duplicate event is still processing")

            token = await conn.fetchrow(
                """
                SELECT is_in_use, last_notification_timestamp
                FROM gaihp_private.gaihp_google_pay_merchant_tokens
                WHERE merchant_id = $1 AND merchant_token_id = $2
                FOR UPDATE
                """,
                merchant_id,
                merchant_token_id,
            )
            if token is None:
                status = "TOKEN_NOT_FOUND"
            elif not token["is_in_use"]:
                status = "TOKEN_NOT_IN_USE"
            else:
                previous = token["last_notification_timestamp"]
                if previous is None or request_timestamp > previous:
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
                # An older authenticated event is acknowledged but cannot roll state back.
                status = "SUCCESS"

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
    finally:
        await conn.close()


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

    raw = await request.body()
    if not raw:
        raise HTTPException(400, "Notification body is empty")
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(413, "Notification body is too large")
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
        raise HTTPException(401, "Notification target URL is not configured")
    if type(message.get("apiVersion")) is not int or message["apiVersion"] != 1:
        raise HTTPException(400, "Unsupported notification API version")
    if type(message.get("apiVersionMinor")) is not int or message["apiVersionMinor"] < 0:
        raise HTTPException(400, "Invalid notification API minor version")
    if token_state not in (None, "DISABLED"):
        raise HTTPException(400, "Unsupported token state")
    if fpan_suffix is not None and (
        not isinstance(fpan_suffix, str) or not re.fullmatch(r"[0-9]{4}", fpan_suffix)
    ):
        raise HTTPException(400, "Invalid FPAN suffix")
    # Google includes fpanSuffix for an active token when tokenState is omitted.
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
