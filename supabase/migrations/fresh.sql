/*
===============================================================================
BLOOD BROTHER — V12 FRESH BASELINE
FILE: supabase/migrations/20261210_000001_v12_fresh_baseline.sql

PART B — FUNCTIONS AND TRIGGERS
Append after Part A, in the same transaction.
REVIEW ONLY — DO NOT RUN.
===============================================================================
*/

SET ROLE origin_migrate;

/*
1. DELETE BLOCKER
Trigger-only function. No runtime EXECUTE grant is intended.
*/
CREATE FUNCTION origin_private.block_delete()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
BEGIN
    RAISE EXCEPTION
        'DELETE is prohibited on protected Origin Core tables'
        USING ERRCODE = '55000';
END;
$function$;

ALTER FUNCTION origin_private.block_delete()
    OWNER TO origin_migrate;


/*
2. CANONICAL AUDIT HASH

Canonical version 1 serialization:
- fixed-order JSONB array
- UTC timestamp with six fractional digits
- metadata as JSONB
- SHA-256 digest
- lowercase hexadecimal output

The verifier calls this exact function with the stored row values.
*/
CREATE FUNCTION origin_private.canonical_audit_hash(
    p_tenant_id uuid,
    p_seq bigint,
    p_actor_user_id uuid,
    p_actor_email_snapshot citext,
    p_action text,
    p_entity_type text,
    p_entity_id uuid,
    p_metadata jsonb,
    p_prev_hash text,
    p_canonical_version integer,
    p_created_at timestamptz
)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_payload text;
    v_timestamp text;
BEGIN
    IF p_tenant_id IS NULL
       OR p_seq IS NULL
       OR p_actor_user_id IS NULL
       OR p_actor_email_snapshot IS NULL
       OR p_action IS NULL
       OR p_entity_type IS NULL
       OR p_metadata IS NULL
       OR p_prev_hash IS NULL
       OR p_canonical_version IS NULL
       OR p_created_at IS NULL THEN
        RAISE EXCEPTION 'invalid canonical audit input';
    END IF;

    IF p_canonical_version <> 1 THEN
        RAISE EXCEPTION 'unsupported canonical audit version';
    END IF;

    IF pg_catalog.jsonb_typeof(p_metadata) <> 'object' THEN
        RAISE EXCEPTION 'audit metadata must be a JSON object';
    END IF;

    v_timestamp := pg_catalog.to_char(
        p_created_at AT TIME ZONE 'UTC',
        'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'
    );

    v_payload := pg_catalog.jsonb_build_array(
        p_canonical_version,
        p_tenant_id::text,
        p_seq,
        p_actor_user_id::text,
        p_actor_email_snapshot::text,
        p_action,
        p_entity_type,
        p_entity_id::text,
        p_metadata,
        p_prev_hash,
        v_timestamp
    )::text;

    RETURN pg_catalog.encode(
        public.digest(
            pg_catalog.convert_to(v_payload, 'UTF8'),
            'sha256'
        ),
        'hex'
    );
END;
$function$;

ALTER FUNCTION origin_private.canonical_audit_hash(
    uuid, bigint, uuid, citext, text, text, uuid, jsonb, text, integer,
    timestamptz
) OWNER TO origin_fn_audit;


/*
3. AUTHENTICATION SESSION LOOKUP

The supplied token hash is used only as a parameterized lookup value.
It is never returned, logged, or included in an exception.
No matching session, expired session, or suspended user produces the
same generic error.
*/
CREATE FUNCTION origin_private.auth_lookup_session(
    p_token_hash text
)
RETURNS TABLE (
    tenant_id uuid,
    user_id uuid,
    email citext
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_tenant_id uuid;
    v_user_id uuid;
    v_email citext;
BEGIN
    IF p_token_hash IS NULL OR p_token_hash = '' THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    SELECT s.tenant_id, s.user_id, u.email
      INTO v_tenant_id, v_user_id, v_email
      FROM public.sessions AS s
      JOIN public.users AS u
        ON u.id = s.user_id
       AND u.tenant_id = s.tenant_id
     WHERE s.token_hash = p_token_hash
       AND s.expires_at > pg_catalog.clock_timestamp()
       AND u.status = 'active'
     LIMIT 1;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    RETURN QUERY
    SELECT v_tenant_id, v_user_id, v_email;
END;
$function$;

ALTER FUNCTION origin_private.auth_lookup_session(text)
    OWNER TO origin_fn_auth;


/*
4. LOCKED AUDIT WRITER

The shared advisory transaction lock is acquired before tenant audit reads.
Action/entity mapping and entity ownership are independently enforced here.
This is the only general audit-row INSERT path.
*/
CREATE FUNCTION origin_private.write_audit_locked(
    p_tenant_id uuid,
    p_actor_user_id uuid,
    p_actor_email_snapshot citext,
    p_action text,
    p_entity_type text,
    p_entity_id uuid,
    p_metadata jsonb
)
RETURNS TABLE (
    audit_seq bigint,
    audit_hash text
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET sea