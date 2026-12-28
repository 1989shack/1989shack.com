# BuilderHub V1.2 marketplace data model — review proposal

**Status:** Draft for the dedicated Supabase development branch. Not applied to production or staging.
**Identity:** Firebase project `shack-4649d`; Firebase ID tokens are forwarded to Supabase and validated by the existing third-party trust integration.
**Data boundary:** These tables are BuilderHub-specific. They do not reuse or expose `client_projects`, `profiles`, or other application-owned records.

## Proposed SQL

```sql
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
grant select on public.builderhub_projects to anon, authenticated;
grant insert, update on public.builderhub_projects to authenticated;

create policy builderhub_projects_public_read
  on public.builderhub_projects for select to anon
  using (status = 'published');

create policy builderhub_projects_authenticated_read
  on public.builderhub_projects for select to authenticated
  using (
    (select private.is_firebase_identity())
    and (
      status = 'published'
      or owner_firebase_uid = (select auth.jwt() ->> 'sub')
      or exists (select 1 from public.user_roles r where r.firebase_uid = (select auth.jwt() ->> 'sub') and r.role in ('admin','platform_operator'))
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
    and exists (select 1 from public.user_roles r where r.firebase_uid = (select auth.jwt() ->> 'sub') and r.role in ('admin','platform_operator'))
  )
  with check (
    (select private.is_firebase_identity())
    and exists (select 1 from public.user_roles r where r.firebase_uid = (select auth.jwt() ->> 'sub') and r.role in ('admin','platform_operator'))
  );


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
grant select on public.builderhub_profiles to anon, authenticated;
grant insert, update on public.builderhub_profiles to authenticated;

create policy builderhub_profiles_public_read
  on public.builderhub_profiles for select to anon
  using (account_type = 'builder' and is_public = true);

create policy builderhub_profiles_authenticated_read
  on public.builderhub_profiles for select to authenticated
  using (
    (select private.is_firebase_identity())
    and (
      firebase_uid = (select auth.jwt() ->> 'sub')
      or (account_type = 'builder' and is_public = true)

    )
  );

create policy builderhub_profiles_owner_insert
  on public.builderhub_profiles for insert to authenticated
  with check (
    (select private.is_firebase_identity())
    and firebase_uid = (select auth.jwt() ->> 'sub')
  );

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

- Public visitors can read only published projects and public builder profiles.
- Signed-in users can create and update only their own rows; ownership is derived from the Firebase token subject, never accepted from browser input.
- Administrative moderation is restricted to users with the `admin` or `platform_operator` role. Support and AI-agent roles do not receive moderation privileges; no role is created or assigned by this proposal.
- No contact email, phone number, or private client contact details are exposed in the public listing projection.
- No foreign key to `public.profiles` is used because Firebase sign-up does not yet guarantee that a corresponding shared profile row has been provisioned.
- Apply this SQL only to the separately priced development branch first. Verify the actual RLS policies and API tests there before proposing a production migration.
