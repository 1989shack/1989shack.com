# GAIHP Origin Core — Phase 1

**Status:** Implemented on a feature branch; staging validation pending. This is an origin-core API foundation, not a declaration that the full GAIHP platform is production-ready.

## Phase 1 delivered

- Versioned public-safe platform inventory at `GET /api/v1/platform`.
- Machine-readable component catalog at `GET /api/v1/services`.
- Liveness at `GET /health` and `GET /api/v1/health`.
- Version metadata at `GET /api/v1/version`.
- Bounded, read-only PostgreSQL readiness probe using `SELECT 1` at `GET /ready` and `GET /api/v1/ready`.
- Readiness reports database connectivity separately from identity readiness and does not depend on a process-local user login. Identity readiness requires an operator confirmation fingerprint bound to the current Firebase project ID and Supabase URL; this acknowledgement is not proof of live token acceptance. Real-token staging validation remains a separate gate.
- Public catalog responses disclose no environment values, database URLs, credentials, or token material.
- CORS remains explicit-origin only, non-credentialed, and limited to read-only methods.

## Current integration truth

| Component | Phase 1 state |
| --- | --- |
| Origin Core API | Running API process and public catalog |
| Public web origin | Must be configured and independently verified |
| Supabase PostgreSQL | Read-only readiness probe implemented; connection configuration and successful live probe not yet verified |
| Firebase Authentication | Authoritative provider retained; server-side token verification not implemented |
| Control plane | Disabled pending identity verification, role lookup and audit contract |
| Business data APIs | Disabled pending schema and authorization review |
| Service orchestration | Not implemented |

## Environment contract

- `GAIHP_CORS_ORIGINS`: comma-separated exact HTTPS origins allowed to call the read-only API.
- `GAIHP_PUBLIC_ORIGIN`: canonical public web origin, for catalog reporting only.
- `GAIHP_ENVIRONMENT`: deployment environment label.
- `GAIHP_RELEASE`: immutable release identifier.
- `DATABASE_URL`: private PostgreSQL connection URL used only for the bounded readiness probe. Require TLS. Never put this value in the frontend, repository, logs, or chat.
- `FIREBASE_PROJECT_ID`: public project identifier only; presence does not imply that Firebase token verification or authorization is operational.

No schema migrations, table writes, user provisioning, role assignments, DNS changes, or production credentials are part of Phase 1.

## Acceptance gates before enabling protected operations

1. Verify the existing Firebase project and implement cryptographic ID-token verification (issuer, audience, expiry, signature, subject).
2. Verify Firebase third-party auth trust and the live Supabase role claim contract.
3. Enforce role-based authorization server-side and preserve the existing RLS model; never trust browser-supplied user or tenant identifiers.
4. Add an append-only audit contract for privileged actions.
5. Inventory the live schema and legacy PHP data access before designing any business API or migration.
6. Test staging end-to-end with least-privilege credentials and no production data writes.
7. Add operational telemetry, alerts, backup/restore evidence, and rollback procedures.
8. Attach the apex and www domains only after DNS authority, origin target, TLS, and canonical redirect values are verified.

## Security boundary

The public catalog is informational. It is not an admin API. No administrative action, private data read, role mutation, deployment operation, or business write is exposed by Phase 1. The existing PHP application and database are left unchanged.


## Google Pay Token Lifecycle integration

The existing GAIHP Origin Core API now includes a fail-closed Google Pay ECv2 Token Lifecycle notification route. Merchant-scoped token and notification metadata are stored in the private `gaihp_private` schema of the existing `1989SHACK` Supabase project. RLS is enabled and Data API access is revoked for `anon` and `authenticated`. Activation remains gated on a verified merchant ID, ECv2 private key, database connection, exact callback URL, trusted token enrollment, and a provider-signed TEST notification.
