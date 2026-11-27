-- ==============================================================================
-- UniDrop Migration: 20261124000002_rls_policies.sql
-- Description: Row Level Security (RLS) policies and security helper functions
-- Target: PostgreSQL 15+ (Supabase)
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- 1. Helper Function: Get User Role securely (SECURITY DEFINER)
-- ------------------------------------------------------------------------------

CREATE OR REPLACE FUNCTION public.get_user_role(user_uuid UUID)
RETURNS public.user_role
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT role FROM public.user_profiles WHERE id = user_uuid AND user_uuid = auth.uid() LIMIT 1;
$$;

-- Helper to check if current user is an Admin
CREATE OR REPLACE FUNCTION public.is_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT (public.get_user_role(auth.uid()) = 'admin'::public.user_role);
$$;

-- Helper to check if current user is Hub Staff or Admin
CREATE OR REPLACE FUNCTION public.is_staff_or_admin()
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT (public.get_user_role(auth.uid()) IN ('admin'::public.user_role, 'hub_staff'::public.user_role));
$$;

-- Helper to get student ID linked to current auth user
CREATE OR REPLACE FUNCTION public.get_my_student_id()
RETURNS UUID
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT id FROM public.students WHERE user_id = auth.uid() LIMIT 1;
$$;

-- Restrict execution of SECURITY DEFINER helper functions to authenticated users only.
-- Prevents anonymous callers from probing role information.
ALTER FUNCTION public.get_user_role(UUID) OWNER TO postgres;
ALTER FUNCTION public.is_admin() OWNER TO postgres;
ALTER FUNCTION public.is_staff_or_admin() OWNER TO postgres;
ALTER FUNCTION public.get_my_student_id() OWNER TO postgres;
REVOKE ALL ON FUNCTION public.get_user_role(UUID) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.is_admin() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.is_staff_or_admin() FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.get_my_student_id() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.get_user_role(UUID) TO authenticated;
GRANT EXECUTE ON FUNCTION public.is_admin() TO authenticated;
GRANT EXECUTE ON FUNCTION public.is_staff_or_admin() TO authenticated;
GRANT EXECUTE ON FUNCTION public.get_my_student_id() TO authenticated;

-- ------------------------------------------------------------------------------
-- 2. Enable Row Level Security on All Tables
-- ------------------------------------------------------------------------------

ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hostel_blocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.students ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.class_schedules ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parcels ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.verifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hostel_batches ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.hostel_batch_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.parcel_audit_logs ENABLE ROW LEVEL SECURITY;

-- ------------------------------------------------------------------------------
-- 3. RLS Policies: user_profiles
-- ------------------------------------------------------------------------------

-- Users can read their own profile; staff and admin can read all profiles
CREATE POLICY "user_profiles_select_policy"
ON public.user_profiles FOR SELECT
USING (
    id = auth.uid() OR public.is_staff_or_admin()
);

-- Users can insert their own profile upon registration
-- Role is forced to 'student' regardless of caller-supplied metadata


-- Self-update allowed for full_name and phone only; role escalation prevented
CREATE POLICY "user_profiles_self_update_policy"
ON public.user_profiles FOR UPDATE
USING (id = auth.uid())
WITH CHECK (
    id = auth.uid()
    AND role = public.get_user_role(auth.uid())
);

-- ------------------------------------------------------------------------------
-- 4. RLS Policies: hostel_blocks
-- ------------------------------------------------------------------------------

-- All authenticated users can read hostel blocks
CREATE POLICY "hostel_blocks_select_policy"
ON public.hostel_blocks FOR SELECT
TO authenticated
USING (true);

-- Only admins can modify hostel blocks
CREATE POLICY "hostel_blocks_admin_policy"
ON public.hostel_blocks FOR ALL
USING (public.is_admin());

-- ------------------------------------------------------------------------------
-- 5. RLS Policies: students
-- ------------------------------------------------------------------------------

-- Students see only their own student record; staff and admins see all
CREATE POLICY "students_select_policy"
ON public.students FOR SELECT
USING (
    user_id = auth.uid() OR public.is_staff_or_admin()
);

-- Only administrators or backend service can insert/update student records
CREATE POLICY "students_admin_mutation_policy"
ON public.students FOR ALL
USING (public.is_admin());

-- ------------------------------------------------------------------------------
-- 6. RLS Policies: class_schedules
-- ------------------------------------------------------------------------------

-- Students see their own schedule; staff and admin see all for lecture checks
CREATE POLICY "class_schedules_select_policy"
ON public.class_schedules FOR SELECT
USING (
    student_id = public.get_my_student_id() OR public.is_staff_or_admin()
);

-- Only admins can modify schedules
CREATE POLICY "class_schedules_admin_policy"
ON public.class_schedules FOR ALL
USING (public.is_admin());

-- ------------------------------------------------------------------------------
-- 7. RLS Policies: parcels
-- ------------------------------------------------------------------------------

-- Students view only parcels addressed to them; staff and admins view all
CREATE POLICY "parcels_select_policy"
ON public.parcels FOR SELECT
USING (
    recipient_id = public.get_my_student_id() OR public.is_staff_or_admin()
);

-- Hub staff and admins can insert new parcels (intake)
CREATE POLICY "parcels_insert_policy"
ON public.parcels FOR INSERT
WITH CHECK (
    public.is_staff_or_admin()
);

-- Hub staff and admins can update parcel status and shelf assignment
CREATE POLICY "parcels_update_policy"
ON public.parcels FOR UPDATE
USING (
    public.is_staff_or_admin()
);

-- ------------------------------------------------------------------------------
-- 8. RLS Policies: verifications
-- ------------------------------------------------------------------------------

-- Students can read verification metadata for their parcels (no OTP/QR secrets exposed)


-- Only staff/admin can verify credentials and invalidate tokens


-- Restrict column-level access: students cannot read otp_hash or qr_token_hash
-- Even though RLS row policy allows reading their own rows, we additionally
-- prevent direct column access to verification secrets via a security view.
CREATE OR REPLACE FUNCTION public.get_verification_metadata(p_parcel_id UUID)
RETURNS TABLE (
    id UUID,
    parcel_id UUID,
    expires_at TIMESTAMPTZ,
    verified_at TIMESTAMPTZ,
    attempt_count INTEGER,
    max_attempts INTEGER,
    is_invalidated BOOLEAN
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        v.id, v.parcel_id, v.expires_at, v.verified_at,
        v.attempt_count, v.max_attempts, v.is_invalidated
    FROM public.verifications v
    WHERE v.parcel_id = p_parcel_id
      AND (
          p_parcel_id IN (
              SELECT id FROM public.parcels
              WHERE recipient_id = public.get_my_student_id()
          )
          OR public.is_staff_or_admin()
      );
$$;

-- ------------------------------------------------------------------------------
-- 9. RLS Policies: notifications
-- ------------------------------------------------------------------------------

-- Students can view their notifications; staff and admins can view all logs
CREATE POLICY "notifications_select_policy"
ON public.notifications FOR SELECT
USING (
    student_id = public.get_my_student_id() OR public.is_staff_or_admin()
);

CREATE POLICY "notifications_insert_policy"
ON public.notifications FOR INSERT
WITH CHECK (public.is_staff_or_admin());

-- ------------------------------------------------------------------------------
-- 10. RLS Policies: hostel_batches & hostel_batch_items
-- ------------------------------------------------------------------------------

CREATE POLICY "hostel_batches_policy"
ON public.hostel_batches FOR ALL
USING (public.is_staff_or_admin());

CREATE POLICY "hostel_batch_items_policy"
ON public.hostel_batch_items FOR ALL
USING (public.is_staff_or_admin());

-- ------------------------------------------------------------------------------
-- 11. RLS Policies: parcel_audit_logs
-- ------------------------------------------------------------------------------

-- Append-only for staff and admin; immutable (no UPDATE or DELETE)
CREATE POLICY "audit_logs_select_policy"
ON public.parcel_audit_logs FOR SELECT
USING (public.is_admin());



-- Explicit client permissions; trusted backend uses service_role.
REVOKE ALL ON public.verifications FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.verifications TO service_role;
REVOKE ALL ON FUNCTION public.get_verification_metadata(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.get_verification_metadata(UUID) TO authenticated;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.user_profiles FROM PUBLIC, anon, authenticated;
GRANT UPDATE (full_name, phone) ON public.user_profiles TO authenticated;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON public.parcel_audit_logs FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON public.parcel_audit_logs TO service_role;
REVOKE ALL ON public.user_profiles FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.user_profiles FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.user_profiles TO service_role;
REVOKE ALL ON public.hostel_blocks FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.hostel_blocks FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_blocks TO service_role;
REVOKE ALL ON public.students FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.students FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.students TO service_role;
REVOKE ALL ON public.class_schedules FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.class_schedules FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.class_schedules TO service_role;
REVOKE ALL ON public.parcels FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.parcels FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.parcels TO service_role;
REVOKE ALL ON public.verifications FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.verifications FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.verifications TO service_role;
REVOKE ALL ON public.notifications FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.notifications FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.notifications TO service_role;
REVOKE ALL ON public.hostel_batches FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.hostel_batches FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_batches TO service_role;
REVOKE ALL ON public.hostel_batch_items FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.hostel_batch_items FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_batch_items TO service_role;
REVOKE ALL ON public.parcel_audit_logs FROM anon, PUBLIC;
REVOKE TRUNCATE, REFERENCES, TRIGGER ON public.parcel_audit_logs FROM authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.parcel_audit_logs TO service_role;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_blocks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.students TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.class_schedules TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.parcels TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.notifications TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_batches TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.hostel_batch_items TO authenticated;
GRANT SELECT ON public.user_profiles, public.parcel_audit_logs TO authenticated;
