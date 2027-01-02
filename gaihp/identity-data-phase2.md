# GAIHP Identity and Data Boundary — Phase 2

**Status:** Implemented in the merged API baseline; staging integration validation pending.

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
- Readiness is independent of any user's login session. It remains fail-closed until the operator supplies a configuration-bound confirmation fingerprint and the Data API probe succeeds. The fingerprint is an operator acknowledgement, not proof that Firebase tokens are accepted.
- No user, role, profile, business record, or schema is created or modified.

## Required Render configuration

- `SUPABASE_URL=https://qghpxfmyoypqkkqrfwjl.supabase.co`
- `SUPABASE_PUBLISHABLE_KEY`: the active project's publishable key, stored as an environment variable (not in source control).
- `FIREBASE_PROJECT_ID=shack-4649d`
- `FIREBASE_SUPABASE_TRUST_CONFIGURED_FINGERPRINT`: SHA-256 hex digest of the exact UTF-8 string `FIREBASE_PROJECT_ID + "\\n" + SUPABASE_URL` (with the URL normalized without a trailing slash). Set only after an operator has independently checked the Firebase third-party trust configuration. Recompute whenever either value changes. This binds the acknowledgement to the current configuration; it does not validate the integration or replace real-token testing.

The publishable key is intended for API-client use. It is not a service-role credential. The backend must forward Firebase tokens, not substitute a service-role key.

## Remaining identity gates

1. Independently confirm the Supabase Third-Party Auth integration for Firebase project `shack-4649d` is enabled in Authentication settings.
2. Confirm Firebase ID tokens contain the required custom claim `role: authenticated`. The current live role table has no rows, and no admin account is provisioned.
3. Only after step 1, set `FIREBASE_SUPABASE_TRUST_CONFIGURED_FINGERPRINT` to the documented fingerprint for the exact Firebase project ID and Supabase URL. The readiness response will say `operator_confirmed_for_current_configuration`; it does not mean a real token has passed.
4. Obtain a real Firebase test session in staging and verify `/api/v1/identity/me` returns only the matching caller's data.
5. Verify a customer token is denied control-plane access and an explicitly owner-provisioned platform operator can pass the access check.
6. Only after these tests and an owner-approved role grant should authenticated admin routes or business-data workflows be enabled.

## Supabase documentation reviewed

- Firebase third-party authentication guide: https://supabase.com/docs/guides/auth/third-party/firebase-auth
- The current Supabase changelog was checked before implementation; no Firebase-specific breaking change affecting this design was identified in the current entries.

No schema changes, user provisioning, role assignment, or production data writes are part of Phase 2.
