-- Phase 5C+D. Mock receipts, short-lived OTPs, and atomic pickup.
BEGIN;

ALTER TABLE public.notifications
    ADD COLUMN dispatch_token uuid,
    ADD COLUMN dispatch_until timestamptz,
    ADD COLUMN dispatch_attempts integer NOT NULL DEFAULT 0 CHECK (dispatch_attempts >= 0);

ALTER TABLE public.verifications
    ADD COLUMN otp_version uuid,
    ADD COLUMN otp_recipient_id uuid,
    ADD COLUMN otp_locked_until timestamptz;

-- Keep existing row policies and allow only history fields through direct client reads.
REVOKE SELECT ON public.notifications FROM PUBLIC, anon, authenticated;
REVOKE SELECT (recipient_phone, message_body, failure_reason, dispatch_token, dispatch_until, dispatch_attempts)
    ON public.notifications FROM PUBLIC, anon, authenticated;
GRANT SELECT (id, parcel_id, student_id, channel, message_template_name, scheduled_for,
    sent_at, delivery_status, mock_flag, created_at) ON public.notifications TO authenticated;

CREATE FUNCTION public.list_pickup_history(
    p_student uuid, p_status public.delivery_status, p_parcel uuid, p_before uuid,
    p_limit integer, p_from timestamptz, p_to timestamptz
)
RETURNS TABLE (id uuid, parcel_id uuid, delivery_status public.delivery_status,
               scheduled_for timestamptz, sent_at timestamptz, created_at timestamptz, mock_flag boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT n.id, n.parcel_id, n.delivery_status, n.scheduled_for, n.sent_at, n.created_at, n.mock_flag
    FROM public.notifications n
    WHERE (p_student IS NULL OR n.student_id = p_student)
      AND (p_status IS NULL OR n.delivery_status = p_status)
      AND (p_parcel IS NULL OR n.parcel_id = p_parcel)
      AND (p_before IS NULL OR n.id < p_before)
      AND (p_from IS NULL OR n.created_at >= p_from)
      AND (p_to IS NULL OR n.created_at <= p_to)
    ORDER BY n.id DESC LIMIT LEAST(GREATEST(p_limit, 1), 101);
$$;

CREATE FUNCTION public.list_due_pickup_dispatch(p_after uuid)
RETURNS TABLE (id uuid, student_id uuid, ready_at timestamptz)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT n.id, n.student_id, p.updated_at
    FROM public.notifications n
    JOIN public.parcels p ON p.id = n.parcel_id AND p.recipient_id = n.student_id
    WHERE n.message_template_name = 'parcel_ready_pickup' AND n.channel = 'whatsapp'
      AND n.delivery_status = 'scheduled' AND n.sent_at IS NULL
      AND n.scheduled_for <= statement_timestamp() AND p.status = 'ready_for_pickup'
      AND (n.dispatch_until IS NULL OR n.dispatch_until <= statement_timestamp())
      AND (p_after IS NULL OR n.id > p_after)
    ORDER BY n.id LIMIT 100;
$$;

CREATE FUNCTION public.manage_pickup_dispatch(
    p_id uuid, p_action text, p_token uuid, p_limit integer,
    p_ready_at timestamptz DEFAULT NULL, p_due timestamptz DEFAULT NULL,
    p_digest text DEFAULT NULL, p_version uuid DEFAULT NULL, p_otp_minutes integer DEFAULT NULL,
    p_otp_attempts integer DEFAULT NULL
)
RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    parcel public.parcels%ROWTYPE;
    job public.notifications%ROWTYPE;
    current_time_value timestamptz;
    phone_value text;
    locked_until_value timestamptz;
BEGIN
    IF p_token IS NULL OR p_limit IS NULL OR p_limit NOT BETWEEN 1 AND 10 THEN
        RAISE EXCEPTION 'Invalid dispatch parameters';
    END IF;
    SELECT p.* INTO parcel
    FROM public.parcels p JOIN public.notifications n ON n.parcel_id = p.id
    WHERE n.id = p_id FOR UPDATE OF p;
    IF NOT FOUND OR parcel.status <> 'ready_for_pickup' THEN RETURN NULL; END IF;

    SELECT * INTO job FROM public.notifications WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    IF p_action = 'finish' AND job.delivery_status = 'mock_dispatched' AND job.mock_flag
       AND job.student_id = parcel.recipient_id
       AND EXISTS (
           SELECT 1 FROM public.verifications v
           WHERE v.parcel_id = parcel.id AND v.otp_version = p_version AND v.otp_hash = p_digest
             AND v.otp_recipient_id = parcel.recipient_id
       ) THEN
        RETURN parcel.id; -- Retry after a lost HTTP response. No new issuance.
    END IF;
    IF job.student_id IS DISTINCT FROM parcel.recipient_id
        OR job.message_template_name <> 'parcel_ready_pickup' OR job.channel <> 'whatsapp'
        OR job.delivery_status <> 'scheduled' OR job.sent_at IS NOT NULL THEN
        RETURN NULL;
    END IF;

    current_time_value := clock_timestamp();
    IF p_action = 'claim' THEN
        IF parcel.updated_at IS DISTINCT FROM p_ready_at OR job.scheduled_for > current_time_value
            OR job.dispatch_until > current_time_value THEN RETURN NULL; END IF;
        IF job.dispatch_attempts >= p_limit THEN
            UPDATE public.notifications SET delivery_status = 'failed', failure_reason = 'dispatch_attempt_limit',
                dispatch_token = NULL, dispatch_until = NULL WHERE id = p_id;
            RETURN NULL;
        END IF;
        UPDATE public.notifications SET dispatch_token = p_token,
            dispatch_until = current_time_value + interval '2 minutes',
            dispatch_attempts = dispatch_attempts + 1 WHERE id = p_id;
        RETURN parcel.id;
    END IF;

    IF job.dispatch_token IS DISTINCT FROM p_token OR job.dispatch_until IS NULL
       OR job.dispatch_until <= current_time_value THEN RETURN NULL; END IF;

    IF p_action IN ('defer', 'retry') THEN
        IF p_due IS NULL OR NOT isfinite(p_due) THEN RAISE EXCEPTION 'Invalid retry time'; END IF;
        UPDATE public.notifications
        SET scheduled_for = p_due, dispatch_token = NULL, dispatch_until = NULL,
            dispatch_attempts = dispatch_attempts - CASE WHEN p_action = 'defer' THEN 1 ELSE 0 END,
            delivery_status = CASE WHEN p_action = 'retry' AND dispatch_attempts >= p_limit
                                   THEN 'failed' ELSE 'scheduled' END::public.delivery_status,
            failure_reason = CASE WHEN p_action = 'retry' AND dispatch_attempts >= p_limit
                                  THEN 'dispatch_attempt_limit'
                                  WHEN p_action = 'retry' THEN 'dispatch_retry' END
        WHERE id = p_id;
        RETURN parcel.id;
    END IF;

    IF p_action IS DISTINCT FROM 'finish' OR p_digest IS NULL OR p_digest !~ '^[0-9a-f]{64}$'
        OR p_version IS NULL OR p_otp_minutes IS NULL OR p_otp_minutes NOT BETWEEN 1 AND 60
        OR p_otp_attempts IS NULL OR p_otp_attempts NOT BETWEEN 1 AND 10 THEN
        RAISE EXCEPTION 'Invalid issuance parameters';
    END IF;

    SELECT NULLIF(btrim(s.phone), '') INTO phone_value FROM public.students s
    WHERE s.id = parcel.recipient_id FOR SHARE;
    IF phone_value IS NULL THEN
        UPDATE public.notifications SET delivery_status = 'failed', failure_reason = 'missing_recipient_phone',
            recipient_phone = '', dispatch_token = NULL, dispatch_until = NULL WHERE id = p_id;
        RETURN NULL;
    END IF;

    current_time_value := clock_timestamp();
    IF job.dispatch_until <= current_time_value THEN RETURN NULL; END IF;
    IF p_due IS NULL OR NOT isfinite(p_due) THEN RAISE EXCEPTION 'Invalid timetable deadline'; END IF;
    IF p_due <= current_time_value THEN
        UPDATE public.notifications SET scheduled_for = current_time_value,
            dispatch_token = NULL, dispatch_until = NULL, dispatch_attempts = dispatch_attempts - 1
        WHERE id = p_id;
        RETURN NULL; -- Fresh timetable evaluation on the next pass.
    END IF;

    IF EXISTS (SELECT 1 FROM public.verifications v WHERE v.parcel_id = parcel.id AND v.otp_version IS NULL) THEN
        UPDATE public.notifications SET delivery_status = 'failed', failure_reason = 'legacy_verification_exists',
            dispatch_token = NULL, dispatch_until = NULL WHERE id = p_id;
        RETURN NULL;
    END IF;

    SELECT v.otp_locked_until INTO locked_until_value
    FROM public.verifications v
    WHERE v.parcel_id = parcel.id AND v.otp_recipient_id = parcel.recipient_id;
    IF locked_until_value > current_time_value THEN
        UPDATE public.notifications SET scheduled_for = locked_until_value,
            dispatch_token = NULL, dispatch_until = NULL, dispatch_attempts = dispatch_attempts - 1
        WHERE id = p_id;
        RETURN NULL;
    END IF;

    INSERT INTO public.verifications (
        parcel_id, otp_hash, qr_token_hash, expires_at, max_attempts, created_at, otp_version, otp_recipient_id
    ) VALUES (
        parcel.id, p_digest, '', current_time_value + make_interval(mins => p_otp_minutes),
        p_otp_attempts, current_time_value, p_version, parcel.recipient_id
    )
    ON CONFLICT (parcel_id) DO UPDATE SET otp_hash = EXCLUDED.otp_hash,
        expires_at = EXCLUDED.expires_at, max_attempts = EXCLUDED.max_attempts, created_at = EXCLUDED.created_at,
        otp_version = EXCLUDED.otp_version, otp_recipient_id = EXCLUDED.otp_recipient_id,
        attempt_count = 0, is_invalidated = false, otp_locked_until = NULL
    WHERE verifications.verified_at IS NULL
      AND verifications.otp_version IS NOT NULL AND verifications.is_invalidated;
    IF NOT FOUND THEN RAISE EXCEPTION 'A pickup credential is already active or consumed'; END IF;

    UPDATE public.notifications SET delivery_status = 'mock_dispatched', mock_flag = true,
        sent_at = current_time_value, recipient_phone = phone_value, failure_reason = NULL,
        dispatch_token = NULL, dispatch_until = NULL WHERE id = p_id;
    RETURN parcel.id;
END;
$$;

CREATE FUNCTION public.invalidate_pickup_on_exit()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    IF OLD.status = 'ready_for_pickup' AND NEW.status <> 'ready_for_pickup' THEN
        UPDATE public.verifications SET is_invalidated = true
        WHERE parcel_id = NEW.id AND otp_version IS NOT NULL AND verified_at IS NULL;
        UPDATE public.notifications
        SET dispatch_token = NULL, dispatch_until = NULL, dispatch_attempts = 0,
            sent_at = CASE WHEN NEW.status <> 'collected' AND delivery_status = 'mock_dispatched' THEN NULL ELSE sent_at END,
            failure_reason = CASE WHEN NEW.status <> 'collected'
                                       AND (delivery_status = 'mock_dispatched' OR failure_reason = 'dispatch_attempt_limit')
                                  THEN 'parcel_not_ready' ELSE failure_reason END,
            delivery_status = CASE WHEN NEW.status <> 'collected' AND delivery_status = 'mock_dispatched'
                                   THEN 'failed' ELSE delivery_status END::public.delivery_status
        WHERE parcel_id = NEW.id AND message_template_name = 'parcel_ready_pickup'
          AND (sent_at IS NULL OR delivery_status = 'mock_dispatched');
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER invalidate_pickup_on_exit
AFTER UPDATE OF status ON public.parcels FOR EACH ROW
WHEN (OLD.status IS DISTINCT FROM NEW.status)
EXECUTE FUNCTION public.invalidate_pickup_on_exit();

CREATE FUNCTION public.read_pickup_otp(p_parcel uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT jsonb_build_object('otp_hash', v.otp_hash, 'otp_version', v.otp_version, 'recipient_id', v.otp_recipient_id)
    FROM public.verifications v JOIN public.parcels p ON p.id = v.parcel_id
    WHERE p.id = p_parcel AND p.status = 'ready_for_pickup'
      AND v.otp_version IS NOT NULL AND v.otp_recipient_id = p.recipient_id
      AND v.verified_at IS NULL AND NOT v.is_invalidated;
$$;

CREATE FUNCTION public.complete_pickup_otp(
    p_parcel uuid, p_staff uuid, p_version uuid, p_match boolean, p_cooldown integer
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    parcel public.parcels%ROWTYPE;
    credential public.verifications%ROWTYPE;
    current_time_value timestamptz;
BEGIN
    IF p_version IS NULL OR p_cooldown IS NULL OR p_cooldown NOT BETWEEN 60 AND 3600
       OR NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('hub_staff', 'admin'))
    THEN RETURN 'unavailable'; END IF;

    SELECT * INTO parcel FROM public.parcels WHERE id = p_parcel FOR UPDATE;
    IF NOT FOUND OR parcel.status <> 'ready_for_pickup' THEN RETURN 'unavailable'; END IF;
    SELECT * INTO credential FROM public.verifications WHERE parcel_id = p_parcel FOR UPDATE;
    IF NOT FOUND OR credential.otp_version IS DISTINCT FROM p_version
        OR credential.otp_recipient_id IS DISTINCT FROM parcel.recipient_id
        OR credential.is_invalidated OR credential.verified_at IS NOT NULL THEN RETURN 'unavailable'; END IF;

    current_time_value := clock_timestamp();
    IF credential.otp_locked_until > current_time_value OR credential.attempt_count >= credential.max_attempts THEN
        RETURN 'locked';
    END IF;
    IF credential.expires_at <= current_time_value THEN RETURN 'expired'; END IF;

    IF p_match IS NOT TRUE THEN
        UPDATE public.verifications SET attempt_count = attempt_count + 1,
            otp_locked_until = CASE WHEN attempt_count + 1 >= max_attempts
                              THEN current_time_value + make_interval(secs => p_cooldown) END
        WHERE id = credential.id;
        IF credential.attempt_count + 1 >= credential.max_attempts THEN RETURN 'locked'; END IF;
        RETURN 'invalid';
    END IF;

    UPDATE public.verifications SET verified_at = current_time_value, verified_by = p_staff, is_invalidated = true
    WHERE id = credential.id;
    UPDATE public.parcels SET status = 'collected', exception_reason = NULL, updated_at = current_time_value
    WHERE id = p_parcel;
    INSERT INTO public.parcel_audit_logs (parcel_id, previous_status, new_status, changed_by, change_reason, metadata)
    VALUES (p_parcel, 'ready_for_pickup', 'collected', p_staff, 'Pickup OTP verified', '{"method":"otp"}'::jsonb);
    RETURN 'collected';
END;
$$;

CREATE FUNCTION public.requeue_pickup_otp(p_parcel uuid, p_staff uuid, p_cooldown integer)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    parcel public.parcels%ROWTYPE;
    current_time_value timestamptz;
BEGIN
    IF p_cooldown IS NULL OR p_cooldown NOT BETWEEN 60 AND 3600
       OR NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('hub_staff', 'admin'))
    THEN RETURN false; END IF;

    SELECT * INTO parcel FROM public.parcels WHERE id = p_parcel FOR UPDATE;
    IF NOT FOUND OR parcel.status <> 'ready_for_pickup' THEN RETURN false; END IF;
    current_time_value := clock_timestamp();

    UPDATE public.verifications SET is_invalidated = true
    WHERE parcel_id = p_parcel AND otp_version IS NOT NULL AND otp_recipient_id = parcel.recipient_id
      AND NOT is_invalidated AND verified_at IS NULL
      AND created_at + make_interval(secs => p_cooldown) <= current_time_value
      AND (otp_locked_until IS NULL OR otp_locked_until <= current_time_value)
      AND (expires_at <= current_time_value OR attempt_count >= max_attempts);
    IF NOT FOUND THEN RETURN false; END IF;

    UPDATE public.notifications SET delivery_status = 'pending', scheduled_for = current_time_value,
        sent_at = NULL, failure_reason = NULL, dispatch_token = NULL, dispatch_until = NULL, dispatch_attempts = 0
    WHERE parcel_id = p_parcel AND student_id = parcel.recipient_id
      AND message_template_name = 'parcel_ready_pickup' AND delivery_status = 'mock_dispatched';
    IF NOT FOUND THEN RAISE EXCEPTION 'No mock receipt available for reissuance'; END IF;
    RETURN true;
END;
$$;

DO $$
DECLARE
    target regprocedure;
BEGIN
    FOR target IN
        SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public' AND p.proname IN (
            'list_pickup_history', 'list_due_pickup_dispatch', 'manage_pickup_dispatch', 'invalidate_pickup_on_exit',
            'read_pickup_otp', 'complete_pickup_otp', 'requeue_pickup_otp'
        )
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated', target);
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role', target);
        IF EXISTS (
            SELECT 1 FROM pg_roles r
            WHERE (pg_has_role('authenticated', r.oid, 'MEMBER') OR pg_has_role('anon', r.oid, 'MEMBER'))
              AND has_function_privilege(r.oid, target, 'EXECUTE')
        ) THEN RAISE EXCEPTION 'Client-reachable pickup RPC'; END IF;
    END LOOP;

    IF EXISTS (
        SELECT 1 FROM pg_roles r
        WHERE (pg_has_role('authenticated', r.oid, 'MEMBER') OR pg_has_role('anon', r.oid, 'MEMBER'))
          AND (
              has_column_privilege(r.oid, 'public.notifications', 'recipient_phone', 'SELECT')
              OR has_column_privilege(r.oid, 'public.notifications', 'message_body', 'SELECT')
              OR has_column_privilege(r.oid, 'public.verifications', 'otp_hash', 'SELECT')
              OR has_column_privilege(r.oid, 'public.verifications', 'qr_token_hash', 'SELECT')
          )
    ) THEN RAISE EXCEPTION 'Client-reachable secret column'; END IF;
END;
$$;

COMMIT;
