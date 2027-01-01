# BuilderHub V1.2 marketplace data model — security-hardened proposal

**Status:** Draft for an isolated Supabase development branch. Not applied to production or staging.
**Identity:** Firebase project `shack-4649d`; Firebase ID tokens are forwarded to Supabase and validated by the existing third-party trust integration.
**Data boundary:** These tables are BuilderHub-specific. They do not reuse or expose `client_projects`, `profiles`, or other application-owned records.
**Runtime contract:** Public API routes use the Supabase publishable key without a bearer token. Owner and moderation routes forward the caller's Firebase bearer token. The API derives the owner UID from the validated token context.

## Proposed SQL

```sql
create schema if not exists private;

create table if not exists public.builderhub_projects (
  id uuid primary key default gen_random_uuid(),
  owner_firebase_uid text not null check (length(owner_firebase_uid) between 1 and 128),
  title text not null check (length(trim(title)) between 5 and 120),
  category text not null check (length(trim(category)) between 2 and 60),
  project_type text not null check (length(trim(project_type)) between 2 and 40),
  description text not null check (length(trim(description)) between 20 and 3000),
  location text not null check (length(trim(location)) between 2 and 120),
  budget numeric(14,2) not null check (budget > 0),
  currency text not null default 'USD' check (currency in ('USD','LRD')),
  start_date date,
  duration text not null check (length(trim(duration)) between 2 and 60),
  required_skills text[] not null default '{}',
  requirements text,
  status text not null default 'published'
    check (status in ('published','closed','removed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists builderhub_projects_public_created_idx
  on public.builderhub_projects (created_at desc)
  where status = 'published';
create index if not exists builderhub_projects_owner_created_idx
  on public.builderhub_projects (owner_firebase_uid, created_at desc);

alter table public.builderhub_projects enable row level security;

-- Remove Supabase's broad default table grants. Grant only the columns each
-- caller class needs. In particular, anon can never select owner_firebase_uid.
revoke all on table public.builderhub_projects from public, anon, authenticated;
grant select (
  id, title, category, project_type, description, location, budget, currency,
  start_date, duration, required_skills, requirements, status, created_at, updated_at
) on public.builderhub_projects to anon;
grant select (
  id, owner_firebase_uid, title, category, project_type, description, location,
  budget, currency, start_date, duration, required_skills, requirements,
  status, created_at, updated_at
) on public.builderhub_projects to authenticated;
grant insert (
  owner_firebase_uid, title, category, project_type, description, location,
  budget, currency, start_date, duration, required_skills, requirements
) on public.builderhub_projects to authenticated;
grant update (
  title, category, project_type, description, location, budget, currency,
  start_date, duration, required_skills, requirements, status
) on public.builderhub_projects to authenticated;

create policy builderhub_projects_public_read
  on public.builderhub_projects for select to anon
  using (status = 'published');

-- Authenticated direct table reads are owner/staff scoped only. Public browsing
-- uses the anon role and the safe column grant above.
create policy builderhub_projects_authenticated_read
  on public.builderhub_projects for select to authenticated
  using (
    (select private.is_firebase_identity())
    and (
      owner_firebase_uid = (select auth.jwt() ->> 'sub')
      or exists (
        select 1 from public.user_roles r
        where r.firebase_uid = (select auth.jwt() ->> 'sub')
          and r.role in ('admin','platform_operator')
      )
    )
  );

create policy builderhub_projects_owner_insert
  on public.builderhub_projects for insert to authenticated
  with check (
    (select private.is_firebase_identity())
    and owner_firebase_uid = (select auth.jwt() ->> 'sub')
  );

create policy builderhub_projects_owner_update
  on public.builderhub_projects for update to authenticated
  using (
    (select private.is_firebase_identity())
    and owner_firebase_uid = (select auth.jwt() ->> 'sub')
  )
  with check (
    (select private.is_firebase_identity())
    and owner_firebase_uid = (select auth.jwt() ->> 'sub')
  );

create policy builderhub_projects_staff_update
  on public.builderhub_projects for update to authenticated
  using (
    (select private.is_firebase_identity())
    and exists (
      select 1 from public.user_roles r
      where r.firebase_uid = (select auth.jwt() ->> 'sub')
        and r.role in ('admin','platform_operator')
    )
  )
  with check (
    (select private.is_firebase_identity())
    and exists (
      select 1 from public.user_roles r
      where r.firebase_uid = (select auth.jwt() ->> 'sub')
        and r.role in ('admin','platform_operator')
    )
  );

-- Status is the moderation boundary. Column grants alone cannot distinguish
-- owner updates from moderator updates, so a database trigger enforces the role
-- check even for direct PostgREST calls and records every status transition.
create table if not exists private.builderhub_moderation_audit (
  id uuid primary key default gen_random_uuid(),
  project_id uuid not null references public.builderhub_projects(id) on delete restrict,
  actor_firebase_uid text not null,
  previous_status text not null,
  new_status text not null,
  created_at timestamptz not null default now()
);
revoke all on table private.builderhub_moderation_audit from public, anon, authenticated;

create or replace function private.is_builderhub_moderator()
returns boolean
language sql
stable
security definer
set search_path to ''
set row_security to 'off'
as $function$
  select private.is_firebase_identity()
    and exists (
      select 1 from public.user_roles r
      where r.firebase_uid = (select auth.jwt() ->> 'sub')
        and r.role in ('admin','platform_operator')
    );
$function$;
revoke all on function private.is_builderhub_moderator() from public, anon, authenticated;

create or replace function private.guard_builderhub_project_status()
returns trigger
language plpgsql
security definer
set search_path to ''
set row_security to 'off'
as $function$
begin
  if new.status is distinct from old.status then
    if not private.is_builderhub_moderator() then
      raise exception 'Only an assigned BuilderHub moderator may change project status.'
        using errcode = '42501';
    end if;

    insert into private.builderhub_moderation_audit (
      project_id, actor_firebase_uid, previous_status, new_status
    )
    values (
      new.id, (select auth.jwt() ->> 'sub'), old.status, new.status
    );
  end if;
  return new;
end;
$function$;
revoke all on function private.guard_builderhub_project_status() from public, anon, authenticated;

drop trigger if exists builderhub_project_status_guard on public.builderhub_projects;
create trigger builderhub_project_status_guard
before update of status on public.builderhub_projects
for each row execute function private.guard_builderhub_project_status();


create table if not exists public.builderhub_profiles (
  id uuid primary key default gen_random_uuid(),
  firebase_uid text not null unique check (length(firebase_uid) between 1 and 128),
  account_type text not null check (account_type in ('builder','client')),
  display_name text not null check (length(trim(display_name)) between 2 and 100),
  bio text check (bio is null or length(bio) <= 1200),
  location text check (location is null or length(location) <= 120),
  skills text[] not null default '{}',
  portfolio_url text check (portfolio_url is null or length(portfolio_url) <= 500),
  avatar_url text check (avatar_url is null or length(avatar_url) <= 500),
  is_public boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists builderhub_profiles_public_builders_idx
  on public.builderhub_profiles (updated_at desc)
  where account_type = 'builder' and is_public = true;

alter table public.builderhub_profiles enable row level security;

revoke all on table public.builderhub_profiles from public, anon, authenticated;
grant select (
  id, account_type, display_name, bio, location, skills,
  portfolio_url, avatar_url, is_public, updated_at
) on public.builderhub_profiles to anon;
grant select (
  id, firebase_uid, account_type, display_name, bio, location, skills,
  portfolio_url, avatar_url, is_public, updated_at
) on public.builderhub_profiles to authenticated;
grant insert (
  firebase_uid, account_type, display_name, bio, location, skills,
  portfolio_url, avatar_url, is_public
) on public.builderhub_profiles to authenticated;
grant update (
  firebase_uid, account_type, display_name, bio, location, skills,
  portfolio_url, avatar_url, is_public
) on public.builderhub_profiles to authenticated;

create policy builderhub_profiles_public_read
  on public.builderhub_profiles for select to anon
  using (account_type = 'builder' and is_public = true);

create policy builderhub_profiles_authenticated_read
  on public.builderhub_profiles for select to authenticated
  using (
    (select private.is_firebase_identity())
    and (
      firebase_uid = (select auth.jwt() ->> 'sub')
      or exists (
        select 1 from public.user_roles r
        where r.firebase_uid = (select auth.jwt() ->> 'sub')
          and r.role in ('admin','platform_operator')
      )
    )
  );

create policy builderhub_profiles_owner_insert
  on public.builderhub_profiles for insert to authenticated
  with check (
    (select private.is_firebase_identity())
    and firebase_uid = (select auth.jwt() ->> 'sub')
  );

create or replace function private.touch_builderhub_updated_at()
returns trigger
language plpgsql
set search_path to ''
as $function$
begin
  new.updated_at = now();
  return new;
end;
$function$;
revoke all on function private.touch_builderhub_updated_at() from public, anon, authenticated;

drop trigger if exists builderhub_projects_touch_updated_at on public.builderhub_projects;
create trigger builderhub_projects_touch_updated_at
before update on public.builderhub_projects
for each row execute function private.touch_builderhub_updated_at();

drop trigger if exists builderhub_profiles_touch_updated_at on public.builderhub_profiles;
create trigger builderhub_profiles_touch_updated_at
before update on public.builderhub_profiles
for each row execute function private.touch_builderhub_updated_at();

create policy builderhub_profiles_owner_update
  on public.builderhub_profiles for update to authenticated
  using (
    (select private.is_firebase_identity())
    and firebase_uid = (select auth.jwt() ->> 'sub')
  )
  with check (
    (select private.is_firebase_identity())
    and firebase_uid = (select auth.jwt() ->> 'sub')
  );
```

## Security and rollout notes

- Public project and builder detail endpoints omit `owner_firebase_uid` and `firebase_uid` from both the Supabase projection and the API response allowlist. Regression tests deliberately inject those fields into a mocked upstream response and assert that they do not leave the API.
- Public visitors read only published projects and public builder profiles through the `anon` role. Column-level grants prevent direct PostgREST reads of Firebase UIDs.
- Authenticated direct reads are owner/staff scoped. Only the caller's own Firebase UID is readable to an ordinary authenticated user; public discovery is performed through the anonymous public-read route.
- Owners can create and edit their own project content. The database owns the initial status default; clients cannot set an arbitrary status during creation.
- Owners cannot change project moderation status. A database trigger rejects status transitions unless the Firebase identity maps to an assigned `admin` or `platform_operator` role, and writes an internal audit row. Support and AI-agent roles are not moderators.
- The moderation audit table and trigger functions are in the non-exposed `private` schema and have no direct grants to `anon` or `authenticated`.
- The current API default is immediate publication (`published`). This proposal preserves that existing behavior; if the product owner wants pre-publication approval, a separate product decision is required to add a `pending_review` state and change the default.
- No contact email, phone number, or private client contact details are exposed in public projections.
- No foreign key to `public.profiles` is used because Firebase sign-up does not yet guarantee that a corresponding shared profile row has been provisioned.
- Apply this SQL only to an explicitly approved, separately priced Supabase development branch first. Verify actual database privileges, RLS, trigger behavior, and real-token API access there before proposing any production migration.
- Required live tests: anon cannot select either Firebase UID column; an authenticated user can read only their own UID and rows; a user cannot alter project status via direct PostgREST; a staff moderator can change status; the moderation audit row records the exact actor and transition; a non-staff role (including support and ai_agent) is denied.
