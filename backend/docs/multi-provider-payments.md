# GAIHP payments foundation — integration and release gates

## Current implementation scope

This branch adds a provider-neutral API and private ledger foundation. It does not yet charge a payment method or settle funds. Merchant accounts start in `pending_review`; provider accounts start in `pending_verification`; payment intents are recorded as `requires_provider_setup`. Refunds are requests, not completed PSP refunds.

## API surface

- `GET /api/v1/payments/providers` — provider catalogue and readiness state.
- `POST /api/v1/merchants` / `GET /api/v1/merchants` — Firebase/Supabase-validated merchant registration and owner-scoped listing.
- `POST /api/v1/merchants/{merchant_id}/api-keys` — issue a one-time merchant API key; only its SHA-256 hash is stored.
- `POST /api/v1/merchants/{merchant_id}/provider-accounts` — record an account pending provider verification.
- `POST /api/v1/payments`, `GET /api/v1/payments/{payment_id}` — idempotent payment intent creation and status.
- `POST /api/v1/payments/{payment_id}/refunds` — record a refund request; no PSP refund is executed.
- `POST /api/v1/webhooks/{provider_code}` — generic HMAC-SHA256 partner envelope. This is not a substitute for native MTN, Orange, Stripe or other PSP signature adapters.

## Security and ledger invariants

- Payment data lives in the private `gaihp_private` schema, with RLS enabled and client roles denied.
- The backend database connection is server-side only. Never put `DATABASE_URL`, provider secrets or merchant API keys in browser/mobile code.
- Merchant API keys are shown once and stored only as SHA-256 hashes.
- Provider secrets are referenced by environment-variable name (for example `GAIHP_WEBHOOK_SECRET_PARTNER_A`); secret values never belong in database rows or source control.
- Webhook event IDs are unique per provider. Raw payloads are not stored; only a digest is kept.
- Payment intent creation uses a merchant-scoped idempotency key.
- No checkout is marked paid based on a browser redirect.
- Never retry an ambiguous payment through a second provider until the first provider's outcome is resolved.

## Provider adapters still required

Each live adapter must implement provider-native create/charge, status lookup, cancellation, refund, webhook signature verification and settlement report import. Implement and test adapters only against provider-issued sandbox credentials and written merchant onboarding approval.

Provider codes currently advertised by the foundation:
- `mtn_momo`
- `orange_money`
- `stripe` (conditional; the connected US account was not payment-ready at last read-only inspection).

The generic webhook endpoint is an integration contract for a partner that signs the exact raw JSON body with HMAC-SHA256. A production PSP adapter must verify that PSP's actual signature scheme and map its event into the canonical event model before applying state transitions. Do not configure a PSP to use this generic endpoint unless its official documentation explicitly supports that signature contract.

## Channel integration gates

### WooCommerce

The WooCommerce plugin is not installed because no WordPress site is connected to the authorized account. After the user connects the correct site, audit WooCommerce version, checkout blocks/classic checkout, HPOS compatibility, currency, tax/shipping calculation, existing gateway plugins and webhook reachability. Then build/install the plugin against this API. Do not mark orders paid until the backend returns a provider-verified `succeeded` state.

### Shopify

Shopify's Payments Apps API is a regulated payment-provider surface, not a normal Admin API mutation. A custom payment app requires Shopify Payments Apps program eligibility, provider authentication, review and merchant availability. Until approval and an available Liberia gateway are verified, do not represent this app as a checkout payment provider. For the connected store, inspect Settings → Payments and use only providers Shopify actually lists for Liberia.

### GAIHP web and mobile

All clients should create intents through the same API and poll/fetch canonical status. Keep secret material server-side. Enable wallet buttons only after the chosen PSP confirms merchant-country, currency and channel support.

## Deployment gates

- Apply the SQL migration only to an isolated non-production database first.
- Configure a dedicated staging `DATABASE_URL` and Firebase/Supabase identity trust.
- Add provider sandbox credentials through Render's secret environment controls, never source control.
- Implement provider-native adapters and automated tests for signature failures, duplicate/out-of-order events, idempotency, status transitions, refunds, and reconciliation.
- Run security review and CI; then obtain explicit human approval before production migration or deployment.
