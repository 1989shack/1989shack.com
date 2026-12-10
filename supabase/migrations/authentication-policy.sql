
/* Required internal policies for Part B. */

CREATE POLICY sessions_fn_audit_select
    ON public.sessions
    FOR SELECT TO origin_fn_audit
    USING (true);

CREATE POLICY tenants_fn_verify_select
    ON public.tenants
    FOR SELECT TO origin_fn_verify
    USING (true);
