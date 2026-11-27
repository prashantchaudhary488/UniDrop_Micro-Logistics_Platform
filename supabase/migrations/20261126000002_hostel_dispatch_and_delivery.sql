BEGIN;

ALTER TABLE public.hostel_batch_items ADD COLUMN delivery_state text NOT NULL DEFAULT 'pending'
    CHECK (delivery_state IN ('pending','failed','delivered'));
ALTER TABLE public.hostel_batches ADD COLUMN returned_count integer NOT NULL DEFAULT 0 CHECK (returned_count >= 0);

CREATE FUNCTION public.hostel_dispatch_batch(p_staff uuid,p_batch uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE b public.hostel_batches%ROWTYPE;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id=p_staff AND role IN ('hub_staff','admin'))
    THEN RETURN 'forbidden'; END IF;
    PERFORM 1 FROM public.parcels p JOIN public.hostel_batch_items i ON i.parcel_id=p.id
      WHERE i.batch_id=p_batch ORDER BY p.id FOR UPDATE OF p;
    SELECT * INTO b FROM public.hostel_batches WHERE id=p_batch FOR UPDATE;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    IF b.status='in_transit' THEN RETURN 'ok'; END IF;
    IF b.status<>'prepared' OR b.total_parcels<1 OR NOT EXISTS (
        SELECT 1 FROM public.user_profiles WHERE id=b.assigned_runner_id AND role='hostel_runner' FOR SHARE
    ) THEN RETURN 'conflict'; END IF;
    PERFORM 1 FROM public.hostel_blocks WHERE id=b.hostel_block_id AND is_active FOR SHARE;
    IF NOT FOUND THEN RETURN 'conflict'; END IF;
    PERFORM 1 FROM public.students s JOIN public.parcels p ON p.recipient_id=s.id
      JOIN public.hostel_batch_items i ON i.parcel_id=p.id WHERE i.batch_id=p_batch ORDER BY s.id FOR SHARE OF s;
    IF b.total_parcels <> (SELECT count(*) FROM public.hostel_batch_items i
       JOIN public.parcels p ON p.id=i.parcel_id AND p.status='ready_for_pickup'
       JOIN public.hostel_delivery_requests r ON r.parcel_id=p.id AND r.student_id=p.recipient_id AND r.status='requested'
       JOIN public.students s ON s.id=r.student_id AND s.hostel_id=r.hostel_block_id AND btrim(s.room_number)=r.room_number
       WHERE i.batch_id=p_batch AND r.hostel_block_id=b.hostel_block_id AND i.delivery_state='pending'
        AND NOT EXISTS (SELECT 1 FROM public.verifications v WHERE v.parcel_id=p.id
                        AND (v.otp_version IS NULL OR v.verified_at IS NOT NULL)))
    THEN RETURN 'conflict'; END IF;
    UPDATE public.parcels SET status='hostel_dispatch',updated_at=clock_timestamp()
    WHERE id IN (SELECT parcel_id FROM public.hostel_batch_items WHERE batch_id=p_batch);
    -- The existing pickup-exit trigger invalidates prior hub credentials and claims.
    UPDATE public.hostel_batches SET status='in_transit',dispatched_at=clock_timestamp() WHERE id=p_batch;
    INSERT INTO public.parcel_audit_logs(parcel_id,previous_status,new_status,changed_by,change_reason,metadata)
    SELECT parcel_id,'ready_for_pickup','hostel_dispatch',p_staff,'Hostel batch dispatched',jsonb_build_object('batch_id',p_batch)
    FROM public.hostel_batch_items WHERE batch_id=p_batch;
    RETURN 'ok';
END;
$$;

CREATE FUNCTION public.hostel_delivery_overview(p_actor uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT coalesce(jsonb_agg(jsonb_build_object(
        'id', b.id, 'hostel_name', h.block_name, 'delivery_point', h.delivery_point_name,
        'manifest', b.batch_manifest_code, 'status', b.status, 'total', b.total_parcels,
        'returned', b.returned_count, 'runner', runner.full_name,
        'tasks', coalesce((SELECT jsonb_agg(jsonb_build_object(
            'id',p.id,'tracking',p.tracking_number,'recipient',s.full_name,'room',r.room_number,
            'state',i.delivery_state
        ) ORDER BY p.id) FROM public.hostel_batch_items i JOIN public.parcels p ON p.id=i.parcel_id
          JOIN public.hostel_delivery_requests r ON r.parcel_id=p.id
          JOIN public.students s ON s.id=r.student_id WHERE i.batch_id=b.id), '[]'::jsonb)
    ) ORDER BY b.created_at DESC,b.id),'[]'::jsonb)
    FROM public.user_profiles a JOIN public.hostel_batches b
      ON a.role IN ('hub_staff','admin') OR (a.role='hostel_runner' AND b.assigned_runner_id=a.id)
    JOIN public.hostel_blocks h ON h.id=b.hostel_block_id
    LEFT JOIN public.user_profiles runner ON runner.id=b.assigned_runner_id
    WHERE a.id=p_actor AND b.status IN ('prepared','in_transit','delivered');
$$;

CREATE FUNCTION public.hostel_issue_otp(p_parcel uuid,p_student uuid,p_version uuid,p_hash text,p_minutes integer,p_attempts integer)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE v public.verifications%ROWTYPE; moment timestamptz;
BEGIN
    IF p_student IS NULL OR p_version IS NULL OR p_hash IS NULL OR p_hash !~ '^[a-f0-9]{64}$'
       OR p_minutes IS NULL OR p_minutes NOT BETWEEN 1 AND 60
       OR p_attempts IS NULL OR p_attempts NOT BETWEEN 1 AND 10 THEN RETURN 'conflict'; END IF;
    PERFORM 1 FROM public.parcels WHERE id=p_parcel AND recipient_id=p_student AND status='hostel_dispatch' FOR UPDATE;
    IF NOT FOUND OR NOT EXISTS (
        SELECT 1 FROM public.hostel_batch_items i JOIN public.hostel_batches b ON b.id=i.batch_id
        JOIN public.hostel_delivery_requests r ON r.parcel_id=i.parcel_id
        WHERE i.parcel_id=p_parcel AND b.status='in_transit' AND i.delivery_state IN ('pending','failed')
          AND r.student_id=p_student AND r.status='requested'
    ) THEN RETURN 'not_found'; END IF;
    SELECT * INTO v FROM public.verifications WHERE parcel_id=p_parcel FOR UPDATE;
    moment := clock_timestamp();
    IF v.id IS NOT NULL AND (v.otp_version IS NULL OR v.verified_at IS NOT NULL) THEN RETURN 'conflict'; END IF;
    IF v.otp_locked_until > moment OR (NOT v.is_invalidated AND v.created_at + interval '60 seconds' > moment)
    THEN RETURN 'locked'; END IF;
    INSERT INTO public.verifications(parcel_id,otp_hash,qr_token_hash,otp_version,otp_recipient_id,expires_at,created_at,max_attempts)
    VALUES (p_parcel,p_hash,'',p_version,p_student,moment+make_interval(mins=>p_minutes),moment,p_attempts)
    ON CONFLICT (parcel_id) DO UPDATE SET otp_hash=excluded.otp_hash,qr_token_hash='', qr_version=NULL,
        otp_version=excluded.otp_version,otp_recipient_id=excluded.otp_recipient_id,expires_at=excluded.expires_at,
        created_at=excluded.created_at,is_invalidated=false,
        attempt_count=CASE WHEN verifications.otp_locked_until <= moment THEN 0 ELSE verifications.attempt_count END,
        otp_locked_until=NULL;
    RETURN 'ok';
END;
$$;

CREATE FUNCTION public.hostel_read_otp(p_runner uuid,p_parcel uuid)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
    SELECT jsonb_build_object('digest',v.otp_hash,'version',v.otp_version,'student',v.otp_recipient_id)
    FROM public.verifications v JOIN public.parcels p ON p.id=v.parcel_id AND p.recipient_id=v.otp_recipient_id
    JOIN public.hostel_batch_items i ON i.parcel_id=p.id JOIN public.hostel_batches b ON b.id=i.batch_id
    JOIN public.user_profiles u ON u.id=b.assigned_runner_id AND u.role='hostel_runner'
    WHERE p.id=p_parcel AND p.status='hostel_dispatch' AND b.status='in_transit' AND u.id=p_runner
      AND NOT v.is_invalidated AND v.verified_at IS NULL AND v.otp_version IS NOT NULL;
$$;

CREATE FUNCTION public.hostel_finish_task(
    p_actor uuid,p_parcel uuid,p_action text,p_version uuid DEFAULT NULL,p_match boolean DEFAULT NULL,
    p_cooldown integer DEFAULT 300
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE parcel public.parcels%ROWTYPE; b public.hostel_batches%ROWTYPE;
    v public.verifications%ROWTYPE; actor_role public.user_role; moment timestamptz; next_status text;
BEGIN
    SELECT role INTO actor_role FROM public.user_profiles WHERE id=p_actor;
    IF NOT FOUND OR p_action IS NULL OR p_action NOT IN ('deliver','failed','return')
       OR (p_action='return' AND actor_role NOT IN ('hub_staff','admin'))
       OR (p_action<>'return' AND actor_role<>'hostel_runner') THEN RETURN 'forbidden'; END IF;
    SELECT * INTO parcel FROM public.parcels WHERE id=p_parcel FOR UPDATE;
    IF NOT FOUND THEN RETURN 'not_found'; END IF;
    SELECT b0.* INTO b FROM public.hostel_batches b0 JOIN public.hostel_batch_items i ON i.batch_id=b0.id
      WHERE i.parcel_id=p_parcel FOR UPDATE OF b0;
    IF NOT FOUND OR (p_action<>'return' AND b.assigned_runner_id IS DISTINCT FROM p_actor)
    THEN RETURN 'not_found'; END IF;
    IF parcel.status<>'hostel_dispatch' OR b.status<>'in_transit' THEN RETURN 'conflict'; END IF;
    moment := clock_timestamp();

    IF p_action='deliver' THEN
        SELECT * INTO v FROM public.verifications WHERE parcel_id=p_parcel FOR UPDATE;
        IF NOT FOUND OR p_version IS NULL OR v.otp_version IS DISTINCT FROM p_version
            OR v.otp_recipient_id IS DISTINCT FROM parcel.recipient_id OR v.is_invalidated OR v.verified_at IS NOT NULL
        THEN RETURN 'conflict'; END IF;
        IF v.attempt_count>=v.max_attempts OR v.otp_locked_until>moment THEN RETURN 'locked'; END IF;
        IF v.expires_at<=moment THEN RETURN 'expired'; END IF;
        IF p_match IS NOT TRUE THEN
            IF p_cooldown IS NULL OR p_cooldown NOT BETWEEN 60 AND 3600 THEN RETURN 'conflict'; END IF;
            UPDATE public.verifications SET attempt_count=attempt_count+1,
                otp_locked_until=CASE WHEN attempt_count+1>=max_attempts THEN moment+make_interval(secs=>p_cooldown) END
            WHERE parcel_id=p_parcel;
            RETURN CASE WHEN v.attempt_count+1>=v.max_attempts THEN 'locked' ELSE 'invalid' END;
        END IF;
        UPDATE public.verifications SET is_invalidated=true,verified_at=moment,verified_by=p_actor WHERE parcel_id=p_parcel;
        UPDATE public.hostel_batch_items SET delivery_state='delivered',scanned_at_hostel=true WHERE parcel_id=p_parcel;
        UPDATE public.parcels SET status='delivered',updated_at=moment WHERE id=p_parcel;
        next_status:='delivered';
    ELSIF p_action='failed' THEN
        UPDATE public.hostel_batch_items SET delivery_state='failed'
        WHERE parcel_id=p_parcel AND delivery_state='pending';
        IF NOT FOUND THEN RETURN 'ok'; END IF;
        UPDATE public.verifications SET is_invalidated=true WHERE parcel_id=p_parcel AND verified_at IS NULL;
        next_status:='hostel_dispatch';
    ELSE
        IF NOT EXISTS (SELECT 1 FROM public.hostel_batch_items WHERE parcel_id=p_parcel AND delivery_state='failed')
        THEN RETURN 'conflict'; END IF;
        UPDATE public.verifications SET is_invalidated=true WHERE parcel_id=p_parcel AND verified_at IS NULL;
        DELETE FROM public.hostel_batch_items WHERE parcel_id=p_parcel;
        UPDATE public.hostel_batches SET returned_count=returned_count+1 WHERE id=b.id;
        UPDATE public.hostel_delivery_requests SET status='cancelled',updated_at=moment WHERE parcel_id=p_parcel;
        UPDATE public.parcels SET status='ready_for_pickup',updated_at=moment WHERE id=p_parcel;
        next_status:='ready_for_pickup';
    END IF;

    INSERT INTO public.parcel_audit_logs(parcel_id,previous_status,new_status,changed_by,change_reason,metadata)
    VALUES (p_parcel,'hostel_dispatch',next_status,p_actor,
        CASE p_action WHEN 'deliver' THEN 'Hostel OTP verified' WHEN 'failed' THEN 'Hostel delivery failed' ELSE 'Hostel parcel returned to hub' END,
        jsonb_build_object('batch_id',b.id,'action',p_action));
    UPDATE public.hostel_batches SET status='delivered',completed_at=moment WHERE id=b.id
    AND NOT EXISTS (SELECT 1 FROM public.hostel_batch_items WHERE batch_id=b.id AND delivery_state<>'delivered');
    RETURN 'ok';
END;
$$;

-- The generic lifecycle permits hostel_dispatch -> exception. Active hostel work must use its dedicated RPC.
CREATE FUNCTION public.guard_hostel_generic_exit()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.hostel_batch_items i JOIN public.hostel_batches b ON b.id=i.batch_id
        WHERE i.parcel_id=NEW.id AND b.status='in_transit')
    THEN RAISE EXCEPTION 'INVALID_STATUS_TRANSITION'; END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER guard_hostel_generic_exit BEFORE UPDATE OF status ON public.parcels
FOR EACH ROW WHEN (OLD.status='hostel_dispatch' AND NEW.status='exception')
EXECUTE FUNCTION public.guard_hostel_generic_exit();

DO $$
DECLARE target regprocedure;
BEGIN
    FOR target IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
      WHERE n.nspname='public' AND p.proname IN ('hostel_dispatch_batch','hostel_delivery_overview',
       'hostel_issue_otp','hostel_read_otp','hostel_finish_task','guard_hostel_generic_exit')
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC, anon, authenticated',target);
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role',target);
        IF EXISTS (SELECT 1 FROM pg_roles r WHERE
            (pg_has_role('anon',r.oid,'MEMBER') OR pg_has_role('authenticated',r.oid,'MEMBER'))
             AND has_function_privilege(r.oid,target,'EXECUTE'))
        THEN RAISE EXCEPTION 'Client-reachable hostel dispatch RPC'; END IF;
    END LOOP;
END;
$$;
COMMIT;
