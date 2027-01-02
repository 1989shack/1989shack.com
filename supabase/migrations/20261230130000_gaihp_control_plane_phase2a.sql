-- GAIHP Origin Core Phase 2A: audited control-plane snapshot and staging request queue.
-- Apply only to an isolated Supabase development branch after reviewing the diff.
-- This migration does not invoke Render/Vercel or change production infrastructure.

alter table gaihp.deployments
  add column if not exists idempotency_key text;

create unique index if not exists gaihp_deployments_idempotency_key_uidx
  on gaihp.deployments (idempotency_key);

create table if not exists gaihp.audit_events (
  id uuid primary key default gen_random_uuid(),
  actor_firebase_uid text not null,
  actor_role text not null check (actor_role in ('admin','platform_operator')),
  action text not null,
  target_type text not null,
  target_id uuid references gaihp.deployments(id) on delete restrict,
  environment text check (environment in ('development','staging','production')),
  request_key text not null unique,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

alter table gaihp.audit_events enable row level security;
revoke all on table gaihp.audit_events from public, anon, authenticated;
grant select on table gaihp.audit_events to authenticated;

create or replace function private.is_gaihp_operator()
returns boolean
language sql
stable
security definer
set search_path to ''
set row_security to 'off'
as $function$
  select private.is_firebase_identity()
    and exists (
      select 1
      from public.user_roles r
      where r.firebase_uid = (select auth.jwt() ->> 'sub')
        and r.role in ('admin','platform_operator')
    );
$function$;
revoke all on function private.is_gaihp_operator() from public, anon, authenticated;

drop policy if exists gaihp_audit_events_operator_read on gaihp.audit_events;
create policy gaihp_audit_events_operator_read
  on gaihp.audit_events
  for select
  to authenticated
  using ((select private.is_gaihp_operator()));

-- Seed only services observed in the connected Render inventory on 2026-12-30.
-- Unknown health is deliberately recorded as 'unknown'; a live deploy is not
-- automatically treated as a successful end-to-end health check.
insert into gaihp.service_instances
  (slug, name, provider, environment, status, endpoint_url, health_url, metadata)
values
  ('gaihp-api-production', 'GAIHP Origin Core API', 'Render', 'production', 'unknown',
   'https://one989shack-gaihp-api.onrender.com', 'https://one989shack-gaihp-api.onrender.com/health',
   jsonb_build_object('render_service_id','srv-dcov1uss728c73afqhtg','repo','1989shack/1989shack.com','branch','main','plan','free','observed_at','2026-12-30')),
  ('gaihp-web-production', 'GAIHP Production Web', 'Render', 'production', 'unknown',
   'https://one989shack-gaihp-production.onrender.com', null,
   jsonb_build_object('render_service_id','srv-dcov31uk1f9s73d3c3rg','repo','1989shack/1989shack.com','branch','main','observed_at','2026-12-30')),
  ('gaihp-public-web', 'GAIHP Public Web', 'Render', 'production', 'unknown',
   'https://one989shack-gaihp-public.onrender.com', null,
   jsonb_build_object('render_service_id','srv-dcov22dckfvc73a2nsng','repo','1989shack/1989shack.com','branch','launch/gaihp-production-frontend-20261228','observed_at','2026-12-30')),
  ('gaihp-origin-core-staging', 'GAIHP Origin Core API Staging', 'Render', 'staging', 'unknown',
   'https://one989shack-gaihp-origin-core-staging.onrender.com', 'https://one989shack-gaihp-origin-core-staging.onrender.com/health',
   jsonb_build_object('render_service_id','srv-dcovbbrtqb8s7397fjbg','repo','1989shack/1989shack.com','branch','feature/gaihp-origin-core-phase1-20261228','plan','free','observed_at','2026-12-30')),
  ('gaihp-identity-staging', 'GAIHP Identity Staging', 'Render', 'staging', 'unknown',
   'https://one989shack-gaihp-identity-staging.onrender.com', 'https://one989shack-gaihp-identity-staging.onrender.com/health',
   jsonb_build_object('render_service_id','srv-dcovemcs728c73ah9dcg','repo','1989shack/1989shack.com','branch','feature/gaihp-identity-data-boundary-20261228','plan','free','observed_at','2026-12-30')),
  ('gaihp-signin-staging', 'GAIHP Sign-in Staging', 'Render', 'staging', 'unknown',
   'https://one989shack-gaihp-signin-staging.onrender.com', null,
   jsonb_build_object('render_service_id','srv-dcovhkd6e07s73c7rhkg','repo','1989shack/1989shack.com','branch','feature/gaihp-firebase-signin-gate-20261228','observed_at','2026-12-30')),
  ('gaihp-origin-core-web-staging', 'GAIHP Origin Core Web Staging', 'Render', 'staging', 'unknown',
   'https://one989shack-gaihp-origin-core-web-staging.onrender.com', null,
   jsonb_build_object('render_service_id','srv-dcovcbec6qcc739k74h0','repo','1989shack/1989shack.com','branch','feature/gaihp-live-platform-catalog-ui-20261228','observed_at','2026-12-30')),
  ('builderhub-v12-staging', 'BuilderHub V1.2 Staging', 'Render', 'staging', 'healthy',
   'https://builderhub-v12-staging.onrender.com', 'https://builderhub-v12-staging.onrender.com/health',
   jsonb_build_object('render_service_id','srv-dcpdk94s728c73brk6s0','repo','1989shack/BuilderHub','branch','feature/builderhub-v1.2-marketplace','plan','free','observed_at','2026-12-30','health_check','Render deployment live')),
  ('builderhub-production', 'BuilderHub Production', 'Render', 'production', 'unknown',
   'https://builderhub.onrender.com', null,
   jsonb_build_object('render_service_id','srv-dc0p4ess728c73av4hk0','repo','1989shack/BuilderHub','branch','main','observed_at','2026-12-30')),
  ('builderhub-origin-api', 'BuilderHub Origin API', 'Render', 'production', 'unknown',
   'https://builderhub-origin.onrender.com', 'https://builderhub-origin.onrender.com/health',
   jsonb_build_object('render_service_id','srv-dcpd7ndckfvc73bdkdg0','repo','1989shack/BuilderHub','branch','main','plan','free','observed_at','2026-12-30'))
on conflict (slug) do nothing;

insert into gaihp.infrastructure_resources
  (resource_key, name, provider, resource_type, region, status, currency, metadata)
values
  ('supabase-1989shack', '1989SHACK Supabase PostgreSQL', 'Supabase', 'postgresql', 'eu-west-1', 'healthy', 'USD',
   jsonb_build_object('project_ref','qghpxfmyoypqkkqrfwjl','engine','PostgreSQL 17','observed_at','2026-12-30')),
  ('firebase-shack-4649d', '1989SHACK Firebase Authentication', 'Firebase', 'identity_provider', null, 'unknown', 'USD',
   jsonb_build_object('project_id','shack-4649d','third_party_trust_verified',false,'observed_at','2026-12-30')),
  ('render-gaihp-api', 'GAIHP Origin Core API Hosting', 'Render', 'web_service', 'frankfurt', 'unknown', 'USD',
   jsonb_build_object('service_id','srv-dcov1uss728c73afqhtg','plan','free','instances',1,'observed_at','2026-12-30')),
  ('dns-1989shack-com', '1989shack.com DNS Zone', 'Aruba/Technorail', 'dns_zone', null, 'unknown', 'USD',
   jsonb_build_object('authoritative_zone_access_verified',false,'observed_at','2026-12-30'))
on conflict (resource_key) do nothing;

insert into gaihp.domains
  (domain_name, registrar, dns_provider, status, nameservers, records, metadata)
values
  ('1989shack.com', 'Aruba/Technorail', 'Aruba/Technorail', 'unknown', '[]'::jsonb, '[]'::jsonb,
   jsonb_build_object('dns_zone_access_verified',false,'last_observed_nameservers_date','2026-12-17','observed_at','2026-12-30'))
on conflict (domain_name) do nothing;

create or replace function public.gaihp_control_plane_snapshot()
returns jsonb
language plpgsql
stable
security definer
set search_path to ''
set row_security to 'off'
as $function$
begin
  if not private.is_gaihp_operator() then
    raise exception 'An assigned GAIHP admin or platform_operator role is required.'
      using errcode = '42501';
  end if;

  return jsonb_build_object(
    'service_instances',
      coalesce((
        select jsonb_agg(to_jsonb(s) order by s.environment, s.slug)
        from (
          select id, slug, name, provider, environment, status,
                 endpoint_url, health_url, last_checked_at, updated_at
          from gaihp.service_instances
          order by environment, slug
          limit 100
        ) s
      ), '[]'::jsonb),
    'infrastructure_resources',
      coalesce((
        select jsonb_agg(to_jsonb(r) order by r.provider, r.resource_key)
        from (
          select id, resource_key, name, provider, resource_type, region,
                 status, monthly_cost, currency, last_checked_at, updated_at
          from gaihp.infrastructure_resources
          order by provider, resource_key
          limit 100
        ) r
      ), '[]'::jsonb),
    'deployments',
      coalesce((
        select jsonb_agg(to_jsonb(d) order by d.created_at desc)
        from (
          select id, service_slug, version, environment, status, source,
                 commit_sha, commit_message, initiated_by, rollback_of,
                 started_at, finished_at, created_at
          from gaihp.deployments
          order by created_at desc
          limit 100
        ) d
      ), '[]'::jsonb),
    'domains',
      coalesce((
        select jsonb_agg(to_jsonb(d) order by d.domain_name)
        from (
          select id, domain_name, registrar, dns_provider, status,
                 expires_at, auto_renew, nameservers, last_checked_at, updated_at
          from gaihp.domains
          order by domain_name
          limit 100
        ) d
      ), '[]'::jsonb),
    'audit_events',
      coalesce((
        select jsonb_agg(to_jsonb(a) order by a.created_at desc)
        from (
          select id, actor_firebase_uid, actor_role, action, target_type,
                 target_id, environment, request_key, metadata, created_at
          from gaihp.audit_events
          order by created_at desc
          limit 100
        ) a
      ), '[]'::jsonb),
    'orchestration', jsonb_build_object(
      'request_queue_enabled', true,
      'worker_enabled', false,
      'external_dispatch_enabled', false,
      'production_deployments_allowed', false
    )
  );
end;
$function$;
revoke all on function public.gaihp_control_plane_snapshot() from public, anon, authenticated;
grant execute on function public.gaihp_control_plane_snapshot() to authenticated;

create or replace function public.gaihp_request_deployment(
  p_service_slug text,
  p_environment text,
  p_version text,
  p_source text,
  p_commit_sha text,
  p_commit_message text,
  p_idempotency_key text
)
returns jsonb
language plpgsql
security definer
set search_path to ''
set row_security to 'off'
as $function$
declare
  v_actor text;
  v_actor_role text;
  v_service_id uuid;
  v_deployment_id uuid;
begin
  if not private.is_gaihp_operator() then
    raise exception 'An assigned GAIHP admin or platform_operator role is required.'
      using errcode = '42501';
  end if;

  v_actor := (select auth.jwt() ->> 'sub');
  select r.role into v_actor_role
  from public.user_roles r
  where r.firebase_uid = v_actor
    and r.role in ('admin','platform_operator')
  order by case when r.role = 'admin' then 0 else 1 end
  limit 1;

  if p_environment not in ('development','staging') then
    raise exception 'Only development and staging deployment requests are enabled in Phase 2A.'
      using errcode = '22023';
  end if;
  if p_service_slug is null or p_service_slug !~ '^[a-z0-9][a-z0-9-]{1,63}$' then
    raise exception 'Invalid service slug.' using errcode = '22023';
  end if;
  if p_source not in ('github','render','vercel','manual') then
    raise exception 'Unsupported deployment source.' using errcode = '22023';
  end if;
  if p_idempotency_key is null or length(p_idempotency_key) not between 16 and 128
     or p_idempotency_key !~ '^[A-Za-z0-9._:-]+$' then
    raise exception 'A valid idempotency key is required.' using errcode = '22023';
  end if;
  if p_version is not null and length(p_version) > 64 then
    raise exception 'Version is too long.' using errcode = '22023';
  end if;
  if p_commit_sha is not null and p_commit_sha !~ '^[0-9a-f]{7,40}$' then
    raise exception 'Invalid commit SHA.' using errcode = '22023';
  end if;
  if p_commit_message is not null and length(p_commit_message) > 240 then
    raise exception 'Commit message is too long.' using errcode = '22023';
  end if;

  select s.id into v_service_id
  from gaihp.service_instances s
  where s.slug = p_service_slug
    and s.environment = p_environment
    and s.status in ('healthy','unknown')
  limit 1;

  if v_service_id is null then
    raise exception 'Service is not registered for the requested environment or is not deployable.'
      using errcode = '22023';
  end if;

  insert into gaihp.deployments (
    service_id, service_slug, version, environment, status, source,
    commit_sha, commit_message, initiated_by, idempotency_key
  )
  values (
    v_service_id, p_service_slug, p_version, p_environment, 'queued', p_source,
    p_commit_sha, p_commit_message, v_actor, p_idempotency_key
  )
  on conflict (idempotency_key) do nothing
  returning id into v_deployment_id;

  if v_deployment_id is null then
    select d.id into v_deployment_id
    from gaihp.deployments d
    where d.idempotency_key = p_idempotency_key;
    return jsonb_build_object(
      'deployment_id', v_deployment_id,
      'status', 'already_queued',
      'dispatch_state', 'queued_for_worker',
      'idempotency_key', p_idempotency_key
    );
  end if;

  insert into gaihp.audit_events (
    actor_firebase_uid, actor_role, action, target_type, target_id,
    environment, request_key, metadata
  )
  values (
    v_actor, v_actor_role, 'deployment.requested', 'deployment',
    v_deployment_id, p_environment, p_idempotency_key,
    jsonb_build_object(
      'service_slug', p_service_slug,
      'source', p_source,
      'version', p_version,
      'commit_sha', p_commit_sha
    )
  );

  return jsonb_build_object(
    'deployment_id', v_deployment_id,
    'status', 'queued',
    'dispatch_state', 'queued_for_worker',
    'idempotency_key', p_idempotency_key
  );
end;
$function$;
revoke all on function public.gaihp_request_deployment(text,text,text,text,text,text,text) from public, anon, authenticated;
grant execute on function public.gaihp_request_deployment(text,text,text,text,text,text,text) to authenticated;
