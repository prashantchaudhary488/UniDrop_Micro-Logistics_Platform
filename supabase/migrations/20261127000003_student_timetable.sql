BEGIN;
CREATE EXTENSION IF NOT EXISTS btree_gist WITH SCHEMA extensions;
ALTER TABLE public.class_schedules ADD COLUMN faculty_name text;
-- Half-open ranges allow adjoining classes. Existing active overlaps abort the migration.
ALTER TABLE public.class_schedules ADD CONSTRAINT class_schedules_active_no_overlap
    EXCLUDE USING gist (
        student_id WITH =,
        day_of_week WITH =,
        int8range((extract(epoch FROM start_time)*1000000)::bigint,
                  (extract(epoch FROM end_time)*1000000)::bigint,'[)') WITH &&
    ) WHERE (is_active);
REVOKE INSERT, UPDATE, DELETE ON public.class_schedules FROM PUBLIC, anon, authenticated, service_role;

CREATE FUNCTION public.mutate_student_timetable(p_actor uuid, p_action text, p_id uuid, p_fields jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public AS $$
DECLARE
    owner_id uuid;
    item public.class_schedules;
    subject text := btrim(p_fields->>'subject_name');
    room text := nullif(btrim(p_fields->>'room_or_lab'),'');
    faculty text := nullif(btrim(p_fields->>'faculty_name'),'');
    weekday integer;
    starts time;
    ends time;
BEGIN
    SELECT s.id INTO owner_id FROM public.students s JOIN public.user_profiles u ON u.id=s.user_id
    WHERE u.id=p_actor AND u.role='student'
    FOR SHARE OF s,u;
    IF owner_id IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF p_action='delete' THEN
        DELETE FROM public.class_schedules WHERE id=p_id AND student_id=owner_id AND is_active RETURNING * INTO item;
    ELSIF p_action IN ('add','update') THEN
        weekday := (p_fields->>'day_of_week')::integer;
        starts := (p_fields->>'start_time')::time;
        ends := (p_fields->>'end_time')::time;
        IF subject IS NULL OR length(subject) NOT BETWEEN 1 AND 120 OR weekday IS NULL OR weekday NOT BETWEEN 1 AND 7
           OR starts IS NULL OR ends IS NULL OR starts>=ends OR ends>=time '24:00'
           OR length(room)>100 OR length(faculty)>100
           OR p_fields->>'start_time' !~ '^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,6})?)?$'
           OR p_fields->>'end_time' !~ '^([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]{1,6})?)?$' THEN
            RETURN '{"error":"invalid"}';
        END IF;
        IF p_action='add' THEN
            INSERT INTO public.class_schedules(student_id,day_of_week,subject_name,start_time,end_time,room_or_lab,faculty_name)
            VALUES(owner_id,weekday,subject,starts,ends,room,faculty) RETURNING * INTO item;
        ELSE
            UPDATE public.class_schedules SET day_of_week=weekday,subject_name=subject,start_time=starts,end_time=ends,
                room_or_lab=room,faculty_name=faculty
            WHERE id=p_id AND student_id=owner_id AND is_active RETURNING * INTO item;
        END IF;
    ELSE RETURN '{"error":"invalid"}';
    END IF;
    IF item.id IS NULL THEN RETURN '{"error":"missing"}'; END IF;
    RETURN to_jsonb(item);
EXCEPTION
    WHEN exclusion_violation OR deadlock_detected THEN RETURN '{"error":"overlap"}';
    WHEN invalid_text_representation OR datetime_field_overflow OR invalid_datetime_format OR numeric_value_out_of_range
      THEN RETURN '{"error":"invalid"}';
END $$;

REVOKE ALL ON FUNCTION public.mutate_student_timetable(uuid,text,uuid,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.mutate_student_timetable(uuid,text,uuid,jsonb) TO service_role;
COMMIT;
