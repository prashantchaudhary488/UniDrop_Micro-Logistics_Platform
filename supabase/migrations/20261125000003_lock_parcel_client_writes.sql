-- Keep parcel and audit mutations behind the trusted backend RPCs.
BEGIN;

REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER
ON TABLE public.parcels, public.parcel_audit_logs FROM PUBLIC, anon, authenticated;

-- Table-level revocation leaves independent column grants intact.
DO $$
DECLARE
    target regclass;
    columns text;
BEGIN
    FOREACH target IN ARRAY ARRAY['public.parcels'::regclass, 'public.parcel_audit_logs'::regclass]
    LOOP
        SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum)
          INTO columns
          FROM pg_attribute
         WHERE attrelid = target AND attnum > 0 AND NOT attisdropped;
        EXECUTE format(
            'REVOKE INSERT (%2$s), UPDATE (%2$s), REFERENCES (%2$s)
             ON TABLE %1$s FROM PUBLIC, anon, authenticated',
            target, columns
        );
    END LOOP;
END;
$$;

DROP POLICY IF EXISTS "parcels_insert_policy" ON public.parcels;
DROP POLICY IF EXISTS "parcels_update_policy" ON public.parcels;

-- Fail closed if custom role memberships still allow writes or RPC invocation.
-- MEMBER audits reachable roles as well as privileges PostgreSQL inherits automatically.
DO $$
DECLARE
    client_role record;
    target regclass;
BEGIN
    FOR client_role IN
        SELECT r.oid, r.rolname, r.rolsuper, r.rolbypassrls
          FROM pg_roles AS r
         WHERE pg_has_role('anon', r.oid, 'MEMBER')
            OR pg_has_role('authenticated', r.oid, 'MEMBER')
    LOOP
        FOREACH target IN ARRAY ARRAY['public.parcels'::regclass, 'public.parcel_audit_logs'::regclass]
        LOOP
            IF client_role.rolsuper OR client_role.rolbypassrls
                OR EXISTS (SELECT 1 FROM pg_class WHERE oid = target AND relowner = client_role.oid)
                OR has_table_privilege(client_role.oid, target, 'DELETE, TRUNCATE, TRIGGER')
                OR has_any_column_privilege(client_role.oid, target, 'INSERT, UPDATE, REFERENCES')
            THEN
                RAISE EXCEPTION 'Client-accessible role % retains ownership, write privileges, or RLS bypass on %', client_role.rolname, target;
            END IF;
        END LOOP;

        IF EXISTS (
            SELECT 1
              FROM pg_proc AS p
              JOIN pg_namespace AS n ON n.oid = p.pronamespace
             WHERE n.nspname = 'public'
               AND p.proname IN ('register_parcel_with_audit', 'update_parcel_status_with_audit')
               AND has_function_privilege(client_role.oid, p.oid, 'EXECUTE')
        ) THEN
            RAISE EXCEPTION 'Client-accessible role % can execute a parcel write RPC', client_role.rolname;
        END IF;
    END LOOP;
END;
$$;

COMMIT;
