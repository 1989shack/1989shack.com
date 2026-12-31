"""Google Pay ECv2 Token Lifecycle Management webhook.

Cryptographic verification/decryption is delegated to Google's official
Tink paymentmethodtoken Java library. No raw token payload is persisted.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from datetime import datetime
from typing import Any

import asyncpg
from fastapi import APIRouter, HTTPException, Request

router = APIRouter(tags=["integrations"])
MAX_NOTIFICATION_BYTES = 64 * 1024
VERIFIER_JAR = os.getenv("GOOGLE_PAY_VERIFIER_JAR", "/app/google-pay-verifier.jar")
TOKEN_ID_PATTERN = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
FPAN_SUFFIX_PATTERN = re.compile(r"^[0-9]{4}$")


class InvalidNotification(ValueError):
    """The encrypted or decrypted notification failed validation."""


class InvalidTargetUrl(ValueError):
    """The decrypted notification was not addressed to this endpoint."""


def _configuration_ready() -> bool:
    required = (
        "DATABASE_URL",
        "GOOGLE_PAY_MERCHANT_ID",
        "GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64",
        "GOOGLE_PAY_NOTIFICATION_URL_TEMPLATE",
    )
    environment = os.getenv("GOOGLE_PAY_ECV2_ENV", "TEST").upper()
    return all(os.getenv(key, "").strip() for key in required) and environment in {
        "TEST", "PRODUCTION"
    }


async def decrypt_ecv2(encrypted_payload: dict[str, Any]) -> dict[str, Any]:
    """Verify and decrypt an ECv2 envelope using Google's Tink implementation."""
    if not _configuration_ready():
        raise RuntimeError("Google Pay lifecycle integration is not configured")

    try:
        process = await asyncio.create_subprocess_exec(
            "java",
            "-jar",
            VERIFIER_JAR,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _stderr = await asyncio.wait_for(
            process.communicate(json.dumps({"payload": encrypted_payload}).encode("utf-8")),
            timeout=20,
        )
    except asyncio.TimeoutError as exc:
        try:
            process.kill()
            await process.wait()
        except Exception:
            pass
        raise RuntimeError("ECv2 verifier timed out") from exc
    except OSError as exc:
        raise RuntimeError("ECv2 verifier is unavailable") from exc

    if process.returncode != 0:
        raise InvalidNotification("ECv2 signature verification or decryption failed")

    try:
        result = json.loads(stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidNotification("ECv2 verifier returned an invalid response") from exc
    if not isinstance(result, dict):
        raise InvalidNotification("Decrypted notification must be a JSON object")
    return result


def _parse_notification(
    notification: dict[str, Any], path_token_id: str
) -> tuple[str, str, datetime, str | None]:
    message_id = notification.get("messageId")
    token_id = notification.get("merchantTokenId")
    if not isinstance(message_id, str) or not message_id or len(message_id) > 256:
        raise InvalidNotification("Invalid messageId")
    if not isinstance(token_id, str) or not TOKEN_ID_PATTERN.fullmatch(token_id):
        raise InvalidNotification("Invalid merchantTokenId")
    if token_id != path_token_id:
        raise InvalidNotification("merchantTokenId does not match the URL path")
    if type(notification.get("apiVersion")) is not int or notification["apiVersion"] != 1:
        raise InvalidNotification("Unsupported API version")
    if type(notification.get("apiVersionMinor")) is not int:
        raise InvalidNotification("Invalid API minor version")

    timestamp_value = notification.get("timestamp")
    if not isinstance(timestamp_value, str):
        raise InvalidNotification("Invalid timestamp")
    try:
        timestamp = datetime.fromisoformat(timestamp_value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidNotification("Invalid timestamp") from exc
    if timestamp.tzinfo is None:
        raise InvalidNotification("Timestamp must include a timezone")

    card_update = notification.get("cardUpdateInfo")
    if not isinstance(card_update, dict):
        raise InvalidNotification("Missing cardUpdateInfo")
    token_state = card_update.get("tokenState")
    fpan_suffix = card_update.get("fpanSuffix")
    if token_state not in (None, "DISABLED"):
        raise InvalidNotification("Unsupported tokenState")
    if fpan_suffix is not None and (
        not isinstance(fpan_suffix, str) or not FPAN_SUFFIX_PATTERN.fullmatch(fpan_suffix)
    ):
        raise InvalidNotification("Invalid fpanSuffix")

    # Google documents fpanSuffix as an indication that the token is active.
    new_state = "DISABLED" if token_state == "DISABLED" else (
        "ACTIVE" if fpan_suffix is not None else None
    )
    return message_id, token_id, timestamp, new_state


def _validate_target_url(notification: dict[str, Any], path_token_id: str) -> None:
    template = os.getenv("GOOGLE_PAY_NOTIFICATION_URL_TEMPLATE", "").strip()
    if not template or "{merchantTokenId}" not in template:
        raise RuntimeError("Google Pay notification URL template is not configured")
    expected = template.replace("{merchantTokenId}", path_token_id)
    actual = notification.get("targetNotificationUrl")
    if not isinstance(actual, str) or actual != expected:
        raise InvalidTargetUrl("Notification target URL does not match configured endpoint")


async def apply_notification(
    notification: dict[str, Any], path_token_id: str, encrypted_payload: dict[str, Any]
) -> tuple[str, str]:
    """Apply one authenticated notification transactionally and idempotently."""
    message_id, token_id, timestamp, new_state = _parse_notification(
        notification, path_token_id
    )
    _validate_target_url(notification, path_token_id)
    dsn = os.getenv("DATABASE_URL")
    if not dsn:
        raise RuntimeError("Database is not configured")

    payload_hash = hashlib.sha256(
        json.dumps(encrypted_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    connection = None
    try:
        connection = await asyncpg.connect(
            dsn=dsn,
            ssl="require",
            timeout=3.0,
            command_timeout=5.0,
            statement_cache_size=0,
        )
        async with connection.transaction():
            inserted = await connection.fetchrow(
                """
                INSERT INTO gaihp_google_pay_notification_events
                    (message_id, merchant_token_id, notification_timestamp,
                     payload_sha256, response_status)
                VALUES ($1, $2, $3, $4, 'PROCESSING')
                ON CONFLICT (message_id) DO NOTHING
                RETURNING message_id
                """,
                message_id, token_id, timestamp, payload_hash,
            )
            if inserted is None:
                previous = await connection.fetchrow(
                    """
                    SELECT response_status
                    FROM gaihp_google_pay_notification_events
                    WHERE message_id = $1
                    """,
                    message_id,
                )
                return message_id, (
                    previous["response_status"] if previous else "SUCCESS"
                )

            token = await connection.fetchrow(
                """
                SELECT is_in_use, last_notification_timestamp
                FROM gaihp_google_pay_merchant_tokens
                WHERE merchant_token_id = $1
                FOR UPDATE
                """,
                token_id,
            )
            if token is None:
                status = "TOKEN_NOT_FOUND"
            elif not token["is_in_use"] and new_state != "ACTIVE":
                status = "TOKEN_NOT_IN_USE"
            else:
                latest = token["last_notification_timestamp"]
                if latest is None or timestamp > latest:
                    if new_state is None:
                        await connection.execute(
                            """
                            UPDATE gaihp_google_pay_merchant_tokens
                            SET last_notification_timestamp = $2,
                                last_message_id = $3,
                                updated_at = NOW()
                            WHERE merchant_token_id = $1
                            """,
                            token_id, timestamp, message_id,
                        )
                    else:
                        await connection.execute(
                            """
                            UPDATE gaihp_google_pay_merchant_tokens
                            SET token_state = $2,
                                is_in_use = ($2 = 'ACTIVE'),
                                last_notification_timestamp = $3,
                                last_message_id = $4,
                                updated_at = NOW()
                            WHERE merchant_token_id = $1
                            """,
                            token_id, new_state, timestamp, message_id,
                        )
                # Older notifications are acknowledged but never overwrite newer state.
                status = "SUCCESS"

            await connection.execute(
                """
                UPDATE gaihp_google_pay_notification_events
                SET response_status = $2, processed_at = NOW()
                WHERE message_id = $1
                """,
                message_id, status,
            )
            return message_id, status
    except Exception as exc:
        # Do not expose database hostnames, credentials, or SQL details to callers.
        raise RuntimeError("Notification persistence failed") from exc
    finally:
        if connection is not None:
            try:
                await connection.close()
            except Exception:
                pass


@router.post("/token/notification/{merchant_token_id}")
async def google_pay_token_notification(
    merchant_token_id: str, request: Request
) -> dict[str, str]:
    """Receive Google's encrypted Token Lifecycle Management notification."""
    if not TOKEN_ID_PATTERN.fullmatch(merchant_token_id):
        raise HTTPException(status_code=400, detail="Invalid token identifier")
    if not _configuration_ready():
        raise HTTPException(status_code=503, detail="Notification integration unavailable")

    body = await request.body()
    if len(body) > MAX_NOTIFICATION_BYTES:
        raise HTTPException(status_code=413, detail="Notification is too large")
    try:
        encrypted_payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON notification")
    if not isinstance(encrypted_payload, dict) or encrypted_payload.get("protocolVersion") != "ECv2":
        raise HTTPException(status_code=400, detail="Unsupported notification envelope")
    for field in ("signature", "intermediateSigningKey", "signedMessage"):
        if field not in encrypted_payload:
            raise HTTPException(status_code=400, detail="Incomplete notification envelope")

    try:
        decrypted = await decrypt_ecv2(encrypted_payload)
        message_id, status = await apply_notification(
            decrypted, merchant_token_id, encrypted_payload
        )
    except InvalidTargetUrl:
        # Google documents an authentication-style response for an incorrect target URL.
        raise HTTPException(status_code=401, detail="Invalid notification target")
    except InvalidNotification:
        raise HTTPException(status_code=400, detail="Notification verification failed")
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Notification processing unavailable")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid decrypted notification")

    return {"requestMessageId": message_id, "status": status}
