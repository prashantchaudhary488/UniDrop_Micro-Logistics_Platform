BEGIN;

-- Phase 9C has already been applied. Keep existing reads and RPC grants.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.class_schedules
    FROM PUBLIC, anon, authenticated, service_role;

DO $grants$
DECLARE
    columns text;
    client text;
BEGIN
    SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum) INTO columns
    FROM pg_attribute WHERE attrelid='public.class_schedules'::regclass
      AND attnum>0 AND NOT attisdropped;
    EXECUTE format('REVOKE INSERT (%s), UPDATE (%s) ON public.class_schedules FROM PUBLIC, anon, authenticated, service_role',
                   columns, columns);

    FOREACH client IN ARRAY ARRAY['anon','authenticated','service_role'] LOOP
        IF has_any_column_privilege(client,'public.class_schedules','INSERT,UPDATE')
           OR has_table_privilege(client,'public.class_schedules','DELETE,TRUNCATE')
           OR EXISTS (
                SELECT FROM pg_roles r
                WHERE r.rolname <> client AND pg_has_role(client,r.oid,'SET')
                AND (has_any_column_privilege(r.oid,'public.class_schedules','INSERT,UPDATE')
                     OR has_table_privilege(r.oid,'public.class_schedules','DELETE,TRUNCATE'))
           ) THEN
            RAISE EXCEPTION 'Residual timetable write grant for %; review owner, grantor and role memberships', client;
        END IF;
    END LOOP;
END;
$grants$;

COMMIT;
