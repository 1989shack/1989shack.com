# GAIHP Architecture — Public Overview

**Version:** 0.1.0  
**Status:** Foundation implementation; integration and production release pending.

## Service boundaries

| Layer | Technology | Current role | Deployment target |
| --- | --- | --- | --- |
| Web experience | React + Vite | Public GAIHP application shell | Vercel |
| Existing member application | PHP | Existing member, shop, academy, streams and motors pages | PHP-compatible host |
| Service API | Python + FastAPI | Versioned API diagnostics and future service contracts | Render |
| Identity | Firebase in current PHP login flow | Existing sign-in provider | Firebase |
| Data | Supabase/PostgreSQL references in existing code | Existing profile/data integration | Supabase |

The React, PHP and Python applications are parts of one platform, not competing implementations.

## Request flow

1. Browsers load the React experience from the web deployment.
2. React calls the Python service through an explicitly configured `VITE_API_BASE_URL`.
3. PHP remains a separate application until the identity and session hand-off contract is designed and tested.
4. The Python service does not currently read or write Supabase.
5. No database migration or external-service write is performed by this foundation release.

## API contract

- `GET /health`: process liveness.
- `GET /api/v1/health`: versioned service health.
- `GET /api/v1/version`: service and release metadata.
- `GET /ready` and `GET /api/v1/ready`: fail closed until a verified database adapter and connectivity probe exist.

CORS is disabled unless `GAIHP_CORS_ORIGINS` contains an explicit comma-separated origin allowlist. The API does not enable credentialed cross-origin requests.

## Security and integration gates

- Do not expose secrets in this repository or in chat.
- Do not treat a browser-supplied tenant ID or user ID as proof of identity.
- Do not connect Firebase sessions to Supabase or the Python API until token verification and authorization are implemented server-side.
- Replace the legacy PHP admin identity check before enabling administrative operations.
- Validate the current Supabase schema against the PHP profile queries before any migration.
- Keep preview deployments separate from production; production publication and DNS require separate owner approval.

## Versioning

- Web application package version: `0.1.0`.
- Python API version: `0.1.0`.
- Changes are developed on feature branches and validated by GitHub Actions before review.

## PHP authorization status

The legacy PHP admin page has been changed to fail closed unless the signed-in
Firebase UID has an `admin` role in `public.user_roles`. The checked-in V12
fresh-baseline migration does not create that table, and the repository does
not yet establish an approved role-provisioning migration. Consequently, admin
access remains unavailable until the owner reviews and approves the role
schema. No database changes were applied as part of this preview foundation.

## Legacy control-plane screen

The former root `index.html` control-plane UI is preserved at
`/control-plane-legacy.html` and linked through `/control-plane.html`.
It expects administrative API routes that are not yet implemented in the
FastAPI service. Treat it as a reference screen only; no control-plane action
should be considered functional until its API contracts, authentication,
authorization and audit trail are implemented and tested.
