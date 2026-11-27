BEGIN;

CREATE INDEX IF NOT EXISTS idx_notifications_parcel_analytics ON public.notifications(parcel_id);

CREATE FUNCTION public.admin_parcel_analytics(
    p_admin uuid, p_from date, p_to date, p_hostel uuid,
    p_status public.parcel_status, p_courier text, p_method text, p_bucket text
)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
WITH bounds AS (
    SELECT p_from::timestamp AT TIME ZONE 'Asia/Kolkata' AS lo,
           (p_to + 1)::timestamp AT TIME ZONE 'Asia/Kolkata' AS hi
    WHERE p_to-p_from BETWEEN 0 AND 365 AND p_bucket IN ('day','week','month')
      AND (p_method IS NULL OR p_method IN ('hub','hostel','undetermined'))
      AND EXISTS (SELECT 1 FROM public.user_profiles WHERE id=p_admin AND role='admin')
), cohort AS MATERIALIZED (
    SELECT p.id,p.received_at,p.status,p.ocr_confidence,p.courier_partner,
           coalesce(r.hostel_block_id,p.hostel_block_id) AS hostel_id,
           CASE WHEN p.status='collected' THEN 'hub'
                WHEN p.status IN ('hostel_dispatch','delivered') THEN 'hostel'
                ELSE 'undetermined' END AS method
    FROM bounds d JOIN public.parcels p ON p.received_at>=d.lo AND p.received_at<d.hi
    LEFT JOIN public.hostel_delivery_requests r ON r.parcel_id=p.id AND r.status='requested'
    WHERE (p_hostel IS NULL OR coalesce(r.hostel_block_id,p.hostel_block_id)=p_hostel)
      AND (p_status IS NULL OR p.status=p_status)
      AND (p_courier IS NULL OR lower(p.courier_partner)=lower(p_courier))
      AND (p_method IS NULL OR p_method=CASE WHEN p.status='collected' THEN 'hub'
           WHEN p.status IN ('hostel_dispatch','delivered') THEN 'hostel' ELSE 'undetermined' END)
), events AS MATERIALIZED (
    SELECT a.parcel_id,a.created_at,a.new_status,a.change_reason,a.changed_by
    FROM public.parcel_audit_logs a JOIN cohort c ON c.id=a.parcel_id
    WHERE a.previous_status IS DISTINCT FROM a.new_status
       OR a.change_reason='Hostel delivery failed'
), timings AS (
    SELECT c.id,c.received_at,
           min(e.created_at) FILTER (WHERE e.new_status='verified') AS verified,
           max(e.created_at) FILTER (WHERE e.new_status='ready_for_pickup') AS ready,
           max(e.created_at) FILTER (WHERE e.new_status=c.status::text AND c.status IN ('collected','delivered')) AS completed
    FROM cohort c LEFT JOIN events e ON e.parcel_id=c.id GROUP BY c.id,c.received_at
), notifications AS (
    SELECT n.delivery_status,n.mock_flag FROM public.notifications n JOIN cohort c ON c.id=n.parcel_id
), batches AS MATERIALIZED (
    SELECT DISTINCT b.id,b.status,b.created_at,b.completed_at
    FROM cohort c JOIN public.hostel_batch_items i ON i.parcel_id=c.id
    JOIN public.hostel_batches b ON b.id=i.batch_id
), points AS (
    SELECT 'volume' AS series,to_char(date_trunc(p_bucket,received_at AT TIME ZONE 'Asia/Kolkata'),'YYYY-MM-DD') AS label,
           count(*) AS value,0::bigint AS secondary FROM cohort GROUP BY 2
    UNION ALL
    SELECT 'volume',to_char(date_trunc(p_bucket,completed AT TIME ZONE 'Asia/Kolkata'),'YYYY-MM-DD'),0,count(*)
    FROM timings CROSS JOIN bounds WHERE completed>=lo AND completed<hi GROUP BY 2
    UNION ALL SELECT 'status',status::text,count(*),0 FROM cohort GROUP BY 2
    UNION ALL SELECT 'courier',coalesce(courier_partner,'Unknown'),count(*),0 FROM cohort GROUP BY 2
    UNION ALL SELECT 'hostel',coalesce(h.block_name,'Unassigned'),count(*),0 FROM cohort c
        LEFT JOIN public.hostel_blocks h ON h.id=c.hostel_id GROUP BY 2
    UNION ALL SELECT 'method',method,count(*),0 FROM cohort GROUP BY 2
    UNION ALL SELECT 'hours',to_char(received_at AT TIME ZONE 'Asia/Kolkata','HH24:00'),count(*),0 FROM cohort GROUP BY 2
    UNION ALL SELECT 'hours',to_char(completed AT TIME ZONE 'Asia/Kolkata','HH24:00'),0,count(*)
        FROM timings CROSS JOIN bounds WHERE completed>=lo AND completed<hi GROUP BY 2
    UNION ALL SELECT 'notifications',CASE WHEN mock_flag THEN 'mock: ' ELSE '' END || delivery_status::text,count(*),0
        FROM notifications GROUP BY 2
    UNION ALL SELECT 'ocr',CASE WHEN ocr_confidence<0.5 THEN 'Below 50%' WHEN ocr_confidence<0.8 THEN '50–79%'
        ELSE '80–100%' END,count(*),0 FROM cohort WHERE ocr_confidence IS NOT NULL GROUP BY 2
    UNION ALL SELECT 'batches',status,count(*),0 FROM batches GROUP BY 2
    UNION ALL SELECT 'runners',coalesce(u.full_name,'Unassigned') || ' · ' || coalesce(left(e.changed_by::text,8),'unknown'),
        count(*) FILTER (WHERE e.new_status='delivered'),count(*) FILTER (WHERE e.change_reason='Hostel delivery failed')
        FROM events e LEFT JOIN public.user_profiles u ON u.id=e.changed_by CROSS JOIN bounds
        WHERE (e.new_status='delivered' OR e.change_reason='Hostel delivery failed') AND e.created_at>=lo AND e.created_at<hi GROUP BY 2
    UNION ALL SELECT 'exceptions',to_char(date_trunc(p_bucket,e.created_at AT TIME ZONE 'Asia/Kolkata'),'YYYY-MM-DD'),
        count(*) FILTER (WHERE e.new_status='exception'),count(*) FILTER (WHERE e.change_reason='Hostel delivery failed')
        FROM events e CROSS JOIN bounds WHERE (e.new_status='exception' OR e.change_reason='Hostel delivery failed')
          AND e.created_at>=lo AND e.created_at<hi GROUP BY 2
    UNION ALL SELECT 'audit',new_status,count(*),0 FROM events CROSS JOIN bounds
        WHERE created_at>=lo AND created_at<hi AND new_status IN
          ('received','scanned','verified','notified','ready_for_pickup','hostel_dispatch','collected','delivered','exception')
        GROUP BY 2
), rolled AS (
    SELECT series,label,sum(value) AS value,sum(secondary) AS secondary FROM points GROUP BY series,label
)
SELECT jsonb_build_object(
    'as_of', statement_timestamp(),
    'metrics', (SELECT jsonb_build_object(
        'received',count(*),
        'today',count(*) FILTER (WHERE (received_at AT TIME ZONE 'Asia/Kolkata')::date =
                          (statement_timestamp() AT TIME ZONE 'Asia/Kolkata')::date),
        'pending',count(*) FILTER (WHERE status='ready_for_pickup'),
        'collected',count(*) FILTER (WHERE status='collected'),
        'delivered',count(*) FILTER (WHERE status='delivered'),
        'exceptions',count(*) FILTER (WHERE status='exception'),
        'active_batches',(SELECT count(*) FROM batches WHERE status IN ('prepared','in_transit')),
        'failed_deliveries',(SELECT count(*) FROM events e CROSS JOIN bounds WHERE change_reason='Hostel delivery failed'
                               AND e.created_at>=lo AND e.created_at<hi),
        'processing_minutes',(SELECT avg(extract(epoch FROM verified-received_at)/60) FROM timings WHERE verified>=received_at),
        'pickup_wait_minutes',(SELECT avg(extract(epoch FROM t.completed-t.ready)/60)
           FROM timings t JOIN cohort c ON c.id=t.id WHERE c.status='collected' AND t.completed>=t.ready),
        'ocr_confidence',avg(ocr_confidence),'ocr_scored',count(ocr_confidence),'ocr_accuracy',NULL,
        'students',(SELECT count(*) FROM public.students),
        'runner_accounts',(SELECT count(*) FROM public.user_profiles WHERE role='hostel_runner'),
        'notifications',(SELECT count(*) FROM notifications),
        'real_delivered',(SELECT count(*) FROM notifications WHERE delivery_status='whatsapp_delivered' AND NOT mock_flag),
        'mock_receipts',(SELECT count(*) FROM notifications WHERE delivery_status IN ('mock_logged','mock_dispatched'))
    ) FROM cohort),
    'points',coalesce((SELECT jsonb_agg(to_jsonb(rolled) ORDER BY series,label) FROM rolled),'[]'::jsonb),
    'hostels',coalesce((SELECT jsonb_agg(jsonb_build_object('id',id,'name',block_name) ORDER BY block_name,id)
                         FROM public.hostel_blocks),'[]'::jsonb)
) FROM bounds;
$$;

REVOKE ALL ON FUNCTION public.admin_parcel_analytics(uuid,date,date,uuid,public.parcel_status,text,text,text)
FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_parcel_analytics(uuid,date,date,uuid,public.parcel_status,text,text,text) TO service_role;


CREATE TABLE public.admin_directory_audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id uuid REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    entity text NOT NULL, entity_id uuid NOT NULL, changes jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.admin_directory_audit ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.admin_directory_audit FROM PUBLIC, anon, authenticated;

CREATE FUNCTION public.admin_directory_page(
    p_admin uuid, p_kind text, p_query text,p_page integer,p_size integer,p_hostel uuid
)
RETURNS jsonb LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id=p_admin AND role='admin')
       OR p_kind NOT IN ('students','users','hostels','schedules','audit') OR p_page NOT BETWEEN 1 AND 1000
       OR p_size NOT BETWEEN 1 AND 100 THEN RETURN NULL; END IF;
    RETURN (
        WITH records AS (
            SELECT s.id,s.full_name AS label, null::timestamptz AS happened,
                jsonb_build_object('roll',s.roll_number,'hostel_id',s.hostel_id,'hostel',h.block_name,'room',s.room_number) AS detail
            FROM public.students s LEFT JOIN public.hostel_blocks h ON h.id=s.hostel_id
            WHERE p_kind='students' AND (p_hostel IS NULL OR s.hostel_id=p_hostel)
              AND strpos(lower(s.full_name||' '||s.roll_number),lower(coalesce(p_query,'')))>0
            UNION ALL SELECT id,full_name,NULL,jsonb_build_object('role',role)
            FROM public.user_profiles WHERE p_kind='users'
              AND strpos(lower(full_name||' '||role::text),lower(coalesce(p_query,'')))>0
            UNION ALL SELECT id,block_name,NULL,jsonb_build_object('campus_zone',campus_zone,'delivery_point',delivery_point_name,'active',is_active)
            FROM public.hostel_blocks WHERE p_kind='hostels' AND (p_hostel IS NULL OR id=p_hostel)
              AND strpos(lower(block_name),lower(coalesce(p_query,'')))>0
            UNION ALL SELECT c.id,c.subject_name,NULL,jsonb_build_object(
                'day',c.day_of_week,'starts',c.start_time,'ends',c.end_time,'active',c.is_active)
            FROM public.class_schedules c JOIN public.students s ON s.id=c.student_id
            WHERE p_kind='schedules' AND (p_hostel IS NULL OR s.hostel_id=p_hostel)
              AND strpos(lower(c.subject_name),lower(coalesce(p_query,'')))>0
            UNION ALL SELECT a.id,coalesce(p.tracking_number,'Unlabeled parcel'),a.created_at,
                jsonb_build_object('from',a.previous_status,'to',a.new_status,'actor_role',u.role)
            FROM public.parcel_audit_logs a JOIN public.parcels p ON p.id=a.parcel_id
            LEFT JOIN public.user_profiles u ON u.id=a.changed_by
            WHERE p_kind='audit' AND (p_hostel IS NULL OR p.hostel_block_id=p_hostel)
              AND strpos(lower(coalesce(p.tracking_number,'')||' '||coalesce(a.new_status,'')),lower(coalesce(p_query,'')))>0
        ), page AS (
            SELECT * FROM records ORDER BY happened DESC NULLS LAST,label,id
            LIMIT p_size OFFSET (p_page-1)*p_size
        )
        SELECT jsonb_build_object('total',(SELECT count(*) FROM records),
          'items',coalesce((SELECT jsonb_agg(to_jsonb(page) ORDER BY happened DESC NULLS LAST,label,id) FROM page),'[]'::jsonb))
    );
END;
$$;

CREATE FUNCTION public.admin_update_hostel_directory(
    p_admin uuid,p_entity text,p_id uuid,p_hostel uuid,p_room text,p_point text
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,pg_temp AS $$
DECLARE before_state jsonb; after_state jsonb;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.user_profiles WHERE id=p_admin AND role='admin') THEN RETURN 'forbidden'; END IF;
    IF p_entity='students' THEN
        IF p_hostel IS NULL OR p_room IS NULL OR length(btrim(p_room)) NOT BETWEEN 1 AND 32
           OR NOT EXISTS (SELECT 1 FROM public.hostel_blocks WHERE id=p_hostel AND is_active FOR SHARE)
        THEN RETURN 'invalid'; END IF;
        SELECT jsonb_build_object('hostel_id',hostel_id,'room',room_number) INTO before_state
        FROM public.students WHERE id=p_id FOR UPDATE;
        IF NOT FOUND THEN RETURN 'not_found'; END IF;
        UPDATE public.students SET hostel_id=p_hostel,room_number=btrim(p_room),updated_at=clock_timestamp() WHERE id=p_id;
        after_state := jsonb_build_object('hostel_id',p_hostel,'room',btrim(p_room));
    ELSIF p_entity='hostels' THEN
        IF p_point IS NULL OR length(btrim(p_point)) NOT BETWEEN 1 AND 120 THEN RETURN 'invalid'; END IF;
        SELECT jsonb_build_object('delivery_point',delivery_point_name) INTO before_state
        FROM public.hostel_blocks WHERE id=p_id FOR UPDATE;
        IF NOT FOUND THEN RETURN 'not_found'; END IF;
        UPDATE public.hostel_blocks SET delivery_point_name=btrim(p_point) WHERE id=p_id;
        after_state := jsonb_build_object('delivery_point',btrim(p_point));
    ELSE RETURN 'invalid';
    END IF;
    IF before_state IS DISTINCT FROM after_state THEN
        INSERT INTO public.admin_directory_audit(actor_id,entity,entity_id,changes)
        VALUES(p_admin,p_entity,p_id,jsonb_build_object('before',before_state,'after',after_state));
    END IF;
    RETURN 'ok';
END;
$$;

REVOKE ALL ON FUNCTION public.admin_directory_page(uuid,text,text,integer,integer,uuid),
    public.admin_update_hostel_directory(uuid,text,uuid,uuid,text,text) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.admin_directory_page(uuid,text,text,integer,integer,uuid),
    public.admin_update_hostel_directory(uuid,text,uuid,uuid,text,text) TO service_role;
DO $$
BEGIN
    IF EXISTS (
      SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace CROSS JOIN pg_roles r
      WHERE n.nspname='public' AND p.proname IN ('admin_parcel_analytics','admin_directory_page','admin_update_hostel_directory')
        AND (pg_has_role('anon',r.oid,'MEMBER') OR pg_has_role('authenticated',r.oid,'MEMBER'))
        AND has_function_privilege(r.oid,p.oid,'EXECUTE')
    ) THEN RAISE EXCEPTION 'Client-reachable analytics RPC'; END IF;
END;
$$;

COMMIT;
