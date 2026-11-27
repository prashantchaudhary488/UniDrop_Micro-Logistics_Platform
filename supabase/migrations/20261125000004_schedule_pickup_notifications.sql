-- Phase 5A+B. Atomically enqueue new readiness transitions and protect the queue.
BEGIN;

CREATE UNIQUE INDEX notifications_unique_pickup_schedule
    ON public.notifications (parcel_id)
    WHERE message_template_name = 'parcel_ready_pickup';

DROP POLICY IF EXISTS "notifications_insert_policy" ON public.notifications;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER ON public.notifications
    FROM PUBLIC, anon, authenticated;

DO $$
DECLARE
    columns text;
BEGIN
    SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum)
    INTO columns
    FROM pg_attribute
    WHERE attrelid = 'public.notifications'::regclass AND attnum > 0 AND NOT attisdropped;
    EXECUTE format(
        'REVOKE INSERT (%1$s), UPDATE (%1$s) ON public.notifications FROM PUBLIC, anon, authenticated',
        columns
    );
    IF EXISTS (
        SELECT 1 FROM pg_roles AS r
        WHERE (pg_has_role('anon', r.oid, 'MEMBER') OR pg_has_role('authenticated', r.oid, 'MEMBER'))
          AND (has_any_column_privilege(r.oid, 'public.notifications', 'INSERT, UPDATE')
               OR has_table_privilege(r.oid, 'public.notifications', 'DELETE, TRUNCATE, TRIGGER'))
    ) THEN
        RAISE EXCEPTION 'A client-reachable role retains notification write privileges';
    END IF;
END;
$$;

CREATE FUNCTION public.queue_pickup_notification()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF NEW.status = 'ready_for_pickup' THEN
        INSERT INTO public.notifications (
            parcel_id, student_id, channel, recipient_phone, message_template_name,
            message_body, scheduled_for, delivery_status, failure_reason
        )
        SELECT NEW.id, s.id, 'whatsapp', btrim(s.phone), 'parcel_ready_pickup',
               'A parcel is ready for pickup at the campus hub.', NEW.updated_at,
               CASE WHEN btrim(s.phone) = '' THEN 'failed' ELSE 'pending' END::public.delivery_status,
               CASE WHEN btrim(s.phone) = '' THEN 'missing_recipient_phone' END
        FROM public.students AS s
        WHERE s.id = NEW.recipient_id
        ON CONFLICT (parcel_id) WHERE message_template_name = 'parcel_ready_pickup'
        DO UPDATE SET student_id = EXCLUDED.student_id, recipient_phone = EXCLUDED.recipient_phone,
                      scheduled_for = EXCLUDED.scheduled_for, delivery_status = EXCLUDED.delivery_status,
                      failure_reason = EXCLUDED.failure_reason
        WHERE notifications.sent_at IS NULL
          AND (notifications.delivery_status IN ('pending', 'scheduled')
               OR (notifications.delivery_status = 'failed'
                   AND notifications.failure_reason IN ('missing_recipient_phone', 'parcel_not_ready')));
    ELSIF OLD.status = 'ready_for_pickup' THEN
        UPDATE public.notifications
        SET delivery_status = 'failed', failure_reason = 'parcel_not_ready'
        WHERE parcel_id = NEW.id AND message_template_name = 'parcel_ready_pickup'
          AND sent_at IS NULL
          AND (delivery_status IN ('pending', 'scheduled')
               OR (delivery_status = 'failed' AND failure_reason = 'missing_recipient_phone'));
    END IF;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.queue_pickup_notification() FROM PUBLIC, anon, authenticated;

CREATE TRIGGER queue_pickup_notification_on_readiness
AFTER UPDATE OF status ON public.parcels
FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION public.queue_pickup_notification();

CREATE FUNCTION public.list_pending_pickup_schedules(p_after uuid DEFAULT NULL)
RETURNS TABLE (id uuid, student_id uuid, parcel jsonb)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
    SELECT n.id, n.student_id, jsonb_build_object('updated_at', p.updated_at)
    FROM public.notifications AS n
    JOIN public.parcels AS p ON p.id = n.parcel_id AND p.recipient_id = n.student_id
    JOIN public.students AS s ON s.id = n.student_id
    WHERE n.message_template_name = 'parcel_ready_pickup' AND n.sent_at IS NULL
      AND (n.delivery_status = 'pending'
           OR (n.delivery_status = 'failed' AND n.failure_reason = 'missing_recipient_phone'))
      AND p.status = 'ready_for_pickup' AND btrim(s.phone) <> ''
      AND (p_after IS NULL OR n.id > p_after)
    ORDER BY n.id
    LIMIT 100;
$$;

REVOKE ALL ON FUNCTION public.list_pending_pickup_schedules(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.list_pending_pickup_schedules(uuid) TO service_role;

CREATE FUNCTION public.finalize_pickup_notification_schedule(
    p_notification_id uuid, p_ready_at timestamptz, p_scheduled_for timestamptz
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_parcel_id uuid;
    v_student_id uuid;
    v_phone text;
BEGIN
    IF p_ready_at IS NULL OR p_scheduled_for IS NULL
        OR NOT isfinite(p_ready_at) OR NOT isfinite(p_scheduled_for) THEN
        RAISE EXCEPTION 'Invalid schedule timestamp';
    END IF;

    -- Lock in the same order as the lifecycle RPC and recheck the readiness version.
    SELECT p.id, p.recipient_id INTO v_parcel_id, v_student_id
    FROM public.parcels AS p
    JOIN public.notifications AS n ON n.parcel_id = p.id
    WHERE n.id = p_notification_id AND n.message_template_name = 'parcel_ready_pickup'
      AND p.status = 'ready_for_pickup' AND p.updated_at = p_ready_at
    FOR UPDATE OF p;

    IF NOT FOUND THEN
        RETURN false;
    END IF;

    SELECT btrim(phone) INTO v_phone
    FROM public.students WHERE id = v_student_id
    FOR SHARE;

    UPDATE public.notifications
    SET recipient_phone = COALESCE(v_phone, ''),
        scheduled_for = CASE WHEN v_phone <> '' THEN GREATEST(p_scheduled_for, p_ready_at) ELSE scheduled_for END,
        delivery_status = CASE WHEN v_phone <> '' THEN 'scheduled' ELSE 'failed' END::public.delivery_status,
        failure_reason = CASE WHEN COALESCE(v_phone, '') = '' THEN 'missing_recipient_phone' END
    WHERE id = p_notification_id AND parcel_id = v_parcel_id AND student_id = v_student_id
      AND message_template_name = 'parcel_ready_pickup' AND sent_at IS NULL
      AND (delivery_status = 'pending'
           OR (delivery_status = 'failed' AND failure_reason = 'missing_recipient_phone'));

    RETURN FOUND AND COALESCE(v_phone, '') <> '';
END;
$$;

REVOKE ALL ON FUNCTION public.finalize_pickup_notification_schedule(uuid, timestamptz, timestamptz)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.finalize_pickup_notification_schedule(uuid, timestamptz, timestamptz)
    TO service_role;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_roles AS r
        WHERE (pg_has_role('anon', r.oid, 'MEMBER') OR pg_has_role('authenticated', r.oid, 'MEMBER'))
          AND (
              has_function_privilege(r.oid, 'public.list_pending_pickup_schedules(uuid)'::regprocedure, 'EXECUTE')
              OR has_function_privilege(
                  r.oid, 'public.finalize_pickup_notification_schedule(uuid, timestamptz, timestamptz)'::regprocedure,
                  'EXECUTE'
              )
          )
    ) THEN
        RAISE EXCEPTION 'A client-reachable role can access pickup scheduling RPCs';
    END IF;
END;
$$;

COMMIT;
