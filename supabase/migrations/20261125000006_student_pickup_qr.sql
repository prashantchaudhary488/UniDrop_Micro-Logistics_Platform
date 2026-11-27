BEGIN;

ALTER TABLE public.verifications ADD COLUMN qr_version uuid;

CREATE FUNCTION public.issue_student_pickup_credentials(
    p_parcel uuid, p_student uuid, p_version uuid, p_expires bigint, p_otp_hash text, p_qr_hash text, p_regen_seconds integer
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    parcel public.parcels%ROWTYPE;
    credential public.verifications%ROWTYPE;
    now_at timestamptz;
BEGIN
    IF p_student IS NULL OR p_version IS NULL OR p_expires IS NULL
       OR p_regen_seconds IS NULL OR p_regen_seconds NOT BETWEEN 60 AND 3600
       OR p_otp_hash IS NULL OR p_otp_hash !~ '^[0-9a-f]{64}$'
       OR p_qr_hash IS NULL OR p_qr_hash !~ '^[0-9a-f]{64}$' THEN
        RETURN 'unavailable';
    END IF;

    SELECT * INTO parcel FROM public.parcels WHERE id = p_parcel FOR UPDATE;
    IF NOT FOUND OR parcel.status <> 'ready_for_pickup'
       OR parcel.recipient_id IS DISTINCT FROM p_student THEN RETURN 'unavailable'; END IF;

    SELECT * INTO credential FROM public.verifications WHERE parcel_id = p_parcel FOR UPDATE;
    IF NOT FOUND OR credential.otp_version IS NULL OR credential.otp_recipient_id IS DISTINCT FROM p_student
       OR credential.is_invalidated OR credential.verified_at IS NOT NULL THEN RETURN 'unavailable'; END IF;

    now_at := clock_timestamp();
    IF credential.otp_locked_until > now_at OR credential.attempt_count >= credential.max_attempts THEN
        RETURN 'locked';
    END IF;
    IF credential.qr_version = credential.otp_version AND credential.created_at + make_interval(secs => p_regen_seconds) > now_at THEN
        RETURN 'cooldown';
    END IF;
    IF p_expires <= extract(epoch FROM now_at) OR p_expires > extract(epoch FROM now_at) + 3600 THEN
        RETURN 'unavailable';
    END IF;

    UPDATE public.verifications
    SET otp_hash = p_otp_hash, qr_token_hash = p_qr_hash, otp_version = p_version, qr_version = p_version,
        created_at = now_at, expires_at = to_timestamp(p_expires)
    WHERE id = credential.id;
    RETURN 'issued';
END;
$$;

CREATE FUNCTION public.read_pickup_qr(p_parcel uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT jsonb_build_object('qr_hash', v.qr_token_hash, 'otp_version', v.otp_version,
                              'recipient_id', v.otp_recipient_id, 'expires', extract(epoch FROM v.expires_at)::bigint)
    FROM public.verifications v JOIN public.parcels p ON p.id = v.parcel_id
    WHERE p.id = p_parcel AND p.status = 'ready_for_pickup' AND v.qr_version = v.otp_version
      AND v.qr_token_hash ~ '^[0-9a-f]{64}$' AND v.otp_recipient_id = p.recipient_id
      AND v.verified_at IS NULL AND NOT v.is_invalidated;
$$;

CREATE FUNCTION public.complete_pickup_credential(
    p_parcel uuid, p_staff uuid, p_version uuid, p_match boolean, p_cooldown integer, p_method text
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    parcel public.parcels%ROWTYPE;
    credential public.verifications%ROWTYPE;
    current_time_value timestamptz;
BEGIN
    IF p_method IS NULL OR p_method NOT IN ('otp', 'qr') OR p_version IS NULL OR p_cooldown IS NULL OR p_cooldown NOT BETWEEN 60 AND 3600
       OR NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_staff AND role IN ('hub_staff', 'admin'))
    THEN RETURN 'unavailable'; END IF;

    SELECT * INTO parcel FROM public.parcels WHERE id = p_parcel FOR UPDATE;
    IF NOT FOUND OR parcel.status <> 'ready_for_pickup' THEN RETURN 'unavailable'; END IF;
    SELECT * INTO credential FROM public.verifications WHERE parcel_id = p_parcel FOR UPDATE;
    IF NOT FOUND OR credential.otp_version IS DISTINCT FROM p_version
        OR credential.otp_recipient_id IS DISTINCT FROM parcel.recipient_id
        OR (p_method = 'qr' AND credential.qr_version IS DISTINCT FROM p_version)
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
    VALUES (p_parcel, 'ready_for_pickup', 'collected', p_staff, 'Pickup credential verified', jsonb_build_object('method', p_method));
    RETURN 'collected';
END;
$$;


CREATE OR REPLACE FUNCTION public.complete_pickup_otp(
    p_parcel uuid, p_staff uuid, p_version uuid, p_match boolean, p_cooldown integer
)
RETURNS text LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
    SELECT public.complete_pickup_credential(p_parcel, p_staff, p_version, p_match, p_cooldown, 'otp');
$$;


CREATE FUNCTION public.invalidate_pickup_on_recipient_change()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp
AS $$
BEGIN
    UPDATE public.verifications
    SET is_invalidated = true
    WHERE parcel_id = NEW.id AND otp_version IS NOT NULL AND verified_at IS NULL;
    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.invalidate_pickup_on_recipient_change() FROM PUBLIC, anon, authenticated;

CREATE TRIGGER invalidate_pickup_on_recipient_change
AFTER UPDATE OF recipient_id ON public.parcels FOR EACH ROW
WHEN (OLD.recipient_id IS DISTINCT FROM NEW.recipient_id)
EXECUTE FUNCTION public.invalidate_pickup_on_recipient_change();

REVOKE ALL ON FUNCTION public.issue_student_pickup_credentials(uuid, uuid, uuid, bigint, text, text, integer),
    public.read_pickup_qr(uuid), public.complete_pickup_credential(uuid, uuid, uuid, boolean, integer, text)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.issue_student_pickup_credentials(uuid, uuid, uuid, bigint, text, text, integer),
    public.read_pickup_qr(uuid), public.complete_pickup_credential(uuid, uuid, uuid, boolean, integer, text)
    TO service_role;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_roles r
        CROSS JOIN (VALUES
            ('public.issue_student_pickup_credentials(uuid,uuid,uuid,bigint,text,text,integer)'::regprocedure),
            ('public.read_pickup_qr(uuid)'::regprocedure),
            ('public.complete_pickup_credential(uuid,uuid,uuid,boolean,integer,text)'::regprocedure)
        ) AS f(signature)
        WHERE (pg_has_role('anon', r.oid, 'MEMBER') OR pg_has_role('authenticated', r.oid, 'MEMBER'))
          AND has_function_privilege(r.oid, f.signature, 'EXECUTE')
    ) THEN RAISE EXCEPTION 'Client-reachable QR RPC'; END IF;
END;
$$;

COMMIT;
