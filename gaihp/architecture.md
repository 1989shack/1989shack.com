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

## Live Supabase verification — 2026-12-27

Read-only inspection of the active Supabase project corrected the earlier repository-only assumption about the role schema.

- Active project: `1989SHACK`, ref `qghpxfmyoypqkkqrfwjl`, region `eu-west-1`, Postgres 17.11.
- The live schema contains `public.profiles`, `public.community_profiles`, and `public.user_roles`. All three have RLS enabled. `user_roles` contains the expected `firebase_uid` and `role` columns and restricts role values to customer, support, admin, platform_operator, and ai_agent.
- `user_roles` currently has zero rows. Its only verified policy is self-select for the authenticated Firebase UID. No administrator is currently assigned in this table, so the PHP admin page correctly fails closed for everyone until an owner-approved role assignment exists.
- The live migration history includes the Firebase identity foundation, RLS hardening, community schema, GAIHP control-plane schema, and HR employee identity/audit migrations. The separate V12 draft baseline in this repository is not the source of truth for the currently active schema.
- Critical security finding: `public.posts`, `public.post_likes`, and `public.comments` have RLS disabled and no policies. Supabase's security issue check classifies all three as critical. Do not enable RLS alone without approved policies; that would block all current Data API access. Define public-read, author-write, and moderation access first.
- Firebase third-party authentication is the intended identity model. The live project’s Firebase third-party integration and the required `role: authenticated` custom claim were not verified in this read-only check. Supabase’s current Firebase guide requires the project integration, a valid Firebase ID token, and the authenticated role claim before Data API requests can use RLS.
- The PHP container preview is healthy at `/frontend/health.php`, but no database credentials were configured. Database-dependent PHP routes and real Firebase-to-Supabase requests have not yet been tested.

No Supabase SQL, roles, policies, users, secrets, or data were changed.

Source: Supabase project inventory, table metadata, migration history, `information_schema.columns`, `pg_policies`, and security issue checks; Supabase Firebase Auth guide, checked 2026-12-27.

## Legacy PHP data-model mismatch — 2026-12-27

Read-only review of the four legacy business pages (`academy.php`, `motors.php`,
`origin.php`, and `shop.php`) found SQLite-style `AUTOINCREMENT` DDL and
integer `user_id` assumptions. The shared `db.php` connects to PostgreSQL and
also attempts to create a password-based `users` table, while the active
Supabase project uses Firebase UID-based `profiles` and `community_profiles`.
The live schema currently has no `courses`, `lessons`, `enrollments`,
`motors`, `suppliers`, `origin_products`, `orders`, or `order_items`
tables. Those legacy pages are therefore not integrated with the active schema.

The PHP preview service has `GAIHP_PREVIEW_SAFE_MODE=true`. In that preview,
`db.php` returns a clear HTTP 503 migration notice before any legacy DDL or
business query executes. The production environment flag was not changed.
Before enabling these routes, prepare and approve a PostgreSQL migration and
Firebase UID-based ownership model for the required business tables. Do not
introduce a second password-based user table.

This means the PHP container itself is live and healthy, but the Academy,
Motors, Origin Core and Shop workflows are not yet functionally integrated.
