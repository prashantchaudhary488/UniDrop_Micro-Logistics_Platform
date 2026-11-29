-- Run only after approving and verifying an isolated Phase 9 development database.
-- Execute as the migration owner, stop on errors, and ROLLBACK on error.
BEGIN;
CREATE FUNCTION pg_temp.reject_expected_receipt() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.event='receive' THEN RAISE EXCEPTION 'PHASE9A_SYNTHETIC_FAILURE'; END IF;
    RETURN NEW;
END;
$$;
DO $fixture$
DECLARE
    actor uuid := gen_random_uuid();
    staff uuid := gen_random_uuid();
    other_actor uuid := gen_random_uuid();
    student uuid := gen_random_uuid();
    other_student uuid := gen_random_uuid();
    suffix text := replace(gen_random_uuid()::text,'-','');
    tracking text := 'UD-9A-' || upper(suffix);
    fields jsonb;
    declaration jsonb;
    actual jsonb;
    item uuid;
BEGIN
    INSERT INTO auth.users(id,email) VALUES
        (actor,'ud-9a-student-'||suffix||'@example.invalid'),
        (other_actor,'ud-9a-other-'||suffix||'@example.invalid'),
        (staff,'ud-9a-staff-'||suffix||'@example.invalid');
    UPDATE public.user_profiles SET role='hub_staff' WHERE id=staff;
    INSERT INTO public.students(id,user_id,roll_number,full_name,email,phone,department,course,year) VALUES
        (student,actor,'UD-9A-'||suffix,'Synthetic student','ud-9a-student-'||suffix||'@example.invalid','0000000000','Synthetic','Synthetic',1),
        (other_student,other_actor,'UD-9A-OTHER-'||suffix,'Synthetic other','ud-9a-other-'||suffix||'@example.invalid','0000000000','Synthetic','Synthetic',1);
    fields := jsonb_build_object('shopping_platform','Synthetic','tracking_number',tracking,
        'expected_delivery_date',(now() AT TIME ZONE 'Asia/Kolkata')::date + 1,'payment_type','unknown');
    declaration := public.mutate_expected_parcel(actor,'create',NULL,fields);
    item := (declaration->>'id')::uuid;
    IF item IS NULL OR EXISTS (SELECT FROM public.parcels WHERE tracking_number=tracking) THEN
        RAISE EXCEPTION 'Expected declaration must preserve custody separation';
    END IF;
    IF (public.mutate_expected_parcel(actor,'create',NULL,fields)->>'error') IS DISTINCT FROM 'duplicate'
       OR (public.mutate_expected_parcel(other_actor,'cancel',item,NULL)->>'error') IS DISTINCT FROM 'missing' THEN
        RAISE EXCEPTION 'Duplicate or ownership check failed';
    END IF;
    BEGIN
        PERFORM public.register_expected_parcel_with_audit(item,tracking,NULL,other_student,'Synthetic',NULL,NULL,NULL,staff,NULL);
        RAISE EXCEPTION 'Expected recipient mismatch rejection';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'EXPECTED_MATCH_CONFLICT' THEN RAISE; END IF;
    END;
    CREATE TRIGGER phase9a_reject_receive BEFORE INSERT ON public.expected_parcel_events
      FOR EACH ROW EXECUTE FUNCTION pg_temp.reject_expected_receipt();
    BEGIN
        PERFORM public.register_expected_parcel_with_audit(item,tracking,NULL,student,'Synthetic',NULL,NULL,NULL,staff,NULL);
        RAISE EXCEPTION 'Expected synthetic failure did not occur';
    EXCEPTION WHEN raise_exception THEN
        IF SQLERRM <> 'PHASE9A_SYNTHETIC_FAILURE' THEN RAISE; END IF;
    END;
    IF EXISTS (SELECT FROM public.parcels WHERE tracking_number=tracking)
       OR NOT EXISTS (SELECT FROM public.expected_parcels WHERE id=item AND status='expected' AND matched_parcel_id IS NULL)
       OR EXISTS (SELECT FROM public.parcel_audit_logs WHERE metadata->>'expected_parcel_id'=item::text) THEN
        RAISE EXCEPTION 'Atomic rollback failed';
    END IF;
    DROP TRIGGER phase9a_reject_receive ON public.expected_parcel_events;
    actual := public.register_expected_parcel_with_audit(item,tracking,NULL,student,'Synthetic',NULL,NULL,NULL,staff,NULL);
    IF NOT EXISTS (SELECT FROM public.expected_parcels WHERE id=item AND status='received' AND matched_parcel_id=(actual->>'id')::uuid)
       OR (SELECT count(*) FROM public.expected_parcel_events WHERE expected_parcel_id=item AND event='receive')<>1
       OR (SELECT count(*) FROM public.parcel_audit_logs WHERE parcel_id=(actual->>'id')::uuid)<>1 THEN
        RAISE EXCEPTION 'Expected receipt or audit missing';
    END IF;
END;
$fixture$;
ROLLBACK;
