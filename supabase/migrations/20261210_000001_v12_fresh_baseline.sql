
/*
===============================================================================
BLOOD BROTHER — BUILDERHUB / SUPABASE
V12 FRESH BASELINE — Apply to empty DB only.
REVIEW ONLY — NO COMMIT — NO DEPLOYMENT

OWNER: 1989SHACK-GAIH / Liberia Car Factory
AUTHORITY: Martin M Sheriff

IMPORTANT:
- This file is a fresh-baseline migration, not an upgrade from v11.
- Parts A, B and C form ONE SQL file and ONE transaction.
- Do not execute Part A by itself.
- Do not add IF NOT EXISTS to hide partial installation.
- The empty-database guard below must fail if any protected table exists.
- If a migration attempt fails, PostgreSQL rolls back the transaction.
  Restore/verify the database state before any fresh attempt.
- Supabase project name/ref: TODO: NEED FROM OWNER.
- GitHub repository names/URLs: TODO: NEED FROM OWNER.
- GitLab mirror: TODO: NOT CONFIGURED.

ASSUMPTIONS — A1 THROUGH A8
A1. Target database is PostgreSQL 16.x.
A2. This is a fresh baseline applied only to an empty target database.
A3. UUID primary keys are generated with gen_random_uuid().
A4. Email identity uses citext; user email is unique within a tenant.
A5. Audit sequence numbers are BIGINT values allocated under the shared
    tenant advisory transaction lock; no sequence object is required.
A6. Audit hash values are lowercase 64-character SHA-256 hex strings.
    Canonical serialization is defined by canonical_audit_hash in Part B.
A7. Runtime tenant GUC values are row filters, NOT authentication.
    The trusted application server must derive tenant identity from a
    validated server-side session, never from client-supplied tenant input.
A8. Function-owner roles are NOLOGIN, non-superuser, NOBYPASSRLS and
    must not be assumable by runtime roles. Runtime roles receive only
    the explicitly granted capabilities in Part C.

PASSWORD-HASH POLICY — V12 FINAL
- Argon2id PHC only. No bcrypt or alternate password-hash format.
- Exact version: v=19.
- PHC shape:
  $argon2id$v=19$m=<MEM>,t=<TIME>,p=<PAR>$<salt-b64>$<hash-b64>
- m: 19456 through 262144 inclusive.
- t: 2 through 10 inclusive.
- p: 1 through 4 inclusive.
- Each numeric parameter must be validated as decimal digits before casting.
- Salt and hash must be non-empty valid base64.
- bcrypt ($2a$, $2b$, $2y$) must raise:
  'bcrypt not accepted in v12, use Argon2id'
- Other malformed formats must raise:
  'invalid password hash format'
- These checks are input hygiene only. They do NOT prove that a hash is
  authentic or that a password matches it.
- Actual password hashing is performed by the application / Supabase Auth.
- No Supabase Auth configuration is inferred or invented here.

THREAT MODEL
- app.tenant_id, app.verify_tenant_id and app.checkpoint_tenant_id are
  RLS row filters, not authentication credentials.
- A compromised origin_app SQL session can set app.tenant_id to another
  tenant and read rows permitted by that tenant filter. This is a known
  boundary, not database-enforced tenant authentication.
- origin_provision compromise permits tenant provisioning and checkpoint
  advancement only to a matching committed audit head. It must not permit
  arbitrary audit-row mutation or direct history deletion.
- Audit records are evidence, not the sole detection mechanism.
- Alerting and independent operational monitoring are required.
- No secrets, passwords, tokens, service_role keys or credentials belong
  in this migration or in chat.

CANONICAL ACTIONS — EXACT NINE
1. tenant.provisioned
2. auth.login
3. auth.logout
4. auth.session_expired
5. user.created
6. user.updated
7. user.suspended
8. session.created
9. session.revoked

CALLER CONTRACTS
- verify_audit_chain must be called in a REPEATABLE READ transaction.
- update_checkpoint runs in a separate transaction after the audit append
  transaction has committed.
- Database passwords are supplied only through environment variables or
  managed secret stores; never hardcoded in this file.
- No real MoMo payment processing is performed by this migration.

===============================================================================
PART A — ROLES, SCHEMAS, TABLES, RLS AND POLICIES
===============================================================================
*/

BEGIN;

/*
Fresh-baseline guard.
Fail closed if any protected table already exists, whether empty or populated.
This is intentionally not an idempotent migration.
*/
DO $guard$
DECLARE
    v_existing text;
BEGIN
    SELECT string_agg(format('%I.%I', n.nspname, c.relname), ', ')
      INTO v_existing
      FROM pg_class AS c
      JOIN pg_namespace AS n ON n.oid = c.relnamespace
     WHERE n.nspname IN ('public', 'origin_private')
       AND c.relkind IN ('r', 'p')
       AND c.relname IN (
           'tenants',
           'users',
           'sessions',
           'audit_logs',
           'audit_checkpoints'
       );

    IF v_existing IS NOT NULL THEN
        RAISE EXCEPTION
            'v12 fresh-baseline guard failed; protected table(s) already exist: %',
            v_existing;
    END IF;
END
$guard$;

/*
Extensions.
*/
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;

/*
The declared architecture names TEN roles, not eleven:
  3 runtime LOGIN roles
  5 function-owner NOLOGIN roles
  1 migration-owner NOLOGIN role
  1 test NOLOGIN role

No eleventh role is invented.
*/
DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_app') THEN
        CREATE ROLE origin_app LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_auth') THEN
        CREATE ROLE origin_auth LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_provision') THEN
        CREATE ROLE origin_provision LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_fn_audit') THEN
        CREATE ROLE origin_fn_audit NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_fn_prov') THEN
        CREATE ROLE origin_fn_prov NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_fn_auth') THEN
        CREATE ROLE origin_fn_auth NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_fn_verify') THEN
        CREATE ROLE origin_fn_verify NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_checkpoint') THEN
        CREATE ROLE origin_checkpoint NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_migrate') THEN
        CREATE ROLE origin_migrate NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'origin_test') THEN
        CREATE ROLE origin_test NOLOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
    END IF;
END
$roles$;

/*
Existing role names are not silently trusted. Normalize and assert their
security attributes. LOGIN is reserved for the three runtime service roles.
No passwords are assigned here.
*/
ALTER ROLE origin_app LOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_auth LOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_provision LOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;

ALTER ROLE origin_fn_audit NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_fn_prov NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_fn_auth NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_fn_verify NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_checkpoint NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_migrate NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;
ALTER ROLE origin_test NOLOGIN
    NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
    NOREPLICATION NOBYPASSRLS;

/*
Schemas.
*/
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM
    origin_app,
    origin_auth,
    origin_provision,
    origin_fn_audit,
    origin_fn_prov,
    origin_fn_auth,
    origin_fn_verify,
    origin_checkpoint,
    origin_migrate,
    origin_test;

GRANT USAGE ON SCHEMA public TO
    origin_app,
    origin_auth,
    origin_provision,
    origin_fn_audit,
    origin_fn_prov,
    origin_fn_auth,
    origin_fn_verify,
    origin_checkpoint,
    origin_test;

CREATE SCHEMA origin_private AUTHORIZATION origin_migrate;
REVOKE ALL ON SCHEMA origin_private FROM PUBLIC;
GRANT USAGE ON SCHEMA origin_private TO
    origin_app,
    origin_auth,
    origin_provision,
    origin_fn_audit,
    origin_fn_prov,
    origin_fn_auth,
    origin_fn_verify,
    origin_checkpoint,
    origin_test;

/*
No runtime role or test role receives schema CREATE.
*/
REVOKE CREATE ON SCHEMA origin_private FROM PUBLIC;
REVOKE CREATE ON SCHEMA origin_private FROM
    origin_app,
    origin_auth,
    origin_provision,
    origin_fn_audit,
    origin_fn_prov,
    origin_fn_auth,
    origin_fn_verify,
    origin_checkpoint,
    origin_test;

/*
Default privileges: future objects created by origin_migrate in either
application schema must not become PUBLIC/runtime-accessible by default.
The catalog tests in Part C inspect ACL grantees via aclexplode(), not text.
*/
ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA public
    REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA public
    REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA public
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA origin_private
    REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA origin_private
    REVOKE ALL ON SEQUENCES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE origin_migrate IN SCHEMA origin_private
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

/*
===============================================================================
TABLES — FIVE TABLES
===============================================================================
*/

SET ROLE origin_migrate;

CREATE TABLE public.tenants (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name        text NOT NULL CHECK (length(btrim(name)) > 0),
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE public.users (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id     uuid NOT NULL REFERENCES public.tenants(id),
    email         citext NOT NULL,
    password_hash text NOT NULL,
    status        text NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active', 'suspended')),
    created_at    timestamptz NOT NULL DEFAULT clock_timestamp(),

    CONSTRAINT users_tenant_id_id_uk UNIQUE (tenant_id, id),
    CONSTRAINT users_tenant_email_uk UNIQUE (tenant_id, email)
);

CREATE TABLE public.sessions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id   uuid NOT NULL,
    user_id     uuid NOT NULL,
    token_hash  text NOT NULL UNIQUE,
    expires_at  timestamptz NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),

    CONSTRAINT sessions_user_tenant_fk
        FOREIGN KEY (tenant_id, user_id)
        REFERENCES public.users (tenant_id, id)
);

CREATE INDEX sessions_tenant_user_idx
    ON public.sessions (tenant_id, user_id);

CREATE TABLE public.audit_logs (
    tenant_id             uuid NOT NULL REFERENCES public.tenants(id),
    seq                   bigint NOT NULL CHECK (seq > 0),
    audit_id              uuid NOT NULL DEFAULT gen_random_uuid(),
    actor_user_id         uuid NOT NULL,
    actor_email_snapshot  citext NOT NULL,
    action                text NOT NULL
                          CHECK (action ~ '^[a-z0-9_.:-]{1,64}$'),
    entity_type           text NOT NULL
                          CHECK (entity_type IN ('tenant', 'user', 'session')),
    entity_id             uuid,
    metadata              jsonb NOT NULL DEFAULT '{}'::jsonb
                          CHECK (jsonb_typeof(metadata) = 'object'),
    prev_hash             text NOT NULL,
    curr_hash             text NOT NULL
                          CHECK (curr_hash ~ '^[0-9a-f]{64}$'),
    canonical_version     integer NOT NULL DEFAULT 1
                          CHECK (canonical_version = 1),
    created_at            timestamptz NOT NULL DEFAULT clock_timestamp(),

    CONSTRAINT audit_logs_tenant_seq_pk PRIMARY KEY (tenant_id, seq),
    CONSTRAINT audit_logs_audit_id_uk UNIQUE (audit_id),
    CONSTRAINT audit_logs_actor_tenant_fk
        FOREIGN KEY (tenant_id, actor_user_id)
        REFERENCES public.users (tenant_id, id),
    CONSTRAINT audit_logs_prev_hash_format_ck CHECK (
        (seq = 1 AND prev_hash = '')
        OR
        (seq > 1 AND prev_hash ~ '^[0-9a-f]{64}$')
    )
);

CREATE INDEX audit_logs_tenant_created_idx
    ON public.audit_logs (tenant_id, created_at);

CREATE TABLE public.audit_checkpoints (
    tenant_id    uuid PRIMARY KEY REFERENCES public.tenants(id),
    head_seq     bigint NOT NULL CHECK (head_seq > 0),
    head_hash    text NOT NULL CHECK (head_hash ~ '^[0-9a-f]{64}$'),
    updated_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);

/*
Ownership:
- Migration owner owns the four core data tables.
- origin_checkpoint owns only audit_checkpoints.
*/
ALTER TABLE public.tenants OWNER TO origin_migrate;
ALTER TABLE public.users OWNER TO origin_migrate;
ALTER TABLE public.sessions OWNER TO origin_migrate;
ALTER TABLE public.audit_logs OWNER TO origin_migrate;
ALTER TABLE public.audit_checkpoints OWNER TO origin_checkpoint;

/*
RLS is enabled and forced on all five tables.
*/
ALTER TABLE public.tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenants FORCE ROW LEVEL SECURITY;

ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.users FORCE ROW LEVEL SECURITY;

ALTER TABLE public.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sessions FORCE ROW LEVEL SECURITY;

ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs FORCE ROW LEVEL SECURITY;

ALTER TABLE public.audit_checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_checkpoints FORCE ROW LEVEL SECURITY;

/*
===============================================================================
RLS POLICIES

Tenant GUC policies are filters, not authentication.
The policy names below are stable allowlist names for the catalog/test review.

Broad internal USING(true) policies are restricted to NOLOGIN function-owner
roles. Their safety depends on role isolation, SECURITY DEFINER ownership,
minimal table privileges, no role membership, and no runtime SET ROLE path.
===============================================================================
*/

/* tenants: runtime tenant-scoped SELECT */
CREATE POLICY tenants_app_select
    ON public.tenants
    FOR SELECT TO origin_app
    USING (
        id::text = nullif(current_setting('app.tenant_id', true), '')
    );

/* users: runtime tenant-scoped SELECT */
CREATE POLICY users_app_select
    ON public.users
    FOR SELECT TO origin_app
    USING (
        tenant_id::text = nullif(current_setting('app.tenant_id', true), '')
    );

/* users: authentication helper SELECT, scoped by session-derived tenant */
CREATE POLICY users_auth_select
    ON public.users
    FOR SELECT TO origin_fn_auth
    USING (
        tenant_id::text = nullif(current_setting('app.tenant_id', true), '')
    );

/* sessions: runtime tenant-scoped SELECT */
CREATE POLICY sessions_app_select
    ON public.sessions
    FOR SELECT TO origin_app
    USING (
        tenant_id::text = nullif(current_setting('app.tenant_id', true), '')
    );

/* sessions: authentication helper SELECT, tenant-scoped */
CREATE POLICY sessions_auth_select
    ON public.sessions
    FOR SELECT TO origin_fn_auth
    USING (
        tenant_id::text = nullif(current_setting('app.tenant_id', true), '')
    );

/* audit_logs: internal writer SELECT/INSERT policies */
CREATE POLICY audit_logs_fn_audit_select
    ON public.audit_logs
    FOR SELECT TO origin_fn_audit
    USING (true);

CREATE POLICY audit_logs_fn_audit_insert
    ON public.audit_logs
    FOR INSERT TO origin_fn_audit
    WITH CHECK (true);

/* provisioning helper may read tenants/users and insert new tenant/admin */
CREATE POLICY tenants_fn_prov_select
    ON public.tenants
    FOR SELECT TO origin_fn_prov
    USING (true);

CREATE POLICY tenants_fn_prov_insert
    ON public.tenants
    FOR INSERT TO origin_fn_prov
    WITH CHECK (true);

CREATE POLICY users_fn_prov_select
    ON public.users
    FOR SELECT TO origin_fn_prov
    USING (true);

CREATE POLICY users_fn_prov_insert
    ON public.users
    FOR INSERT TO origin_fn_prov
    WITH CHECK (true);

/* Audit verifier reads rows only for its explicitly selected tenant. */
CREATE POLICY audit_logs_fn_verify_select
    ON public.audit_logs
    FOR SELECT TO origin_fn_verify
    USING (
        tenant_id::text = nullif(current_setting('app.verify_tenant_id', true), '')
    );

/*
Checkpoint updater reads committed audit head under its own tenant GUC.
It cannot INSERT/UPDATE audit_logs.
*/
CREATE POLICY audit_logs_checkpoint_select
    ON public.audit_logs
    FOR SELECT TO origin_checkpoint
    USING (
        tenant_id::text = nullif(current_setting('app.checkpoint_tenant_id', true), '')
    );

/*
Checkpoint owner policies are tenant-GUC scoped.
There is deliberately no DELETE policy.
*/
CREATE POLICY audit_checkpoints_checkpoint_select
    ON public.audit_checkpoints
    FOR SELECT TO origin_checkpoint
    USING (
        tenant_id::text = nullif(current_setting('app.checkpoint_tenant_id', true), '')
    );

CREATE POLICY audit_checkpoints_checkpoint_insert
    ON public.audit_checkpoints
    FOR INSERT TO origin_checkpoint
    WITH CHECK (
        tenant_id::text = nullif(current_setting('app.checkpoint_tenant_id', true), '')
    );

CREATE POLICY audit_checkpoints_checkpoint_update
    ON public.audit_checkpoints
    FOR UPDATE TO origin_checkpoint
    USING (
        tenant_id::text = nullif(current_setting('app.checkpoint_tenant_id', true), '')
    )
    WITH CHECK (
        tenant_id::text = nullif(current_setting('app.checkpoint_tenant_id', true), '')
    );

/*
Return to the migration owner for the remaining DDL in Parts B and C.
*/
RESET ROLE;
