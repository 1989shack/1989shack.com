# Google Pay Token Lifecycle Management (ECv2)

**Service:** GAIHP Origin Core API  
**Staging source:** `1989shack/1989shack.com`  
**Staging branch:** `feature/gaihp-origin-core-phase1-20261228`  
**Render service:** `1989shack-gaihp-origin-core-staging`  
**Endpoint:** `POST /token/notification/{merchant_token_id}`

## Scope and safety boundary

The webhook receives Google Pay Token Lifecycle Management notifications, passes the exact encrypted ECv2 envelope to a loopback-only Java service using Google's official Tink `apps-paymentmethodtoken` library, validates the decrypted notification, and transactionally records token lifecycle state.

This is staging only. The feature branch must not be merged into production `main`, attached to the production Render service, or configured with production credentials as part of this work. Production service configuration, DNS, domains, databases, and secrets remain untouched.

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

## Render staging environment

Set these values only on the staging service, never in source control:

| Variable | Purpose |
|---|---|
| `GOOGLE_PAY_ENABLED` | `true` only after all staging configuration and migration are ready |
| `GOOGLE_PAY_MERCHANT_ID` | Google Pay merchant ID |
| `GOOGLE_PAY_PRIVATE_KEY_PKCS8` | Primary base64-encoded PKCS#8 EC private key |
| `GOOGLE_PAY_OLD_PRIVATE_KEY_PKCS8` | Optional previous key during rotation |
| `GOOGLE_PAY_ENVIRONMENT` | `TEST` for staging; `PRODUCTION` only with separate approval |
| `GOOGLE_PAY_NOTIFICATION_BASE_URL` | `https://one989shack-gaihp-origin-core-staging.onrender.com/token/notification` |
| `DATABASE_URL` | Dedicated non-production PostgreSQL connection string |

Use a Google TEST merchant and TEST signing-key set. The Java decryptor binds only to localhost and is not a public endpoint. Do not set production credentials on staging.

## Database migration

Review and apply `backend/migrations/20261231_google_pay_token_lifecycle.sql` only against an isolated staging database. It creates:

- `gaihp_google_pay_merchant_tokens`: token state, usage flag, and last accepted notification timestamp.
- `gaihp_google_pay_notification_events`: message-ID idempotency, response status, and encrypted-envelope SHA-256 digest.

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
