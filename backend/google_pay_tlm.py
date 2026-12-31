"""Google Pay ECv2 merchant token lifecycle notification receiver."""
from __future__ import annotations
import json, os
from datetime import datetime
from urllib.parse import urlparse
from typing import Any
import asyncpg, httpx
from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
DECRYPTOR_URL = "http://127.0.0.1:18080/decrypt"
MAX_BODY_BYTES = 65536

def is_configured() -> bool:
    return (
        os.getenv("GOOGLE_PAY_ENABLED", "").lower() == "true"
        and bool(os.getenv("GOOGLE_PAY_MERCHANT_ID", "").strip())
        and bool(os.getenv("GOOGLE_PAY_PRIVATE_KEY_PKCS8", "").strip())
        and bool(os.getenv("GOOGLE_PAY_NOTIFICATION_BASE_URL", "").strip())
    )

async def decrypt_google_pay_payload(raw_body: bytes) -> dict[str, Any]:
    if not is_configured():
        raise RuntimeError("Receiver not configured")
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=2.0)) as client:
        response = await client.post(DECRYPTOR_URL, content=raw_body,
                                     headers={"Content-Type": "application/json"})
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
    return bool(base and parsed.scheme == "https" and parsed.netloc
                and not parsed.query and not parsed.fragment
                and url == f"{base}/{token_id}")

def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return parsed

async def persist_token_notification(*, message_id: str, merchant_token_id: str,
                                      request_timestamp: datetime, token_state: str | None) -> str:
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("Database not configured")
    conn = await asyncpg.connect(dsn=dsn, ssl="require", timeout=4.0,
                                 command_timeout=5.0, statement_cache_size=0)
    try:
        async with conn.transaction():
            inserted = await conn.fetchval(
                """INSERT INTO google_pay_notification_events
                   (message_id, merchant_token_id, request_timestamp, token_state, response_status)
                   VALUES ($1,$2,$3,$4,'PENDING')
                   ON CONFLICT (message_id) DO NOTHING RETURNING message_id""",
                message_id, merchant_token_id, request_timestamp, token_state)
            if inserted is None:
                prior = await conn.fetchval(
                    "SELECT response_status FROM google_pay_notification_events WHERE message_id=$1",
                    message_id)
                if prior in {"SUCCESS", "TOKEN_NOT_FOUND", "TOKEN_NOT_IN_USE"}:
                    return prior
                raise RuntimeError("Duplicate event is still processing")
            token = await conn.fetchrow(
                """SELECT token_state,last_notification_timestamp
                   FROM google_pay_merchant_tokens WHERE merchant_token_id=$1 FOR UPDATE""",
                merchant_token_id)
            if token is None:
                status = "TOKEN_NOT_FOUND"
            else:
                status = "SUCCESS"
                if token_state == "DISABLED":
                    previous = token["last_notification_timestamp"]
                    if previous is None or request_timestamp > previous:
                        await conn.execute(
                            """UPDATE google_pay_merchant_tokens
                               SET token_state='DISABLED',last_notification_timestamp=$2,updated_at=NOW()
                               WHERE merchant_token_id=$1""",
                            merchant_token_id, request_timestamp)
            await conn.execute(
                "UPDATE google_pay_notification_events SET response_status=$2,processed_at=NOW() WHERE message_id=$1",
                message_id, status)
            return status
    finally:
        await conn.close()

@router.post("/token/notification/{merchant_token_id}", tags=["google-pay"])
async def google_pay_token_notification(merchant_token_id: str, request: Request) -> dict[str, str]:
    if not is_configured():
        raise HTTPException(503, "Notification receiver is not configured")
    if request.headers.get("content-type", "").split(";")[0].lower().strip() != "application/json":
        raise HTTPException(415, "Content-Type must be application/json")
    raw = await request.body()
    if not raw or len(raw) > MAX_BODY_BYTES:
        raise HTTPException(413, "Invalid notification size")
    try:
        envelope = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, "Invalid JSON notification") from exc
    if not isinstance(envelope, dict) or envelope.get("protocolVersion") != "ECv2":
        raise HTTPException(400, "Unsupported encrypted notification")
    try:
        message = await decrypt_google_pay_payload(raw)
    except RuntimeError as exc:
        raise HTTPException(503, "Notification verification unavailable") from exc
    except (ValueError, httpx.HTTPError) as exc:
        raise HTTPException(400, "Notification verification failed") from exc

    message_id, token_id = message.get("messageId"), message.get("merchantTokenId")
    target, timestamp = message.get("targetNotificationUrl"), message.get("timestamp")
    card = message.get("cardUpdateInfo")
    state = card.get("tokenState") if isinstance(card, dict) else None
    if not all(isinstance(v, str) and v for v in (message_id, token_id, target, timestamp)):
        raise HTTPException(400, "Missing decrypted notification fields")
    if token_id != merchant_token_id:
        raise HTTPException(400, "Token ID does not match endpoint")
    if not validate_target(target, token_id):
        raise HTTPException(401, "Notification target URL is not configured")
    if message.get("apiVersion") != 1 or state not in (None, "DISABLED"):
        raise HTTPException(400, "Unsupported notification version or token state")
    try:
        when = parse_timestamp(timestamp)
    except ValueError as exc:
        raise HTTPException(400, "Invalid notification timestamp") from exc
    try:
        status = await persist_token_notification(
            message_id=message_id, merchant_token_id=token_id,
            request_timestamp=when, token_state=state)
    except Exception as exc:
        raise HTTPException(503, "Notification persistence unavailable") from exc
    return {"requestMessageId": message_id, "status": status}
