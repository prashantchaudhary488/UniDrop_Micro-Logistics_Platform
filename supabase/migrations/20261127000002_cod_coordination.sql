BEGIN;
ALTER TABLE public.parcels ADD COLUMN payment_type text CHECK (payment_type IN ('prepaid','cod','unknown'));
CREATE TABLE public.cod_arrivals (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 student_id uuid NOT NULL REFERENCES public.students(id),
 tracking_number text NOT NULL CHECK (tracking_number ~ '^[A-Z0-9_-]{3,64}$'),
 courier text NOT NULL CHECK (length(courier) BETWEEN 1 AND 64),
 expected_id uuid REFERENCES public.expected_parcels(id),
 expected_amount numeric(12,2),
 actual_amount numeric(12,2) NOT NULL CHECK(actual_amount > 0 AND actual_amount <> 'NaN'::numeric),
 currency text NOT NULL DEFAULT 'INR' CHECK(currency='INR'),
 status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','confirmed','failed','cancelled','received')),
 requested_at timestamptz NOT NULL DEFAULT now(),
 confirmed_at timestamptz,
 confirmed_by uuid REFERENCES public.user_profiles(id),
 reference text CHECK(reference ~ '^[A-Za-z0-9_-]{1,64}$'),
 reason text CHECK(length(reason)<=200),
 parcel_id uuid UNIQUE REFERENCES public.parcels(id),
 CHECK ((confirmed_at IS NULL) = (confirmed_by IS NULL))
);
CREATE UNIQUE INDEX cod_active_tracking ON public.cod_arrivals(tracking_number) WHERE status IN ('pending','confirmed','failed');
CREATE INDEX cod_student_list ON public.cod_arrivals(student_id,requested_at DESC,id);
CREATE TABLE public.cod_events (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 arrival_id uuid NOT NULL REFERENCES public.cod_arrivals(id),
 actor_id uuid NOT NULL REFERENCES public.user_profiles(id),
 event text NOT NULL CHECK(event IN ('request','confirm','fail','cancel','reattempt','receive')),
 occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX cod_events_arrival ON public.cod_events(arrival_id,occurred_at DESC);
ALTER TABLE public.cod_arrivals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cod_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.cod_arrivals,public.cod_events FROM PUBLIC,anon,authenticated,service_role;

CREATE FUNCTION public.cod_guard_intake() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,public AS $$
BEGIN
 IF NOT pg_try_advisory_xact_lock(hashtextextended('cod:'||upper(btrim(NEW.tracking_number)),0)) THEN
   RAISE EXCEPTION 'COD_CONFLICT';
 END IF;
 IF EXISTS (SELECT FROM public.cod_arrivals WHERE tracking_number=upper(btrim(NEW.tracking_number))
            AND status IN ('pending','confirmed','failed')) THEN
   RAISE EXCEPTION 'COD_CONFLICT';
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER cod_guard_intake BEFORE INSERT ON public.parcels
 FOR EACH ROW EXECUTE FUNCTION public.cod_guard_intake();

CREATE FUNCTION public.cod_payment(p_actor uuid,p_action text,p_id uuid,p_fields jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE
 role_name text;
 owner_id uuid;
 item public.cod_arrivals;
 declaration public.expected_parcels;
 result jsonb;
 tracking text := p_fields->>'tracking_number';
 amount numeric := (p_fields->>'amount')::numeric;
BEGIN
 SELECT role::text INTO role_name FROM public.user_profiles WHERE id=p_actor;
 IF p_action='list' AND role_name='student' THEN
   SELECT id INTO owner_id FROM public.students WHERE user_id=p_actor;
   IF owner_id IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
 ELSIF role_name IS NULL OR role_name NOT IN ('hub_staff','admin') THEN
   RETURN '{"error":"forbidden"}';
 END IF;
 IF p_action='metrics' AND role_name='admin' THEN
   RETURN (SELECT jsonb_build_object(
     'prepaid_parcels',(SELECT count(*) FROM public.parcels WHERE payment_type='prepaid'),
     'cod_parcels',(SELECT count(*) FROM public.parcels WHERE payment_type='cod'),
     'pending',count(*) FILTER(WHERE status='pending'),
     'confirmed',count(*) FILTER(WHERE status IN ('confirmed','received')),
     'failed_or_cancelled',count(*) FILTER(WHERE status IN ('failed','cancelled')),
     'confirmed_value',coalesce(sum(actual_amount) FILTER(WHERE status IN ('confirmed','received')),0),
     'average_confirmation_seconds',CASE WHEN count(confirmed_at)>=2 THEN avg(extract(epoch FROM confirmed_at-requested_at)) END)
     FROM public.cod_arrivals);
 ELSIF p_action='metrics' THEN
   RETURN '{"error":"forbidden"}';
 ELSIF p_action='list' THEN
   RETURN (SELECT coalesce(jsonb_agg(to_jsonb(q) ORDER BY q.requested_at DESC,q.id),'[]') FROM (
     SELECT c.*, (SELECT coalesce(jsonb_agg(jsonb_build_object('event',e.event,'at',e.occurred_at)
        ORDER BY e.occurred_at DESC,e.id),'[]') FROM public.cod_events e WHERE e.arrival_id=c.id) AS history
     FROM public.cod_arrivals c WHERE (owner_id IS NULL OR c.student_id=owner_id)
       AND (tracking IS NULL OR c.tracking_number=tracking)
       AND (p_fields->>'status' IS NULL OR c.status=p_fields->>'status')
     ORDER BY c.requested_at DESC,c.id LIMIT 51 OFFSET coalesce((p_fields->>'offset')::integer,0)
   ) q);
 ELSIF p_action='request' THEN
   IF tracking IS NULL OR amount IS NULL OR amount <= 0 OR scale(amount)>2 OR amount>9999999999.99 THEN
      RETURN '{"error":"invalid"}';
   END IF;
   PERFORM pg_advisory_xact_lock(hashtextextended('cod:'||tracking,0));
   IF EXISTS (SELECT FROM public.parcels WHERE upper(btrim(tracking_number))=tracking) THEN RETURN '{"error":"conflict"}'; END IF;
   owner_id := (p_fields->>'student_id')::uuid;
   IF NOT EXISTS (SELECT FROM public.students WHERE id=owner_id) THEN RETURN '{"error":"missing"}'; END IF;
   IF p_fields->>'expected_id' IS NOT NULL THEN
      SELECT * INTO declaration FROM public.expected_parcels WHERE id=(p_fields->>'expected_id')::uuid FOR SHARE;
      IF NOT FOUND OR declaration.student_id<>owner_id OR declaration.normalized_tracking_number<>tracking
        OR declaration.status<>'expected' OR declaration.expected_delivery_date<(now() AT TIME ZONE 'Asia/Kolkata')::date
      THEN RETURN '{"error":"conflict"}'; END IF;
   END IF;
   INSERT INTO public.cod_arrivals(student_id,tracking_number,courier,expected_id,expected_amount,actual_amount)
    VALUES(owner_id,tracking,p_fields->>'courier',declaration.id,declaration.expected_cod_amount,amount) RETURNING * INTO item;
 ELSE
   IF p_action='receive' THEN
     SELECT tracking_number INTO tracking FROM public.cod_arrivals WHERE id=p_id;
     IF tracking IS NULL THEN RETURN '{"error":"missing"}'; END IF;
     PERFORM pg_advisory_xact_lock(hashtextextended('cod:'||tracking,0));
   END IF;
   SELECT * INTO item FROM public.cod_arrivals WHERE id=p_id FOR UPDATE;
   IF NOT FOUND THEN RETURN '{"error":"missing"}'; END IF;
   IF p_action='receive' AND item.status='confirmed' AND (p_fields->>'confirmed')::boolean IS TRUE THEN
      UPDATE public.cod_arrivals SET status='received' WHERE id=item.id;
      IF item.expected_id IS NULL THEN
        result := public.register_parcel_with_audit(item.tracking_number,item.courier,item.student_id,
           NULL,NULL,NULL,NULL,p_actor,jsonb_build_object('cod_arrival_id',item.id));
      ELSE
        result := public.register_expected_parcel_with_audit(item.expected_id,item.tracking_number,item.courier,item.student_id,
           NULL,NULL,NULL,NULL,p_actor,jsonb_build_object('cod_arrival_id',item.id));
      END IF;
      UPDATE public.parcels SET payment_type='cod' WHERE id=(result->>'id')::uuid;
      UPDATE public.cod_arrivals SET parcel_id=(result->>'id')::uuid WHERE id=item.id RETURNING * INTO item;
   ELSIF p_action='confirm' AND item.status='pending' AND (p_fields->>'confirmed')::boolean IS TRUE
      AND (item.expected_amount IS NULL OR item.expected_amount=item.actual_amount OR (p_fields->>'reviewed')::boolean IS TRUE) THEN
     UPDATE public.cod_arrivals SET status='confirmed',confirmed_at=now(),confirmed_by=p_actor,reference=p_fields->>'reference'
      WHERE id=item.id RETURNING * INTO item;
   ELSIF p_action IN ('fail','cancel') AND (item.status='pending' OR (p_action='cancel' AND item.status IN ('failed','confirmed')))
      AND length(trim(p_fields->>'reason'))>0 THEN
     UPDATE public.cod_arrivals SET status=CASE WHEN p_action='fail' THEN 'failed' ELSE 'cancelled' END,reason=p_fields->>'reason'
      WHERE id=item.id RETURNING * INTO item;
   ELSIF p_action='reattempt' AND item.status='failed' THEN
     UPDATE public.cod_arrivals SET status='pending',requested_at=now(),reason=NULL
      WHERE id=item.id RETURNING * INTO item;
   ELSE RETURN '{"error":"conflict"}';
   END IF;
 END IF;
 INSERT INTO public.cod_events(arrival_id,actor_id,event) VALUES(item.id,p_actor,p_action);
 RETURN to_jsonb(item);
EXCEPTION WHEN unique_violation THEN RETURN '{"error":"conflict"}';
WHEN raise_exception THEN
 IF SQLERRM IN ('DUPLICATE_TRACKING_NUMBER','EXPECTED_MATCH_CONFLICT','COD_CONFLICT') THEN RETURN '{"error":"conflict"}'; END IF;
 RAISE;
END $$;

CREATE FUNCTION public.register_prepaid_parcel(
 p_tracking_number text,p_courier_partner text,p_recipient_id uuid,p_recipient_name_raw text,
 p_recipient_phone_raw text,p_raw_ocr_text text,p_ocr_confidence numeric,p_intake_by uuid,
 p_audit_metadata jsonb,p_expected_id uuid
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE result jsonb;
BEGIN
 IF NOT EXISTS (SELECT FROM public.user_profiles WHERE id=p_intake_by AND role IN ('admin','hub_staff')) THEN
    RAISE EXCEPTION 'EXPECTED_MATCH_CONFLICT';
 END IF;
 IF p_expected_id IS NULL THEN
   result := public.register_parcel_with_audit(p_tracking_number,p_courier_partner,p_recipient_id,p_recipient_name_raw,
       p_recipient_phone_raw,p_raw_ocr_text,p_ocr_confidence,p_intake_by,p_audit_metadata);
 ELSE
   result := public.register_expected_parcel_with_audit(p_expected_id,p_tracking_number,p_courier_partner,p_recipient_id,
       p_recipient_name_raw,p_recipient_phone_raw,p_raw_ocr_text,p_ocr_confidence,p_intake_by,p_audit_metadata);
 END IF;
 UPDATE public.parcels SET payment_type='prepaid' WHERE id=(result->>'id')::uuid;
 RETURN result;
END $$;
REVOKE ALL ON FUNCTION public.cod_guard_intake(), public.cod_payment(uuid,text,uuid,jsonb),
 public.register_prepaid_parcel(text,text,uuid,text,text,text,numeric,uuid,jsonb,uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.cod_payment(uuid,text,uuid,jsonb),
 public.register_prepaid_parcel(text,text,uuid,text,text,text,numeric,uuid,jsonb,uuid) TO service_role;
COMMIT;
