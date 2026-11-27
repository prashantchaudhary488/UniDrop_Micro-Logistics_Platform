BEGIN;

CREATE TABLE public.hostel_delivery_requests (
    parcel_id uuid PRIMARY KEY REFERENCES public.parcels(id) ON DELETE CASCADE,
    student_id uuid NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    hostel_block_id uuid NOT NULL REFERENCES public.hostel_blocks(id),
    room_number text NOT NULL CHECK (btrim(room_number) <> ''),
    status text NOT NULL CHECK (status IN ('requested', 'cancelled')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.hostel_delivery_requests ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.hostel_delivery_requests FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_delivery_requests TO service_role;
CREATE INDEX hostel_requests_pending_idx ON public.hostel_delivery_requests(hostel_block_id, updated_at, parcel_id)
    WHERE status = 'requested';
CREATE UNIQUE INDEX hostel_batch_items_one_batch_per_parcel ON public.hostel_batch_items(parcel_id);

-- Prepared batch writes are RPC-only. Preserve the staff read policies.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER ON public.hostel_batches, public.hostel_batch_items
    FROM PUBLIC, anon, authenticated;
DO $$
DECLARE target regclass; columns text;
BEGIN
    FOREACH target IN ARRAY ARRAY['public.hostel_batches'::regclass, 'public.hostel_batch_items'::regclass] LOOP
        SELECT string_agg(quote_ident(attname), ',') INTO columns FROM pg_attribute
        WHERE attrelid = target AND attnum > 0 AND NOT attisdropped;
        EXECUTE format('REVOKE INSERT (%2$s), UPDATE (%2$s) ON %1$s FROM PUBLIC, anon, authenticated', target, columns);
    END LOOP;
    IF EXISTS (
        SELECT 1 FROM pg_roles r CROSS JOIN (VALUES ('public.hostel_batches'::regclass),
            ('public.hostel_batch_items'::regclass), ('public.hostel_delivery_requests'::regclass)) t(ref)
        WHERE (pg_has_role('anon',r.oid,'MEMBER') OR pg_has_role('authenticated',r.oid,'MEMBER'))
          AND (has_any_column_privilege(r.oid,t.ref,'INSERT, UPDATE')
               OR has_table_privilege(r.oid,t.ref,'DELETE, TRUNCATE, TRIGGER'))
    ) THEN RAISE EXCEPTION 'Client-reachable hostel write grants'; END IF;
END;
$$;

CREATE FUNCTION public.hostel_request_state(p_parcel uuid, p_student uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT jsonb_build_object(
        'hostel_name', h.block_name, 'room_number', s.room_number,
        'delivery_point', h.delivery_point_name,
        'status', CASE WHEN b.id IS NOT NULL AND r.status = 'requested' THEN 'assigned'
                       ELSE coalesce(r.status,'none') END,
        'can_request', p.status = 'ready_for_pickup' AND h.id IS NOT NULL
            AND nullif(btrim(s.room_number),'') IS NOT NULL AND coalesce(r.status,'none') <> 'requested',
        'can_cancel', p.status = 'ready_for_pickup' AND coalesce(r.status,'none') = 'requested'
            AND (b.id IS NULL OR b.status = 'prepared')
    )
    FROM public.parcels p JOIN public.students s ON s.id = p.recipient_id
    LEFT JOIN public.hostel_blocks h ON h.id = s.hostel_id AND h.is_active
    LEFT JOIN public.hostel_delivery_requests r ON r.parcel_id = p.id AND r.student_id = s.id
    LEFT JOIN public.hostel_batch_items i ON i.parcel_id = p.id
    LEFT JOIN public.hostel_batches b ON b.id = i.batch_id
    WHERE p.id = p_parcel AND s.id = p_student;
$$;

CREATE FUNCTION public.remove_prepared_hostel_item(p_parcel uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE batch public.hostel_batches%ROWTYPE;
BEGIN
    SELECT b.* INTO batch FROM public.hostel_batches b JOIN public.hostel_batch_items i ON i.batch_id = b.id
    WHERE i.parcel_id = p_parcel FOR UPDATE OF b;
    IF NOT FOUND THEN RETURN true; END IF;
    IF batch.status <> 'prepared' THEN RETURN false; END IF;
    DELETE FROM public.hostel_batch_items WHERE parcel_id = p_parcel AND batch_id = batch.id;
    UPDATE public.hostel_batches SET total_parcels = total_parcels - 1,
        status = CASE WHEN total_parcels = 1 THEN 'cancelled' ELSE status END
    WHERE id = batch.id;
    RETURN true;
END;
$$;

CREATE FUNCTION public.set_hostel_request(p_parcel uuid, p_student uuid, p_cancel boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE parcel public.parcels%ROWTYPE; student public.students%ROWTYPE; prior public.hostel_delivery_requests%ROWTYPE;
BEGIN
    SELECT * INTO parcel FROM public.parcels WHERE id = p_parcel FOR UPDATE;
    IF NOT FOUND OR parcel.recipient_id IS DISTINCT FROM p_student THEN RETURN 'not_found'; END IF;
    IF parcel.status <> 'ready_for_pickup' OR p_cancel IS NULL THEN RETURN 'conflict'; END IF;
    SELECT * INTO student FROM public.students WHERE id = p_student FOR SHARE;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    SELECT * INTO prior FROM public.hostel_delivery_requests WHERE parcel_id = p_parcel;
    IF p_cancel THEN
        IF prior.student_id IS DISTINCT FROM p_student THEN RETURN 'conflict'; END IF;
        IF prior.status = 'cancelled' THEN RETURN 'ok'; END IF;
        IF NOT public.remove_prepared_hostel_item(p_parcel) THEN RETURN 'conflict'; END IF;
        UPDATE public.hostel_delivery_requests SET status = 'cancelled', updated_at = clock_timestamp()
        WHERE parcel_id = p_parcel;
    ELSE
        IF prior.status = 'requested' THEN
            IF prior.student_id = p_student AND prior.hostel_block_id = student.hostel_id
               AND prior.room_number = btrim(student.room_number) THEN RETURN 'ok'; END IF;
            RETURN 'conflict';
        END IF;
        IF nullif(btrim(student.room_number),'') IS NULL OR NOT EXISTS (
            SELECT 1 FROM public.hostel_blocks WHERE id = student.hostel_id AND is_active FOR SHARE
        ) OR EXISTS (SELECT 1 FROM public.hostel_batch_items WHERE parcel_id = p_parcel)
        THEN RETURN 'conflict'; END IF;
        INSERT INTO public.hostel_delivery_requests(parcel_id,student_id,hostel_block_id,room_number,status)
        VALUES (p_parcel,p_student,student.hostel_id,btrim(student.room_number),'requested')
        ON CONFLICT (parcel_id) DO UPDATE SET student_id = excluded.student_id,
            hostel_block_id = excluded.hostel_block_id, room_number = excluded.room_number,
            status = 'requested', updated_at = clock_timestamp();
    END IF;
    INSERT INTO public.parcel_audit_logs(parcel_id,previous_status,new_status,changed_by,change_reason,metadata)
    VALUES (p_parcel,'ready_for_pickup','ready_for_pickup',student.user_id,
        CASE WHEN p_cancel THEN 'Hostel request cancelled' ELSE 'Hostel delivery requested' END,
        jsonb_build_object('source','hostel_request'));
    RETURN 'ok';
END;
$$;

CREATE FUNCTION public.cancel_hostel_request_on_pickup_exit()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT public.remove_prepared_hostel_item(NEW.id) THEN
        RAISE EXCEPTION 'Cannot leave pickup readiness with an active dispatched batch';
    END IF;
    UPDATE public.hostel_delivery_requests SET status = 'cancelled', updated_at = clock_timestamp()
    WHERE parcel_id = NEW.id AND status = 'requested';
    RETURN NEW;
END;
$$;

CREATE TRIGGER cancel_hostel_request_on_pickup_exit
AFTER UPDATE OF status, recipient_id ON public.parcels FOR EACH ROW
WHEN ((OLD.status = 'ready_for_pickup' AND NEW.status NOT IN ('ready_for_pickup','hostel_dispatch'))
      OR OLD.recipient_id IS DISTINCT FROM NEW.recipient_id)
EXECUTE FUNCTION public.cancel_hostel_request_on_pickup_exit();

CREATE FUNCTION public.hostel_batch_overview(p_staff uuid)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('admin','hub_staff'))
    THEN RETURN NULL; END IF;
    RETURN jsonb_build_object(
        'pending', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                'parcel_id', p.id, 'tracking_number', p.tracking_number, 'recipient', s.full_name,
                'hostel_id', h.id, 'hostel_name', h.block_name, 'room_number', r.room_number
            ) ORDER BY h.block_name, h.id, r.updated_at, p.id)
            FROM public.hostel_delivery_requests r
            JOIN public.parcels p ON p.id = r.parcel_id AND p.recipient_id = r.student_id
            JOIN public.students s ON s.id = r.student_id AND s.hostel_id = r.hostel_block_id
                AND btrim(s.room_number) = r.room_number
            JOIN public.hostel_blocks h ON h.id = r.hostel_block_id AND h.is_active
            WHERE r.status = 'requested' AND p.status = 'ready_for_pickup'
              AND NOT EXISTS (SELECT 1 FROM public.hostel_batch_items i WHERE i.parcel_id = p.id)
        ), '[]'::jsonb),
        'batches', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                'id', b.id, 'hostel_name', h.block_name, 'manifest', b.batch_manifest_code,
                'runner_id', b.assigned_runner_id, 'count', b.total_parcels, 'status', b.status
            ) ORDER BY b.created_at DESC, b.id)
            FROM public.hostel_batches b JOIN public.hostel_blocks h ON h.id = b.hostel_block_id
            WHERE b.status = 'prepared'
        ), '[]'::jsonb),
        'runners', coalesce((
            SELECT jsonb_agg(jsonb_build_object('id', id, 'name', full_name) ORDER BY full_name, id)
            FROM public.user_profiles WHERE role = 'hostel_runner'
        ), '[]'::jsonb)
    );
END;
$$;

CREATE FUNCTION public.create_prepared_hostel_batch(
    p_staff uuid, p_batch uuid, p_hostel uuid, p_parcels uuid[], p_runner uuid, p_capacity integer
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE expected integer := cardinality(p_parcels);
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('admin','hub_staff'))
    THEN RETURN 'forbidden'; END IF;
    IF p_capacity IS NULL OR p_capacity NOT BETWEEN 1 AND 100 OR expected IS NULL OR expected NOT BETWEEN 1 AND p_capacity
       OR (SELECT count(DISTINCT value) FROM unnest(p_parcels) AS items(value)) <> expected
       OR p_batch IS NULL THEN RETURN 'conflict'; END IF;

    -- Same first lock as hub OTP/QR collection and student cancellation.
    PERFORM 1 FROM public.parcels WHERE id = ANY(p_parcels) ORDER BY id FOR UPDATE;
    PERFORM 1 FROM public.students s JOIN public.parcels p ON p.recipient_id = s.id
    WHERE p.id = ANY(p_parcels) ORDER BY s.id FOR SHARE OF s;
    IF NOT EXISTS (SELECT 1 FROM public.hostel_blocks WHERE id = p_hostel AND is_active FOR SHARE)
       OR (p_runner IS NOT NULL AND NOT EXISTS (
           SELECT 1 FROM public.user_profiles WHERE id = p_runner AND role = 'hostel_runner' FOR SHARE
       ))
    THEN RETURN 'conflict'; END IF;

    IF (SELECT count(*) FROM public.hostel_batches WHERE id = p_batch AND created_by = p_staff
        AND status = 'prepared' AND hostel_block_id = p_hostel AND assigned_runner_id IS NOT DISTINCT FROM p_runner
        AND total_parcels = expected) = 1
       AND (SELECT count(*) FROM public.hostel_batch_items WHERE batch_id = p_batch AND parcel_id = ANY(p_parcels)) = expected
    THEN RETURN 'ok'; END IF;

    IF (SELECT count(*) FROM public.parcels p
        JOIN public.hostel_delivery_requests r ON r.parcel_id = p.id AND r.student_id = p.recipient_id
        JOIN public.students s ON s.id = r.student_id AND s.hostel_id = p_hostel AND btrim(s.room_number) = r.room_number
        WHERE p.id = ANY(p_parcels) AND p.status = 'ready_for_pickup' AND r.status = 'requested'
          AND r.hostel_block_id = p_hostel
          AND NOT EXISTS (SELECT 1 FROM public.hostel_batch_items i WHERE i.parcel_id = p.id)) <> expected
    THEN RETURN 'conflict'; END IF;

    INSERT INTO public.hostel_batches(id,hostel_block_id,created_by,assigned_runner_id,batch_manifest_code,total_parcels)
    VALUES (p_batch,p_hostel,p_staff,p_runner,'UD-H-' || p_batch::text,expected)
    ON CONFLICT (id) DO NOTHING;
    IF NOT FOUND THEN RETURN 'conflict'; END IF;
    INSERT INTO public.hostel_batch_items(batch_id,parcel_id)
    SELECT p_batch,value FROM unnest(p_parcels) AS items(value);
    INSERT INTO public.parcel_audit_logs(parcel_id,previous_status,new_status,changed_by,change_reason,metadata)
    SELECT value,'ready_for_pickup','ready_for_pickup',p_staff,'Hostel batch prepared',
           jsonb_build_object('batch_id',p_batch,'runner_id',p_runner) FROM unnest(p_parcels) AS items(value);
    RETURN 'ok';
END;
$$;

CREATE FUNCTION public.assign_prepared_hostel_runner(p_staff uuid, p_batch uuid, p_runner uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE batch public.hostel_batches%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('admin','hub_staff'))
    THEN RETURN 'forbidden'; END IF;
    PERFORM 1 FROM public.parcels p JOIN public.hostel_batch_items i ON i.parcel_id = p.id
    WHERE i.batch_id = p_batch ORDER BY p.id FOR UPDATE OF p;
    SELECT * INTO batch FROM public.hostel_batches WHERE id = p_batch FOR UPDATE;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    IF batch.status <> 'prepared' OR batch.total_parcels < 1 OR NOT EXISTS (
        SELECT 1 FROM public.user_profiles WHERE id = p_runner AND role = 'hostel_runner' FOR SHARE
    ) THEN RETURN 'conflict'; END IF;
    IF batch.assigned_runner_id = p_runner THEN RETURN 'ok'; END IF;
    UPDATE public.hostel_batches SET assigned_runner_id = p_runner WHERE id = p_batch;
    INSERT INTO public.parcel_audit_logs(parcel_id,previous_status,new_status,changed_by,change_reason,metadata)
    SELECT i.parcel_id,'ready_for_pickup','ready_for_pickup',p_staff,'Hostel runner assigned',
           jsonb_build_object('batch_id',p_batch,'runner_id',p_runner)
    FROM public.hostel_batch_items i WHERE batch_id = p_batch;
    RETURN 'ok';
END;
$$;

DO $$
DECLARE target regprocedure;
BEGIN
    FOR target IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.proname IN ('hostel_request_state','remove_prepared_hostel_item','set_hostel_request',
            'cancel_hostel_request_on_pickup_exit','hostel_batch_overview','create_prepared_hostel_batch','assign_prepared_hostel_runner')
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated',target);
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role',target);
        IF EXISTS (SELECT 1 FROM pg_roles r WHERE
            (pg_has_role('anon',r.oid,'MEMBER') OR pg_has_role('authenticated',r.oid,'MEMBER'))
            AND has_function_privilege(r.oid,target,'EXECUTE'))
        THEN RAISE EXCEPTION 'Client-reachable hostel RPC'; END IF;
    END LOOP;
END;
$$;

COMMIT;
