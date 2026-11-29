BEGIN;
CREATE TABLE public.expected_parcels (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id uuid NOT NULL REFERENCES public.students(id) ON DELETE RESTRICT,
    shopping_platform text NOT NULL CHECK (length(btrim(shopping_platform)) BETWEEN 1 AND 64),
    courier_name text CHECK (length(courier_name) <= 64),
    tracking_number text NOT NULL CHECK (length(tracking_number) <= 64),
    normalized_tracking_number text GENERATED ALWAYS AS
      (upper(regexp_replace(tracking_number, '[[:space:]]+', '', 'g'))) STORED,
    expected_delivery_date date NOT NULL,
    payment_type text NOT NULL CHECK (payment_type IN ('prepaid','cod','unknown')),
    expected_cod_amount numeric(12,2),
    notes text CHECK (length(notes) <= 500),
    status text NOT NULL DEFAULT 'expected' CHECK (status IN ('expected','matched','received','cancelled','expired')),
    matched_parcel_id uuid UNIQUE REFERENCES public.parcels(id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    matched_at timestamptz,
    cancelled_at timestamptz,
    CHECK (normalized_tracking_number ~ '^[A-Z0-9_-]{3,64}$'),
    CHECK ((payment_type = 'cod' AND expected_cod_amount IS NOT NULL AND expected_cod_amount > 0)
           OR (payment_type <> 'cod' AND expected_cod_amount IS NULL)),
    CHECK ((status IN ('matched','received')) = (matched_parcel_id IS NOT NULL)),
    CHECK ((matched_parcel_id IS NOT NULL) = (matched_at IS NOT NULL)),
    CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL))
);
CREATE UNIQUE INDEX expected_parcels_student_tracking_active
    ON public.expected_parcels(student_id, normalized_tracking_number) WHERE status = 'expected';
CREATE INDEX expected_parcels_tracking ON public.expected_parcels(normalized_tracking_number);
CREATE INDEX expected_parcels_student_page ON public.expected_parcels(student_id, created_at DESC, id DESC);
CREATE INDEX expected_parcels_page ON public.expected_parcels(created_at DESC, id DESC);

CREATE TABLE public.expected_parcel_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    expected_parcel_id uuid NOT NULL REFERENCES public.expected_parcels(id) ON DELETE RESTRICT,
    actor_id uuid NOT NULL REFERENCES public.user_profiles(id) ON DELETE RESTRICT,
    event text NOT NULL CHECK (event IN ('create','update','cancel','receive')),
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.expected_parcels ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.expected_parcel_events ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.expected_parcels, public.expected_parcel_events FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT ON public.expected_parcels TO service_role;

CREATE VIEW public.expected_parcel_list WITH (security_invoker=true) AS
SELECT e.id,e.student_id,e.shopping_platform,e.courier_name,e.tracking_number,
    e.normalized_tracking_number,e.expected_delivery_date,e.payment_type,e.expected_cod_amount,
    e.notes,e.created_at,e.updated_at,e.matched_parcel_id,e.matched_at,e.cancelled_at,
    CASE WHEN e.status='expected' AND e.expected_delivery_date < (now() AT TIME ZONE 'Asia/Kolkata')::date
         THEN 'expired' ELSE e.status END AS status, s.full_name AS recipient_name
FROM public.expected_parcels e JOIN public.students s ON s.id=e.student_id;
REVOKE ALL ON public.expected_parcel_list FROM PUBLIC, anon, authenticated;
GRANT SELECT ON public.expected_parcel_list TO service_role;

CREATE FUNCTION public.mutate_expected_parcel(p_actor uuid, p_action text, p_id uuid, p_fields jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE
    owner_id uuid;
    item public.expected_parcels;
    today date := (now() AT TIME ZONE 'Asia/Kolkata')::date;
BEGIN
    SELECT s.id INTO owner_id
    FROM public.students s JOIN public.user_profiles u ON u.id = s.user_id
    WHERE u.id = p_actor AND u.role = 'student';
    IF owner_id IS NULL THEN RETURN jsonb_build_object('error','forbidden'); END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('expected:' || owner_id::text, 0));
    IF p_action NOT IN ('create','update','cancel') OR p_action IS NULL THEN
        RETURN jsonb_build_object('error','invalid');
    END IF;
    IF p_action <> 'create' THEN
        SELECT * INTO item FROM public.expected_parcels WHERE id = p_id AND student_id = owner_id FOR UPDATE;
        IF NOT FOUND THEN RETURN jsonb_build_object('error','missing'); END IF;
        IF item.status <> 'expected' OR item.expected_delivery_date < today THEN
            RETURN jsonb_build_object('error','ineligible');
        END IF;
    END IF;
    IF p_action = 'cancel' THEN
        UPDATE public.expected_parcels SET status='cancelled', cancelled_at=now(), updated_at=now()
        WHERE id=item.id RETURNING * INTO item;
    ELSE
        IF (p_fields->>'expected_delivery_date')::date < today THEN
            RETURN jsonb_build_object('error','invalid');
        END IF;
        UPDATE public.expected_parcels SET status='expired', updated_at=now()
        WHERE student_id=owner_id AND status='expected' AND expected_delivery_date < today
          AND normalized_tracking_number=upper(regexp_replace(p_fields->>'tracking_number','[[:space:]]+','','g'));
        IF p_action = 'create' THEN
            INSERT INTO public.expected_parcels(student_id,shopping_platform,courier_name,tracking_number,
                expected_delivery_date,payment_type,expected_cod_amount,notes)
            VALUES(owner_id,p_fields->>'shopping_platform',p_fields->>'courier_name',p_fields->>'tracking_number',
                (p_fields->>'expected_delivery_date')::date,p_fields->>'payment_type',
                (p_fields->>'expected_cod_amount')::numeric,p_fields->>'notes') RETURNING * INTO item;
        ELSE
            UPDATE public.expected_parcels SET shopping_platform=p_fields->>'shopping_platform',
                courier_name=p_fields->>'courier_name',tracking_number=p_fields->>'tracking_number',
                expected_delivery_date=(p_fields->>'expected_delivery_date')::date,
                payment_type=p_fields->>'payment_type',expected_cod_amount=(p_fields->>'expected_cod_amount')::numeric,
                notes=p_fields->>'notes',updated_at=now() WHERE id=item.id RETURNING * INTO item;
        END IF;
    END IF;
    INSERT INTO public.expected_parcel_events(expected_parcel_id,actor_id,event) VALUES(item.id,p_actor,p_action);
    RETURN to_jsonb(item);
EXCEPTION WHEN unique_violation THEN
    RETURN jsonb_build_object('error','duplicate');
END;
$$;

CREATE FUNCTION public.register_expected_parcel_with_audit(
    p_expected_id uuid, p_tracking_number text, p_courier_partner text, p_recipient_id uuid,
    p_recipient_name_raw text, p_recipient_phone_raw text, p_raw_ocr_text text,
    p_ocr_confidence numeric, p_intake_by uuid, p_audit_metadata jsonb
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE item public.expected_parcels;
        registered jsonb;
BEGIN
    IF NOT EXISTS (SELECT FROM public.user_profiles WHERE id=p_intake_by AND role IN ('hub_staff','admin')) THEN
        RAISE EXCEPTION 'EXPECTED_MATCH_CONFLICT';
    END IF;
    SELECT * INTO item FROM public.expected_parcels WHERE id=p_expected_id FOR UPDATE;
    IF NOT FOUND OR item.status <> 'expected' OR item.student_id IS DISTINCT FROM p_recipient_id
        OR item.normalized_tracking_number IS DISTINCT FROM p_tracking_number
        OR item.expected_delivery_date < (now() AT TIME ZONE 'Asia/Kolkata')::date THEN
        RAISE EXCEPTION 'EXPECTED_MATCH_CONFLICT';
    END IF;
    registered := public.register_parcel_with_audit(p_tracking_number,p_courier_partner,p_recipient_id,
        p_recipient_name_raw,p_recipient_phone_raw,p_raw_ocr_text,p_ocr_confidence,p_intake_by,
        coalesce(p_audit_metadata,'{}'::jsonb) || jsonb_build_object('expected_parcel_id',item.id));
    UPDATE public.expected_parcels SET status='received',matched_parcel_id=(registered->>'id')::uuid,
        matched_at=now(),updated_at=now() WHERE id=item.id;
    INSERT INTO public.expected_parcel_events(expected_parcel_id,actor_id,event) VALUES(item.id,p_intake_by,'receive');
    RETURN registered;
END;
$$;
REVOKE ALL ON FUNCTION public.mutate_expected_parcel(uuid,text,uuid,jsonb),
    public.register_expected_parcel_with_audit(uuid,text,text,uuid,text,text,text,numeric,uuid,jsonb)
    FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.mutate_expected_parcel(uuid,text,uuid,jsonb),
    public.register_expected_parcel_with_audit(uuid,text,text,uuid,text,text,text,numeric,uuid,jsonb)
    TO service_role;
COMMIT;
