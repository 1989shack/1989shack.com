# Google Pay Token Lifecycle Management (ECv2)

**Service:** GAIHP Origin Core API  
**Runtime source:** `1989shack/1989shack.com`  
**Integration branch:** `feature/google-pay-tlm-1989shack-20261231`  
**Render service:** `1989shack-gaihp-api`  
**Endpoint:** `POST /token/notification/{merchant_token_id}`

## Scope and safety boundary

The webhook receives Google Pay Token Lifecycle Management notifications, passes the exact encrypted ECv2 envelope to a loopback-only Java service using Google's official Tink `apps-paymentmethodtoken` library, validates the decrypted notification, and transactionally records token lifecycle state.

This integration targets the existing shared Supabase project `1989SHACK` and the existing GAIHP Origin Core API. The receiver remains fail-closed until the merchant ID, ECv2 key, database connection, and exact notification URL are configured and verified. No replacement project or paid resource is introduced.

No private keys, decrypted notification bodies, PAN, cryptograms, or raw encrypted payloads are committed or stored.

## Processing sequence

1. Enforce JSON content type and a 64 KiB request-body limit; require `protocolVersion=ECv2`.
2. Pass the original encrypted envelope to the loopback-only Java decryptor at `127.0.0.1:18080`. Tink verifies Google's intermediate signing key and notification signature before decrypting.
3. Validate message ID, API version, timestamp, merchant token ID, and exact `targetNotificationUrl`.
4. Require the path token ID to match the decrypted merchant token ID.
5. Record the message ID and SHA-256 digest of the encrypted envelope for idempotency/audit. Do not store the raw payload.
6. Lock the merchant-token row and apply only newer timestamps; stale notifications cannot overwrite newer token state.
7. Return `{"requestMessageId":"<messageId>","status":"SUCCESS"}`.

Supported response statuses: `SUCCESS`, `TOKEN_NOT_IN_USE`, `TOKEN_NOT_FOUND`. Invalid target URL returns HTTP 401; invalid payload returns HTTP 400; temporary verifier/database/configuration failure returns HTTP 503.

## Existing GAIHP API runtime configuration

Set these values only in the existing GAIHP API service's secret environment settings, never in source control:

| Variable | Purpose |
|---|---|
| `GOOGLE_PAY_ENABLED` | `true` only after all staging configuration and migration are ready |
| `GOOGLE_PAY_MERCHANT_ID` | Google Pay merchant ID |
| `GOOGLE_PAY_PRIVATE_KEY_PKCS8` | Primary base64-encoded PKCS#8 EC private key |
| `GOOGLE_PAY_OLD_PRIVATE_KEY_PKCS8` | Optional previous key during rotation |
| `GOOGLE_PAY_ENVIRONMENT` | `TEST` for staging; `PRODUCTION` only with separate approval |
| `GOOGLE_PAY_NOTIFICATION_BASE_URL` | `https://one989shack-gaihp-api.onrender.com/token/notification` |
| `DATABASE_URL` | Existing `1989SHACK` PostgreSQL connection string, stored as a Render secret |

Use a Google TEST merchant and TEST signing-key set. The Java decryptor binds only to localhost and is not a public endpoint. Do not set production credentials on staging.

## Existing 1989SHACK database migration

Apply `backend/migrations/20261231_google_pay_token_lifecycle.sql` only to the existing `1989SHACK` project after the reviewed migration is committed. It creates a private `gaihp_private` schema, enables RLS, and revokes Data API access from `anon` and `authenticated`. It creates:

- `gaihp_private.gaihp_google_pay_merchant_tokens`: token state, usage flag, and last accepted notification timestamp.
- `gaihp_private.gaihp_google_pay_notification_events`: message-ID idempotency, response status, and encrypted-envelope SHA-256 digest.

The token table must be populated by the trusted merchant-token enrollment flow. Unknown token IDs return `TOKEN_NOT_FOUND`. The migration is not automatically run by the webhook or container startup.

## Key handling

Keep PKCS#8 private keys in Render's secret environment configuration. During rotation, set the new key as primary and the previous key as `GOOGLE_PAY_OLD_PRIVATE_KEY_PKCS8` until the provider overlap window ends. Remove the previous key only after that window.

## Acceptance gates

- Python tests and Maven Tink decryptor build pass.
- Latest Render staging deploy is live and `/health` returns HTTP 200.
- Migration is applied only to a confirmed isolated staging database.
- TEST-only credentials and notification base URL are configured.
- A real Google Pay TEST-mode notification verifies/decrypts and returns the expected HTTP 200 response.
- Duplicate delivery, stale timestamps, unknown tokens, and disabled-token behavior are verified.
- No key material or raw payload appears in logs.

A successful build alone does not prove that a real provider-signed notification works.

## Known integration boundary

The inspected FastAPI API did not contain a checkout/MIT authorization path. Any such path must consult `gaihp_google_pay_merchant_tokens.is_in_use` and `token_state` before using a merchant token. This webhook does not claim to have updated a separate legacy payment processor.

## Official references

- [Google Pay Token Lifecycle Management](https://developers.google.com/pay-wallet/products/payments/pay-api/android/reference/token-lifecycle-management)
- [Google Pay ECv2 Payment Data Cryptography](https://developers.google.com/pay-wallet/products/payments/pay-api/android/guides/integrate/additional-features/payment-data-cryptography)
- [Google Tink paymentmethodtoken](https://github.com/google/tink/tree/master/apps/paymentmethodtoken)


## Merchant scoping and private schema hardening — 2026-12-31

Both lifecycle tables are scoped by `merchant_id`; the runtime uses the configured Google Pay Merchant ID for all reads and writes. Tables live in the non-exposed `gaihp_private` schema, have RLS enabled, and explicitly revoke grants from `PUBLIC`, `anon`, and `authenticated`. The webhook stores only event metadata and the SHA-256 digest of the encrypted envelope. The token enrollment path remains a separate prerequisite; no token rows are seeded by this migration.


## Security remediation — 2027-01-01

The follow-up remediation is isolated on branch `fix/google-pay-tlm-security-remediation-20270101`. It does not edit or replay the already-applied production migration.

- Event idempotency now targets the composite key `(merchant_id, message_id)`.
- Request bodies are consumed as bounded ASGI stream chunks; an oversized Content-Length is rejected before reading.
- PostgreSQL connections use a bounded asyncpg pool and a validating TLS context rather than `ssl=require`.
- Google key-fetch I/O failures are returned as retryable HTTP 503; invalid signatures/decryption remain HTTP 400. Java normalizes the environment and merchant ID consistently and exposes a loopback health endpoint.
- Previously ineligible event records (`TOKEN_NOT_FOUND`, `TOKEN_NOT_IN_USE`) are reevaluated on redelivery. Google lifecycle state/timestamp updates are recorded for known tokens even when the merchant-owned `is_in_use` flag is false.
- Equal-timestamp events are ordered deterministically by message ID.
- API readiness now probes the Java verifier when Google Pay is configured; general liveness remains separate.

### Provider-schema review corrections

Google's published LCM schema explicitly names the timestamp field `timestamp`, not `notificationTimestamp`. It documents `DISABLED` as the only explicit `tokenState`; an omitted state with `fpanSuffix` indicates an active token. Therefore the earlier timestamp-field and `SUSPENDED` findings are not valid provider requirements and must not be “fixed” by changing the wire schema or database constraint. See [Google's LCM reference](https://developers.google.com/pay-wallet/products/payments/pay-api/android/reference/token-lifecycle-management).

### Remaining acceptance gates

Python tests, Java/Maven build, independent human review, deployment verification, and a provider-signed Google Pay TEST notification are still required. Google Pay remains disabled until separately authorized prerequisites are met.
