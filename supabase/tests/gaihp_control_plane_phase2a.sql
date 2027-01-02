-- GAIHP Phase 2A control-plane and RLS tests.
-- RUN ONLY against an isolated Supabase development branch.
-- All fixture rows are rolled back at the end. Do not run on production.

begin;

insert into public.user_roles (firebase_uid, role, granted_by)
values
  ('synthetic-gaihp-operator', 'platform_operator', 'phase2a-test'),
  ('synthetic-gaihp-customer', 'customer', 'phase2a-test')
on conflict (firebase_uid, role) do nothing;

insert into gaihp.service_instances
  (slug, name, provider, environment, status, metadata)
values
  ('test-control-plane-service', 'Test Control Plane Service', 'test', 'staging', 'unknown', '{}'::jsonb)
on conflict (slug) do nothing;

set local role authenticated;

select set_config(
  'request.jwt.claims',
  '{"sub":"synthetic-gaihp-operator","iss":"https://securetoken.google.com/shack-4649d","aud":"shack-4649d","role":"authenticated"}',
  true
);

do $test$
declare
  v_snapshot jsonb;
  v_first jsonb;
  v_second jsonb;
begin
  v_snapshot := public.gaihp_control_plane_snapshot();
  if not (v_snapshot ? 'service_instances') then
    raise exception 'Snapshot did not return service_instances.';
  end if;
  if not (v_snapshot->'service_instances' @> '[{"slug":"test-control-plane-service"}]'::jsonb) then
    raise exception 'Operator cannot see the registered test service.';
  end if;

  v_first := public.gaihp_request_deployment(
    'test-control-plane-service','staging','test-1.0','manual',null,
    'Phase 2A RLS test','phase2a-idempotency-key-0001'
  );
  if v_first->>'status' <> 'queued' or v_first->>'dispatch_state' <> 'queued_for_worker' then
    raise exception 'Deployment request was not queued safely.';
  end if;

  v_second := public.gaihp_request_deployment(
    'test-control-plane-service','staging','test-1.0','manual',null,
    'Phase 2A RLS test','phase2a-idempotency-key-0001'
  );
  if v_second->>'deployment_id' <> v_first->>'deployment_id' then
    raise exception 'Idempotent retry created a second deployment request.';
  end if;

  if (select count(*) from public.user_roles where firebase_uid='synthetic-gaihp-customer') <> 0 then
    raise exception 'user_roles self-only RLS exposed another user role.';
  end if;

  begin
    insert into gaihp.service_instances (slug,name,provider,environment,status)
    values ('unauthorized-direct-write','Unauthorized','test','staging','unknown');
    raise exception 'Authenticated role unexpectedly has direct service registry write access.';
  exception when insufficient_privilege then
    null;
  end;

  begin
    perform public.gaihp_request_deployment(
      'test-control-plane-service','production','test-1.0','manual',null,
      'Production must be blocked','phase2a-production-block-key-001'
    );
    raise exception 'Production deployment request unexpectedly succeeded.';
  exception when invalid_parameter_value then
    null;
  end;
end;
$test$;

select set_config(
  'request.jwt.claims',
  '{"sub":"synthetic-gaihp-customer","iss":"https://securetoken.google.com/shack-4649d","aud":"shack-4649d","role":"authenticated"}',
  true
);

do $test$
begin
  if (select count(*) from gaihp.service_instances) <> 0 then
    raise exception 'Non-staff user can read GAIHP service registry rows.';
  end if;

  begin
    perform public.gaihp_control_plane_snapshot();
    raise exception 'Non-staff user unexpectedly accessed the control-plane snapshot.';
  exception when insufficient_privilege then
    null;
  end;

  begin
    perform public.gaihp_request_deployment(
      'test-control-plane-service','staging','test-1.0','manual',null,
      'Customer must be blocked','phase2a-customer-request-key-01'
    );
    raise exception 'Non-staff user unexpectedly queued a deployment.';
  exception when insufficient_privilege then
    null;
  end;
end;
$test$;

rollback;
