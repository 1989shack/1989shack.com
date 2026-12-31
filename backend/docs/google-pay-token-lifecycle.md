# Google Pay Token Lifecycle Management (ECv2)

**Service:** GAIHP Origin Core API  
**Staging source:** \`1989shack/1989shack.com\`  
**Staging branch:** \`feature/gaihp-origin-core-phase1-20261228\`  
**Render service:** \`1989shack-gaihp-origin-core-staging\`  
**Endpoint shape:** \`POST /token/notification/{merchant_token_id}\`

## Scope and safety boundary

This integration receives Google Pay Token Lifecycle Management (LCM) notifications, verifies and decrypts the ECv2 envelope with Google's official Tink \`apps-paymentmethodtoken\` Java library, validates the decrypted request, and transactionally records token lifecycle state.

It is staged only. Do not merge this branch into \`main\`, attach it to the production service, change DNS, or deploy production credentials as part of this work. The connected Render staging service tracks this branch and auto-deploys commits.

No private keys, decrypted notification bodies, PAN, cryptograms, or raw encrypted payloads are committed or stored.

## Processing sequence

1. Enforce a 64 KiB request-body limit and require \`protocolVersion=ECv2\`.
2. Invoke the Java Tink verifier. It fetches Google's test or production root signing keys, verifies the intermediate signing key and notification signature, then decrypts the payload.
3. Validate \`messageId\`, API version, timestamp, token ID, and exact \`targetNotificationUrl\`.
4. Require the path token ID to equal the decrypted \`merchantTokenId\`.
5. Insert an idempotency/audit record using \`messageId\`; do not persist the raw payload.
6. Lock the merchant-token row and apply only a newer timestamp. An older notification is acknowledged without overwriting newer state.
7. Return the Google response shape:
   
   \`\`\`json
   {
     "requestMessageId": "message-id-from-request",
     "status": "SUCCESS"
   }
   \`\`\`

Supported response statuses are \`SUCCESS\`, \`TOKEN_NOT_IN_USE\`, and \`TOKEN_NOT_FOUND\`.

An invalid target URL returns HTTP 401. Invalid payloads return HTTP 400. Temporary verifier/database/configuration failures return HTTP 503 so the sender can retry.

## Staging configuration

Configure these values only on the Render staging service. Never commit them.

| Variable | Purpose |
|---|---|
| \`GOOGLE_PAY_MERCHANT_ID\` | Google Pay merchant ID used as Tink recipient ID \`merchant:{id}\` |
| \`GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64\` | Primary PKCS#8 EC private key, base64 encoded |
| \`GOOGLE_PAY_ECV2_PRIVATE_KEY_PKCS8_BASE64_SECONDARY\` | Optional previous key during rotation |
| \`GOOGLE_PAY_ECV2_ENV\` | \`TEST\` for staging; \`PRODUCTION\` only after separate approval |
| \`GOOGLE_PAY_NOTIFICATION_URL_TEMPLATE\` | Exact URL template, e.g. \`https://one989shack-gaihp-origin-core-staging.onrender.com/token/notification/{merchantTokenId}\` |
| \`DATABASE_URL\` | Dedicated non-production PostgreSQL connection string |

The staging service should use Google's TEST signing-key set and a test merchant encryption key. Do not set production credentials on staging.

## Database migration

Review and apply \`backend/migrations/20261231_google_pay_token_lifecycle.sql\` only against an isolated staging database. The migration creates:

- \`gaihp_google_pay_merchant_tokens\`: merchant token state and last accepted notification timestamp.
- \`gaihp_google_pay_notification_events\`: idempotency and audit metadata, including a SHA-256 hash of the encrypted envelope.

The token table must be populated by the trusted merchant-token enrollment/creation flow before LCM notifications arrive. Unknown IDs are acknowledged with \`TOKEN_NOT_FOUND\`. The migration is not automatically executed by the webhook or container startup.

## Key handling

Google's Tink helper expects base64-encoded PKCS#8 private keys. Keep keys in Render's secret environment configuration. During key rotation, configure the new key as primary and the old key as secondary until the overlap period is complete. Rotate the registered Google Pay public key and remove the old private key only after the provider's required overlap window.

## Validation

The test suite covers configuration fail-closed behavior, successful response shape, target URL mismatch, path/token mismatch, non-ECv2 envelopes, body-size limits, and token-state parsing.

CI builds the Java verifier and runs the Python tests. A successful container build is not proof that a live Google-signed test notification decrypts correctly; complete the provider TEST-mode notification flow before considering staging acceptance.

## Known integration boundary

This API persists GAIHP's canonical Google Pay token lifecycle state. Existing checkout/MIT authorization code must consult \`gaihp_google_pay_merchant_tokens.is_in_use\` and \`token_state\` before attempting a transaction. No such payment authorization path was present in the inspected FastAPI Origin Core API, so this webhook does not claim to modify a separate legacy payment processor's token store.

## Official references

- [Google Pay Token Lifecycle Management](https://developers.google.com/pay-wallet/products/payments/pay-api/android/reference/token-lifecycle-management)
- [Google Pay ECv2 Payment Data Cryptography](https://developers.google.com/pay-wallet/products/payments/pay-api/android/guides/integrate/additional-features/payment-data-cryptography)
- [Google Tink paymentmethodtoken implementation](https://github.com/google/tink/tree/master/apps/paymentmethodtoken)

