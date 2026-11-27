-- ==============================================================================
-- UniDrop Migration: 20261124000001_initial_schema.sql
-- Description: Core tables, enumerations, foreign keys, constraints, and indexes
-- Target: PostgreSQL 15+ (Supabase)
-- ==============================================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ------------------------------------------------------------------------------
-- 1. Custom Enumerated Types
-- ------------------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE public.user_role AS ENUM (
        'admin',
        'hub_staff',
        'student',
        'hostel_runner'
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

DO $$ BEGIN
    CREATE TYPE public.parcel_status AS ENUM (
        'received',          -- Arrived at central campus gate/hub
        'scanned',           -- Label OCR processed
        'verified',          -- Recipient matched & confirmed by staff
        'notified',          -- Student notified (or notification scheduled)
        'ready_for_pickup',  -- Available at hub counter
        'hostel_dispatch',   -- Batched for hostel block micro-logistics
        'collected',         -- Successfully picked up by student
        'delivered',         -- Delivered at hostel block counter
        'exception'          -- Label unreadable, recipient unmapped, or dispute
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

DO $$ BEGIN
    CREATE TYPE public.notification_channel AS ENUM (
        'whatsapp',
        'mock_sms',
        'email'
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

DO $$ BEGIN
    CREATE TYPE public.delivery_status AS ENUM (
        'pending',
        'scheduled',
        'mock_logged',       -- Successfully captured in local mock engine
        'mock_dispatched',   -- Simulated local delivery
        'whatsapp_sent',     -- Dispatched to Meta WhatsApp Cloud API
        'whatsapp_delivered',-- Confirmed delivery webhook from Meta
        'failed'             -- Delivery failed / rejected
    );
EXCEPTION
    WHEN duplicate_object THEN null;
END $$;

-- ------------------------------------------------------------------------------
-- 2. User Profiles Table (Linked to Supabase Auth auth.users)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.user_profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    role public.user_role NOT NULL DEFAULT 'student',
    phone TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_user_profiles_role ON public.user_profiles(role);
CREATE INDEX IF NOT EXISTS idx_user_profiles_email ON public.user_profiles(email);

-- ------------------------------------------------------------------------------
-- 3. Hostel Blocks Table (GLA Campus Residential Buildings)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.hostel_blocks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    block_name TEXT NOT NULL UNIQUE,
    campus_zone TEXT NOT NULL,           -- e.g. "Main Campus", "South Campus"
    delivery_point_name TEXT NOT NULL,   -- e.g. "Block A Reception Desk"
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

-- ------------------------------------------------------------------------------
-- 4. Students Directory Table
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.students (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID UNIQUE REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    roll_number TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT NOT NULL,
    department TEXT NOT NULL,            -- e.g. "Computer Science & Engineering"
    course TEXT NOT NULL,                -- e.g. "B.Tech CSE"
    year INTEGER NOT NULL CHECK (year BETWEEN 1 AND 5),
    hostel_id UUID REFERENCES public.hostel_blocks(id) ON DELETE SET NULL,
    room_number TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_students_phone ON public.students(phone);
CREATE INDEX IF NOT EXISTS idx_students_roll_number ON public.students(roll_number);
CREATE INDEX IF NOT EXISTS idx_students_hostel ON public.students(hostel_id);
CREATE INDEX IF NOT EXISTS idx_students_user_id ON public.students(user_id);

-- ------------------------------------------------------------------------------
-- 5. Class Schedules Table (Weekly lecture timetables for lecture-aware alerts)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.class_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id UUID NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 1 AND 7), -- 1=Monday, 7=Sunday
    subject_name TEXT NOT NULL,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    room_or_lab TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT chk_schedule_time_order CHECK (end_time > start_time)
);

CREATE INDEX IF NOT EXISTS idx_class_schedules_lookup
ON public.class_schedules(student_id, day_of_week, start_time, end_time);

-- ------------------------------------------------------------------------------
-- 6. Parcels Table (Central tracking record for incoming packages)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.parcels (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tracking_number TEXT,
    courier_partner TEXT NOT NULL DEFAULT 'Other',
    recipient_id UUID REFERENCES public.students(id) ON DELETE SET NULL,
    recipient_name_raw TEXT,
    recipient_phone_raw TEXT,
    raw_ocr_text TEXT,
    label_image_url TEXT,
    ocr_confidence NUMERIC(4, 3) CHECK (ocr_confidence BETWEEN 0.000 AND 1.000),
    status public.parcel_status NOT NULL DEFAULT 'received',
    shelf_location TEXT,
    hostel_block_id UUID REFERENCES public.hostel_blocks(id) ON DELETE SET NULL,
    intake_by UUID REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    received_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    exception_reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_parcels_status ON public.parcels(status);
CREATE INDEX IF NOT EXISTS idx_parcels_recipient ON public.parcels(recipient_id);
CREATE INDEX IF NOT EXISTS idx_parcels_tracking ON public.parcels(tracking_number);
CREATE INDEX IF NOT EXISTS idx_parcels_received_at ON public.parcels(received_at DESC);

-- ------------------------------------------------------------------------------
-- 7. Verifications Table (Keyed HMAC-SHA256 hashed OTP & signed QR tokens)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.verifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parcel_id UUID NOT NULL UNIQUE REFERENCES public.parcels(id) ON DELETE CASCADE,
    otp_hash TEXT NOT NULL,                     -- Keyed HMAC-SHA256 hash using server-side pepper
    qr_token_hash TEXT NOT NULL,                -- Hash of dynamic verification token
    expires_at TIMESTAMPTZ NOT NULL,            -- Short-lived timestamp (default 10 mins)
    verified_at TIMESTAMPTZ,
    verified_by UUID REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 5,
    is_invalidated BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_verifications_parcel ON public.verifications(parcel_id);

-- ------------------------------------------------------------------------------
-- 8. Notifications Table (Dispatch queue and history for WhatsApp / Mock alerts)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parcel_id UUID NOT NULL REFERENCES public.parcels(id) ON DELETE CASCADE,
    student_id UUID NOT NULL REFERENCES public.students(id) ON DELETE CASCADE,
    channel public.notification_channel NOT NULL DEFAULT 'whatsapp',
    recipient_phone TEXT NOT NULL,
    message_template_name TEXT NOT NULL,
    message_body TEXT NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    sent_at TIMESTAMPTZ,
    delivery_status public.delivery_status NOT NULL DEFAULT 'pending',
    failure_reason TEXT,
    mock_flag BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_notifications_status ON public.notifications(delivery_status, scheduled_for);
CREATE INDEX IF NOT EXISTS idx_notifications_student ON public.notifications(student_id);

-- ------------------------------------------------------------------------------
-- 9. Hostel Micro-Logistics Batches Table
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.hostel_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    hostel_block_id UUID NOT NULL REFERENCES public.hostel_blocks(id) ON DELETE CASCADE,
    created_by UUID REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    assigned_runner_id UUID REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'prepared', -- prepared, in_transit, delivered
    batch_manifest_code TEXT NOT NULL UNIQUE,
    total_parcels INTEGER NOT NULL DEFAULT 0,
    dispatched_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE TABLE IF NOT EXISTS public.hostel_batch_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id UUID NOT NULL REFERENCES public.hostel_batches(id) ON DELETE CASCADE,
    parcel_id UUID NOT NULL REFERENCES public.parcels(id) ON DELETE CASCADE,
    scanned_at_hostel BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now()),
    CONSTRAINT uq_batch_parcel UNIQUE (batch_id, parcel_id)
);

-- ------------------------------------------------------------------------------
-- 10. Parcel Audit Logs Table (Tamper-evident append-only lifecycle event trail)
-- ------------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS public.parcel_audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    parcel_id UUID NOT NULL REFERENCES public.parcels(id) ON DELETE RESTRICT,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    changed_by UUID REFERENCES public.user_profiles(id) ON DELETE SET NULL,
    change_reason TEXT,
    metadata JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT timezone('utc', now())
);

CREATE INDEX IF NOT EXISTS idx_audit_parcel ON public.parcel_audit_logs(parcel_id);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON public.parcel_audit_logs(created_at DESC);

-- ------------------------------------------------------------------------------
-- 11. Supabase Auth Automatic Profile Provisioning Trigger
-- ------------------------------------------------------------------------------

-- Automatically creates a public.user_profiles row whenever a new user signs up
-- in Supabase Auth (auth.users). SECURITY: Role is forced to 'student'.
-- No automatic student linking based solely on unverified email addresses.
-- Student-to-user linking must be performed by an administrator via a trusted
-- RPC or by updating the students record after email confirmation.
CREATE OR REPLACE FUNCTION public.handle_new_auth_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    INSERT INTO public.user_profiles (id, email, full_name, role)
    VALUES (
        NEW.id,
        NEW.email,
        COALESCE(NEW.raw_user_meta_data->>'full_name', split_part(NEW.email, '@', 1)),
        'student'::public.user_role
    )
    ON CONFLICT (id) DO UPDATE SET
        email = EXCLUDED.email,
        full_name = EXCLUDED.full_name;

    RETURN NEW;
END;
$$;

-- Trusted administrative student-to-user linking.
-- Only callable by service_role or postgres. Prevents duplicate mappings.
CREATE OR REPLACE FUNCTION public.admin_link_student_to_user(p_student_id UUID, p_user_id UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM public.students
        WHERE user_id = p_user_id AND id <> p_student_id
    ) THEN
        RAISE EXCEPTION 'User is already linked to another student.';
    END IF;

    UPDATE public.students
    SET user_id = p_user_id, updated_at = timezone('utc', now())
    WHERE id = p_student_id AND (user_id IS NULL OR user_id = p_user_id)
      AND EXISTS (SELECT 1 FROM public.user_profiles WHERE id = p_user_id AND role = 'student');

    RETURN FOUND;
END;
$$;
DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_auth_user();

REVOKE ALL ON FUNCTION public.handle_new_auth_user() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.admin_link_student_to_user(UUID, UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.admin_link_student_to_user(UUID, UUID) TO service_role;
