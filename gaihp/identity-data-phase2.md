# GAIHP Identity and Data Boundary — Phase 2

**Status:** Implemented on a feature branch; staging integration validation pending.

## Verified live foundation

- Supabase project: `1989SHACK`, project ref `qghpxfmyoypqkkqrfwjl`, PostgreSQL 17.11, region `eu-west-1`.
- Firebase project ID: `shack-4649d`, independently read from the live `private.is_firebase_identity()` function. This is an identifier, not a credential.
- The live Supabase RLS policy checks the Firebase issuer `https://securetoken.google.com/shack-4649d`, audience `shack-4649d`, and non-empty `sub`.
- `public.profiles`, `public.user_roles`, and `public.service_catalog` have RLS enabled. The live `user_roles` self-select policy only exposes the caller's own role rows.
- Read-only counts showed zero rows in `profiles`, `community_profiles`, `user_roles`, and `service_catalog`. No administrator role is currently assigned.
- Current Render PHP environment exposes only a `DATABASE_URL` key; it does not have `FIREBASE_WEB_API_KEY`. The origin API currently has no Supabase or Firebase settings. Do not copy the PHP database URL into the API service or reuse a privileged database credential.

## Implementation

- Use Supabase's hosted Firebase third-party authentication validation by forwarding the caller's Firebase ID token to the Supabase Data API.
- Use only the Supabase publishable key, never `service_role` or a secret key.
- `GET /api/v1/identity/me` requests only the caller's profile and role rows. Supabase RLS enforces self-only access.
- `GET /api/v1/control-plane/access` performs a read-only role check for `admin` or `platform_operator`. It does not perform administrative actions.
- The database readiness probe uses a bounded read-only request to `public.service_catalog`, whose live public-read policy only exposes rows with `published = true`.
- Readiness remains fail-closed until a real Firebase session has been accepted by Supabase and the Data API probe succeeds.
- No user, role, profile, business record, or schema is created or modified.

## Required Render configuration

- `SUPABASE_URL=https://qghpxfmyoypqkkqrfwjl.supabase.co`
- `SUPABASE_PUBLISHABLE_KEY`: the active project's publishable key, stored as an environment variable (not in source control).
- `FIREBASE_PROJECT_ID=shack-4649d`

The publishable key is intended for API-client use. It is not a service-role credential. The backend must forward Firebase tokens, not substitute a service-role key.

## Remaining identity gates

1. Confirm the Supabase Third-Party Auth integration for Firebase project `shack-4649d` is enabled in Authentication settings.
2. Confirm Firebase ID tokens contain the required custom claim `role: authenticated`. The current live role table has no rows, and no admin account is provisioned.
3. Obtain a real Firebase test session and verify `/api/v1/identity/me` returns only the matching caller's data.
4. Verify a customer token is denied control-plane access and an explicitly owner-provisioned platform operator can pass the access check.
5. Only after these tests and an owner-approved role grant should authenticated admin routes or business-data workflows be enabled.

## Supabase documentation reviewed

- Firebase third-party authentication guide: https://supabase.com/docs/guides/auth/third-party/firebase-auth
- The current Supabase changelog was checked before implementation; no Firebase-specific breaking change affecting this design was identified in the current entries.

No schema changes, user provisioning, role assignment, or production data writes are part of Phase 2.
