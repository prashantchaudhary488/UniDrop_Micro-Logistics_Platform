BEGIN;
CREATE FUNCTION public.import_student_timetable(
    p_actor uuid, p_mode text, p_revision text, p_classes jsonb
) RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,public SET lock_timeout='3s' AS $$
DECLARE
    owner_id uuid;
    revision text;
    item jsonb;
    result jsonb;
    added int := 0;
    skipped int := 0;
    replaced int := 0;
BEGIN
    SELECT s.id INTO owner_id FROM public.students s JOIN public.user_profiles u ON u.id=s.user_id
      WHERE u.id=p_actor AND u.role='student' FOR SHARE OF s,u;
    IF owner_id IS NULL THEN RETURN '{"error":"forbidden"}'; END IF;
    IF p_mode NOT IN ('preview','merge','replace') OR p_mode IS NULL THEN RETURN '{"error":"invalid"}'; END IF;
    IF p_mode <> 'preview' THEN
      IF jsonb_typeof(p_classes) IS DISTINCT FROM 'array' OR p_revision IS NULL THEN RETURN '{"error":"invalid"}'; END IF;
      IF jsonb_array_length(p_classes) NOT BETWEEN 1 AND 100 THEN RETURN '{"error":"invalid"}'; END IF;
      -- Serialize against manual writes, including writes from the existing RPC.
      LOCK TABLE public.class_schedules IN SHARE ROW EXCLUSIVE MODE;
    END IF;
    SELECT md5(coalesce(jsonb_agg(to_jsonb(c) ORDER BY c.id)::text,'[]')), count(*)
      INTO revision,replaced FROM public.class_schedules c WHERE student_id=owner_id AND is_active;
    IF p_mode='preview' THEN RETURN jsonb_build_object('revision',revision,'existing',replaced); END IF;
    IF p_revision IS DISTINCT FROM revision THEN RETURN '{"error":"stale"}'; END IF;
    IF p_mode='replace' THEN
      DELETE FROM public.class_schedules WHERE student_id=owner_id AND is_active;
    ELSE
      replaced := 0;
    END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(p_classes) LOOP
      -- Validate even exact duplicates using the same rules as the manual RPC.
      BEGIN
        result := public.mutate_student_timetable(p_actor,'add',NULL,item);
        IF result->>'error'='overlap' AND p_mode='merge' AND EXISTS (
          SELECT FROM public.class_schedules c WHERE c.student_id=owner_id AND c.is_active
            AND c.day_of_week=(item->>'day_of_week')::int
            AND c.start_time=(item->>'start_time')::time AND c.end_time=(item->>'end_time')::time
            AND c.subject_name=btrim(item->>'subject_name')
            AND c.room_or_lab IS NOT DISTINCT FROM nullif(btrim(item->>'room_or_lab'),'')
            AND c.faculty_name IS NOT DISTINCT FROM nullif(btrim(item->>'faculty_name'),'')
        ) THEN skipped := skipped+1;
        ELSIF result ? 'error' THEN
          RAISE EXCEPTION USING MESSAGE='TIMETABLE_IMPORT_' || (result->>'error');
        ELSE added := added+1;
        END IF;
      END;
    END LOOP;
    RETURN jsonb_build_object('added',added,'skipped',skipped,'replaced',replaced);
EXCEPTION WHEN raise_exception THEN
    IF SQLERRM IN ('TIMETABLE_IMPORT_overlap','TIMETABLE_IMPORT_invalid','TIMETABLE_IMPORT_forbidden') THEN
      RETURN jsonb_build_object('error',substr(SQLERRM,length('TIMETABLE_IMPORT_')+1));
    END IF;
    RAISE;
WHEN deadlock_detected OR lock_not_available THEN RETURN '{"error":"stale"}';
END $$;
REVOKE ALL ON FUNCTION public.import_student_timetable(uuid,text,text,jsonb) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.import_student_timetable(uuid,text,text,jsonb) TO service_role;
COMMIT;
