
/* ============================================================================
   PART B v2 — FUNCTIONS AND DELETE-PROTECTION TRIGGERS
   Append after Part A in:
   supabase/migrations/20261210_000001_v12_fresh_baseline.sql

   DRAFT ONLY — NOT VERIFIED — NOT EXECUTED.
   No BEGIN or COMMIT in this part.

   Ownership:
   - canonical_audit_hash       -> origin_fn_audit
   - auth_lookup_session       -> origin_fn_auth
   - write_audit_locked        -> origin_fn_audit
   - append_audit_for_session  -> origin_fn_audit
   - provision_tenant          -> origin_fn_prov
   - verify_audit_chain        -> origin_fn_verify
   - update_checkpoint         -> origin_checkpoint (Part A exception)
   - block_delete              -> origin_migrate (trigger exception)

   All functions are SECURITY DEFINER with fixed search_path.
   ============================================================================ */


/* ---------------------------------------------------------------------------
   B1. DELETE-protection trigger function
   DDL trigger-function exception: owner is origin_migrate.
   Runtime roles must not receive EXECUTE.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.block_delete()
RETURNS trigger
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
BEGIN
    RAISE EXCEPTION 'DELETE is prohibited on protected table %',
        TG_TABLE_NAME
        USING ERRCODE = '55000';
END;
$function$;

ALTER FUNCTION origin_private.block_delete()
    OWNER TO origin_migrate;


/* ---------------------------------------------------------------------------
   B2. Canonical audit hash

   EXACT serialization required by Part A:

   tenant_id
   | seq
   | audit_id
   | actor_user_id
   | actor_email_snapshot
   | action
   | entity_type
   | COALESCE(entity_id::text,'')
   | metadata::text
   | prev_hash
   | canonical_version

   metadata::text uses PostgreSQL jsonb's canonical textual representation.
   No jsonb_build_array is used.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.canonical_audit_hash(
    p_tenant_id uuid,
    p_seq bigint,
    p_audit_id uuid,
    p_actor_user_id uuid,
    p_actor_email_snapshot citext,
    p_action text,
    p_entity_type text,
    p_entity_id uuid,
    p_metadata jsonb,
    p_prev_hash text,
    p_canonical_version integer
)
RETURNS text
LANGUAGE plpgsql
IMMUTABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_serialized text;
BEGIN
    IF p_canonical_version <> 1 THEN
        RAISE EXCEPTION 'unsupported canonical version'
            USING ERRCODE = '22023';
    END IF;

    IF p_metadata IS NULL
       OR pg_catalog.jsonb_typeof(p_metadata) <> 'object' THEN
        RAISE EXCEPTION 'metadata must be a JSON object'
            USING ERRCODE = '22023';
    END IF;

    IF p_tenant_id IS NULL
       OR p_seq IS NULL
       OR p_audit_id IS NULL
       OR p_actor_user_id IS NULL
       OR p_actor_email_snapshot IS NULL
       OR p_action IS NULL
       OR p_entity_type IS NULL
       OR p_prev_hash IS NULL THEN
        RAISE EXCEPTION 'required canonical audit field is null'
            USING ERRCODE = '22023';
    END IF;

    v_serialized :=
          p_tenant_id::text
        || '|'
        || p_seq::text
        || '|'
        || p_audit_id::text
        || '|'
        || p_actor_user_id::text
        || '|'
        || p_actor_email_snapshot::text
        || '|'
        || p_action
        || '|'
        || p_entity_type
        || '|'
        || COALESCE(p_entity_id::text, '')
        || '|'
        || p_metadata::text
        || '|'
        || p_prev_hash
        || '|'
        || p_canonical_version::text;

    RETURN pg_catalog.encode(
        public.digest(
            pg_catalog.convert_to(v_serialized, 'UTF8'),
            'sha256'
        ),
        'hex'
    );
END;
$function$;

ALTER FUNCTION origin_private.canonical_audit_hash(
    uuid, bigint, uuid, uuid, citext, text, text, uuid, jsonb, text, integer
) OWNER TO origin_fn_audit;


/* ---------------------------------------------------------------------------
   B3. Session lookup

   Explicit required sequence:
   1. Look up session by token_hash ONLY.
   2. Check expires_at.
   3. Look up user by session.user_id and check active status.
   4. Derive tenant from the found session/user rows and require a match.

   The token hash is never included in an error.
   --------------------------------------------------------------------------- */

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
    v_session public.sessions%ROWTYPE;
    v_user public.users%ROWTYPE;
BEGIN
    /* Step 1: token_hash lookup only. */
    SELECT s.*
      INTO v_session
      FROM public.sessions AS s
     WHERE s.token_hash = p_token_hash;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    /* Step 2: expiry check after session lookup. */
    IF v_session.expires_at <= pg_catalog.now() THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    /* Step 3: user lookup by the user_id in the found session. */
    SELECT u.*
      INTO v_user
      FROM public.users AS u
     WHERE u.id = v_session.user_id;

    IF NOT FOUND OR v_user.status <> 'active' THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    /* Step 4: derive tenant from database rows, never client input. */
    IF v_session.tenant_id IS DISTINCT FROM v_user.tenant_id THEN
        RAISE EXCEPTION 'invalid or expired session'
            USING ERRCODE = '28000';
    END IF;

    tenant_id := v_session.tenant_id;
    user_id := v_user.id;
    email := v_user.email;

    RETURN NEXT;
END;
$function$;

ALTER FUNCTION origin_private.auth_lookup_session(text)
    OWNER TO origin_fn_auth;


/* ---------------------------------------------------------------------------
   B4. Locked audit writer

   - Acquires the shared tenant advisory transaction lock.
   - Uses MAX(seq) + 1.
   - Genesis prev_hash is ''.
   - Later prev_hash is the preceding curr_hash.
   - Generates audit_id before calculating curr_hash.
   - Calls the single canonical_audit_hash function.
   --------------------------------------------------------------------------- */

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
    audit_id uuid,
    audit_seq bigint,
    audit_hash text
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_actor public.users%ROWTYPE;
    v_seq bigint;
    v_prev_hash text;
    v_audit_id uuid;
    v_curr_hash text;
    v_canonical_version integer := 1;
BEGIN
    IF p_tenant_id IS NULL
       OR p_actor_user_id IS NULL
       OR p_actor_email_snapshot IS NULL
       OR p_action IS NULL
       OR p_entity_type IS NULL THEN
        RAISE EXCEPTION 'invalid audit event'
            USING ERRCODE = '22023';
    END IF;

    IF p_metadata IS NULL
       OR pg_catalog.jsonb_typeof(p_metadata) <> 'object' THEN
        RAISE EXCEPTION 'metadata must be a JSON object'
            USING ERRCODE = '22023';
    END IF;

    /* One shared lock key for every audit writer and checkpoint updater. */
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('audit:' || p_tenant_id::text)::bigint
    );

    SELECT u.*
      INTO v_actor
      FROM public.users AS u
     WHERE u.id = p_actor_user_id
       AND u.tenant_id = p_tenant_id;

    IF NOT FOUND
       OR v_actor.status <> 'active'
       OR v_actor.email IS DISTINCT FROM p_actor_email_snapshot THEN
        RAISE EXCEPTION 'invalid audit actor'
            USING ERRCODE = '28000';
    END IF;

    /* Canonical action/entity mapping. */
    IF NOT (
        (p_action = 'tenant.provisioned' AND p_entity_type = 'tenant')
        OR
        (p_action IN (
            'auth.login',
            'auth.logout',
            'auth.session_expired',
            'session.created',
            'session.revoked'
        ) AND p_entity_type = 'session')
        OR
        (p_action IN (
            'user.created',
            'user.updated',
            'user.suspended'
        ) AND p_entity_type = 'user')
    ) THEN
        RAISE EXCEPTION 'invalid audit action/entity combination'
            USING ERRCODE = '22023';
    END IF;

    /* Null entity IDs are permitted only for these actions. */
    IF p_entity_id IS NULL
       AND p_action NOT IN (
           'tenant.provisioned',
           'auth.login',
           'auth.logout',
           'auth.session_expired'
       ) THEN
        RAISE EXCEPTION 'entity_id is required for this action'
            USING ERRCODE = '22023';
    END IF;

    IF p_entity_id IS NOT NULL THEN
        IF p_entity_type = 'tenant'
           AND p_entity_id <> p_tenant_id THEN
            RAISE EXCEPTION 'cross-tenant entity reference'
                USING ERRCODE = '22023';

        ELSIF p_entity_type = 'user'
          AND NOT EXISTS (
              SELECT 1
                FROM public.users AS u
               WHERE u.id = p_entity_id
                 AND u.tenant_id = p_tenant_id
          ) THEN
            RAISE EXCEPTION 'invalid or cross-tenant entity reference'
                USING ERRCODE = '22023';

        ELSIF p_entity_type = 'session'
          AND NOT EXISTS (
              SELECT 1
                FROM public.sessions AS s
               WHERE s.id = p_entity_id
                 AND s.tenant_id = p_tenant_id
          ) THEN
            RAISE EXCEPTION 'invalid or cross-tenant entity reference'
                USING ERRCODE = '22023';
        END IF;
    END IF;

    SELECT COALESCE(pg_catalog.max(a.seq), 0) + 1
      INTO v_seq
      FROM public.audit_logs AS a
     WHERE a.tenant_id = p_tenant_id;

    IF v_seq = 1 THEN
        v_prev_hash := '';
    ELSE
        SELECT a.curr_hash
          INTO v_prev_hash
          FROM public.audit_logs AS a
         WHERE a.tenant_id = p_tenant_id
           AND a.seq = v_seq - 1;

        IF NOT FOUND OR v_prev_hash IS NULL THEN
            RAISE EXCEPTION 'audit chain predecessor is missing'
                USING ERRCODE = '55000';
        END IF;
    END IF;

    v_audit_id := pg_catalog.gen_random_uuid();

    v_curr_hash := origin_private.canonical_audit_hash(
        p_tenant_id,
        v_seq,
        v_audit_id,
        p_actor_user_id,
        p_actor_email_snapshot,
        p_action,
        p_entity_type,
        p_entity_id,
        p_metadata,
        v_prev_hash,
        v_canonical_version
    );

    INSERT INTO public.audit_logs (
        tenant_id,
        seq,
        audit_id,
        actor_user_id,
        actor_email_snapshot,
        action,
        entity_type,
        entity_id,
        metadata,
        prev_hash,
        curr_hash,
        canonical_version,
        created_at
    )
    VALUES (
        p_tenant_id,
        v_seq,
        v_audit_id,
        p_actor_user_id,
        p_actor_email_snapshot,
        p_action,
        p_entity_type,
        p_entity_id,
        p_metadata,
        v_prev_hash,
        v_curr_hash,
        v_canonical_version,
        pg_catalog.now()
    );

    audit_id := v_audit_id;
    audit_seq := v_seq;
    audit_hash := v_curr_hash;

    RETURN NEXT;
END;
$function$;

ALTER FUNCTION origin_private.write_audit_locked(
    uuid, uuid, citext, text, text, uuid, jsonb
) OWNER TO origin_fn_audit;


/* ---------------------------------------------------------------------------
   B5. Append audit event for an authenticated session
   Actor and tenant are obtained only from auth_lookup_session.
   tenant.provisioned is reserved for provision_tenant.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.append_audit_for_session(
    p_token_hash text,
    p_action text,
    p_entity_type text,
    p_entity_id uuid,
    p_metadata jsonb DEFAULT '{}'::jsonb
)
RETURNS TABLE (
    audit_id uuid,
    audit_seq bigint,
    audit_hash text
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_auth record;
BEGIN
    IF p_action = 'tenant.provisioned' THEN
        RAISE EXCEPTION 'tenant.provisioned is reserved for provisioning'
            USING ERRCODE = '42501';
    END IF;

    SELECT *
      INTO v_auth
      FROM origin_private.auth_lookup_session(p_token_hash);

    RETURN QUERY
    SELECT *
      FROM origin_private.write_audit_locked(
          v_auth.tenant_id,
          v_auth.user_id,
          v_auth.email,
          p_action,
          p_entity_type,
          p_entity_id,
          p_metadata
      );
END;
$function$;

ALTER FUNCTION origin_private.append_audit_for_session(
    text, text, text, uuid, jsonb
) OWNER TO origin_fn_audit;


/* ---------------------------------------------------------------------------
   B6. Tenant provisioning

   Argon2id PHC input hygiene only. Actual password hashing belongs to the
   application/authentication layer, not this migration.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.provision_tenant(
    p_tenant_name text,
    p_admin_email citext,
    p_admin_password_hash text
)
RETURNS TABLE (
    tenant_id uuid,
    admin_user_id uuid,
    audit_seq bigint
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_tenant_id uuid;
    v_admin_user_id uuid;
    v_match text[];
    v_mem integer;
    v_time integer;
    v_parallel integer;
    v_salt bytea;
    v_hash bytea;
    v_audit record;
BEGIN
    IF p_tenant_name IS NULL
       OR pg_catalog.btrim(p_tenant_name) = ''
       OR p_admin_email IS NULL
       OR p_admin_password_hash IS NULL THEN
        RAISE EXCEPTION 'invalid provisioning input'
            USING ERRCODE = '22023';
    END IF;

    IF p_admin_password_hash ~ '^\$2[aby]\$' THEN
        RAISE EXCEPTION 'bcrypt not accepted in v12, use Argon2id'
            USING ERRCODE = '22023';
    END IF;

    IF p_admin_password_hash !~
       '^\$argon2id\$v=19\$m=[0-9]+,t=[0-9]+,p=[0-9]+\$[A-Za-z0-9+/=]+\$[A-Za-z0-9+/=]+$'
    THEN
        RAISE EXCEPTION 'invalid password hash format'
            USING ERRCODE = '22023';
    END IF;

    v_match := pg_catalog.regexp_match(
        p_admin_password_hash,
        '^\$argon2id\$v=19\$m=([0-9]+),t=([0-9]+),p=([0-9]+)\$([A-Za-z0-9+/=]+)\$([A-Za-z0-9+/=]+)$'
    );

    v_mem := v_match[1]::integer;
    v_time := v_match[2]::integer;
    v_parallel := v_match[3]::integer;

    IF v_mem NOT BETWEEN 19456 AND 262144
       OR v_time NOT BETWEEN 2 AND 10
       OR v_parallel NOT BETWEEN 1 AND 4 THEN
        RAISE EXCEPTION 'invalid password hash format'
            USING ERRCODE = '22023';
    END IF;

    BEGIN
        v_salt := pg_catalog.decode(v_match[4], 'base64');
        v_hash := pg_catalog.decode(v_match[5], 'base64');
    EXCEPTION WHEN OTHERS THEN
        RAISE EXCEPTION 'invalid password hash format'
            USING ERRCODE = '22023';
    END;

    IF pg_catalog.octet_length(v_salt) = 0
       OR pg_catalog.octet_length(v_hash) = 0 THEN
        RAISE EXCEPTION 'invalid password hash format'
            USING ERRCODE = '22023';
    END IF;

    v_tenant_id := pg_catalog.gen_random_uuid();
    v_admin_user_id := pg_catalog.gen_random_uuid();

    /* Lock before the first tenant-related insert. */
    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('audit:' || v_tenant_id::text)::bigint
    );

    INSERT INTO public.tenants (
        id,
        name,
        created_at
    )
    VALUES (
        v_tenant_id,
        p_tenant_name,
        pg_catalog.now()
    );

    INSERT INTO public.users (
        id,
        tenant_id,
        email,
        password_hash,
        status,
        created_at
    )
    VALUES (
        v_admin_user_id,
        v_tenant_id,
        p_admin_email,
        p_admin_password_hash,
        'active',
        pg_catalog.now()
    );

    SELECT *
      INTO v_audit
      FROM origin_private.write_audit_locked(
          v_tenant_id,
          v_admin_user_id,
          p_admin_email,
          'tenant.provisioned',
          'tenant',
          v_tenant_id,
          '{}'::jsonb
      );

    tenant_id := v_tenant_id;
    admin_user_id := v_admin_user_id;
    audit_seq := v_audit.audit_seq;

    RETURN NEXT;
END;
$function$;

ALTER FUNCTION origin_private.provision_tenant(text, citext, text)
    OWNER TO origin_fn_prov;


/* ---------------------------------------------------------------------------
   B7. Audit-chain verifier

   The verifier recomputes every row using canonical_audit_hash.
   It does not contain a second copy of the serialization logic.
   Caller must use a REPEATABLE READ transaction.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.verify_audit_chain(
    p_tenant_id uuid
)
RETURNS TABLE (
    ok boolean,
    reason text,
    head_seq bigint,
    head_hash text
)
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_checkpoint public.audit_checkpoints%ROWTYPE;
    v_row record;
    v_expected_seq bigint := 1;
    v_expected_prev text := '';
    v_recomputed text;
    v_actual_head_seq bigint := 0;
    v_actual_head_hash text := '';
BEGIN
    IF p_tenant_id IS NULL THEN
        RETURN QUERY SELECT false, 'invalid_tenant', 0::bigint, ''::text;
        RETURN;
    END IF;

    PERFORM pg_catalog.set_config(
        'app.verify_tenant_id',
        p_tenant_id::text,
        true
    );

    IF NOT EXISTS (
        SELECT 1
          FROM public.tenants AS t
         WHERE t.id = p_tenant_id
    ) THEN
        RETURN QUERY SELECT false, 'invalid_tenant', 0::bigint, ''::text;
        RETURN;
    END IF;

    SELECT c.*
      INTO v_checkpoint
      FROM public.audit_checkpoints AS c
     WHERE c.tenant_id = p_tenant_id;

    IF NOT FOUND THEN
        RETURN QUERY SELECT false, 'missing_checkpoint', 0::bigint, ''::text;
        RETURN;
    END IF;

    FOR v_row IN
        SELECT a.*
          FROM public.audit_logs AS a
         WHERE a.tenant_id = p_tenant_id
         ORDER BY a.seq
    LOOP
        IF v_row.seq <> v_expected_seq THEN
            RETURN QUERY SELECT
                false, 'seq_gap', v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_row.canonical_version <> 1 THEN
            RETURN QUERY SELECT
                false, 'bad_canonical_version',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_row.prev_hash IS NULL THEN
            RETURN QUERY SELECT
                false, 'prev_hash_null',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_expected_seq = 1 AND v_row.prev_hash <> '' THEN
            RETURN QUERY SELECT
                false, 'genesis_prev_not_empty',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_expected_seq > 1
           AND v_row.prev_hash !~ '^[0-9a-f]{64}$' THEN
            RETURN QUERY SELECT
                false, 'prev_hash_bad_format',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_row.prev_hash <> v_expected_prev THEN
            RETURN QUERY SELECT
                false, 'prev_link_mismatch',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_row.curr_hash IS NULL THEN
            RETURN QUERY SELECT
                false, 'curr_hash_null',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_row.curr_hash !~ '^[0-9a-f]{64}$' THEN
            RETURN QUERY SELECT
                false, 'curr_hash_bad_format',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        v_recomputed := origin_private.canonical_audit_hash(
            v_row.tenant_id,
            v_row.seq,
            v_row.audit_id,
            v_row.actor_user_id,
            v_row.actor_email_snapshot,
            v_row.action,
            v_row.entity_type,
            v_row.entity_id,
            v_row.metadata,
            v_row.prev_hash,
            v_row.canonical_version
        );

        IF v_recomputed !~ '^[0-9a-f]{64}$' THEN
            RETURN QUERY SELECT
                false, 'recomputed_hash_bad_format',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        IF v_recomputed <> v_row.curr_hash THEN
            RETURN QUERY SELECT
                false, 'hash_mismatch',
                v_actual_head_seq, v_actual_head_hash;
            RETURN;
        END IF;

        v_expected_prev := v_row.curr_hash;
        v_actual_head_seq := v_row.seq;
        v_actual_head_hash := v_row.curr_hash;
        v_expected_seq := v_expected_seq + 1;
    END LOOP;

    IF v_actual_head_seq = 0 THEN
        RETURN QUERY SELECT false, 'empty_chain', 0::bigint, ''::text;
        RETURN;
    END IF;

    IF v_actual_head_seq > v_checkpoint.head_seq THEN
        RETURN QUERY SELECT
            false, 'checkpoint_stale_chain_ahead',
            v_actual_head_seq, v_actual_head_hash;
        RETURN;
    END IF;

    IF v_actual_head_seq < v_checkpoint.head_seq THEN
        RETURN QUERY SELECT
            false, 'chain_behind_checkpoint_possible_truncation',
            v_actual_head_seq, v_actual_head_hash;
        RETURN;
    END IF;

    IF v_actual_head_hash <> v_checkpoint.head_hash THEN
        RETURN QUERY SELECT
            false, 'head_hash_mismatch',
            v_actual_head_seq, v_actual_head_hash;
        RETURN;
    END IF;

    RETURN QUERY SELECT
        true, 'ok', v_actual_head_seq, v_actual_head_hash;
END;
$function$;

ALTER FUNCTION origin_private.verify_audit_chain(uuid)
    OWNER TO origin_fn_verify;


/* ---------------------------------------------------------------------------
   B8. Checkpoint updater

   Owner exception: origin_checkpoint, as defined in Part A.
   Separate transaction after audit append commits.
   Uses the same tenant advisory lock as audit writers.
   --------------------------------------------------------------------------- */

CREATE FUNCTION origin_private.update_checkpoint(
    p_tenant_id uuid,
    p_proposed_seq bigint,
    p_proposed_hash text
)
RETURNS text
LANGUAGE plpgsql
VOLATILE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $function$
DECLARE
    v_head_seq bigint;
    v_head_hash text;
    v_checkpoint public.audit_checkpoints%ROWTYPE;
BEGIN
    IF p_tenant_id IS NULL
       OR p_proposed_seq IS NULL
       OR p_proposed_seq <= 0
       OR p_proposed_hash IS NULL
       OR p_proposed_hash !~ '^[0-9a-f]{64}$' THEN
        RAISE EXCEPTION 'invalid checkpoint proposal'
            USING ERRCODE = '22023';
    END IF;

    PERFORM pg_catalog.pg_advisory_xact_lock(
        pg_catalog.hashtext('audit:' || p_tenant_id::text)::bigint
    );

    PERFORM pg_catalog.set_config(
        'app.checkpoint_tenant_id',
        p_tenant_id::text,
        true
    );

    SELECT a.seq, a.curr_hash
      INTO v_head_seq, v_head_hash
      FROM public.audit_logs AS a
     WHERE a.tenant_id = p_tenant_id
     ORDER BY a.seq DESC
     LIMIT 1;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'audit chain is empty'
            USING ERRCODE = '55000';
    END IF;

    IF p_proposed_seq <> v_head_seq
       OR p_proposed_hash <> v_head_hash THEN
        RAISE EXCEPTION 'checkpoint proposal does not match committed audit head'
            USING ERRCODE = '55000';
    END IF;

    SELECT c.*
      INTO v_checkpoint
      FROM public.audit_checkpoints AS c
     WHERE c.tenant_id = p_tenant_id
     FOR UPDATE;

    IF NOT FOUND THEN
        INSERT INTO public.audit_checkpoints (
            tenant_id,
            head_seq,
            head_hash,
            updated_at
        )
        VALUES (
            p_tenant_id,
            p_proposed_seq,
            p_proposed_hash,
            pg_catalog.now()
        );

        RETURN 'inserted';
    END IF;

    IF p_proposed_seq < v_checkpoint.head_seq THEN
        RAISE EXCEPTION 'checkpoint cannot move backwards'
            USING ERRCODE = '55000';
    END IF;

    IF p_proposed_seq = v_checkpoint.head_seq THEN
        IF p_proposed_hash <> v_checkpoint.head_hash THEN
            RAISE EXCEPTION 'same checkpoint sequence has a different hash'
                USING ERRCODE = '55000';
        END IF;

        RETURN 'unchanged';
    END IF;

    UPDATE public.audit_checkpoints
       SET head_seq = p_proposed_seq,
           head_hash = p_proposed_hash,
           updated_at = pg_catalog.now()
     WHERE tenant_id = p_tenant_id;

    RETURN 'updated';
END;
$function$;

ALTER FUNCTION origin_private.update_checkpoint(uuid, bigint, text)
    OWNER TO origin_checkpoint;


/* ---------------------------------------------------------------------------
   B9. Five row DELETE-protection triggers
   --------------------------------------------------------------------------- */

CREATE TRIGGER tenants_block_delete
BEFORE DELETE ON public.tenants
FOR EACH ROW
EXECUTE FUNCTION origin_private.block_delete();

CREATE TRIGGER users_block_delete
BEFORE DELETE ON public.users
FOR EACH ROW
EXECUTE FUNCTION origin_private.block_delete();

CREATE TRIGGER sessions_block_delete
BEFORE DELETE ON public.sessions
FOR EACH ROW
EXECUTE FUNCTION origin_private.block_delete();

CREATE TRIGGER audit_logs_block_delete
BEFORE DELETE ON public.audit_logs
FOR EACH ROW
EXECUTE FUNCTION origin_private.block_delete();

CREATE TRIGGER audit_checkpoints_block_delete
BEFORE DELETE ON public.audit_checkpoints
FOR EACH ROW
EXECUTE FUNCTION origin_private.block_delete();

/* -- PART B v2 END — PART C FOLLOWS IN THE SAME TRANSACTION. */
