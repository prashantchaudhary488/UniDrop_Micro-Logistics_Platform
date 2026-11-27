-- ==============================================================================
-- UniDrop Migration: 20261125000001_parcel_registration_atomic.sql
-- Description: Unique tracking number constraint and atomic parcel + audit RPC
-- Note: Prepared for Phase 3G; review and apply explicitly to live Supabase.
-- ==============================================================================

-- 1. Prevent duplicate non-empty tracking numbers (case-insensitive)
CREATE UNIQUE INDEX IF NOT EXISTS uq_parcels_tracking_number_norm
ON public.parcels (UPPER(TRIM(tracking_number)))
WHERE tracking_number IS NOT NULL AND TRIM(tracking_number) <> '';

-- 2. Drop prior signature if present and create atomic parcel + audit RPC
DROP FUNCTION IF EXISTS public.register_parcel_with_audit(
    TEXT, TEXT, UUID, TEXT, TEXT, TEXT, NUMERIC, UUID, UUID, JSONB
);

CREATE OR REPLACE FUNCTION public.register_parcel_with_audit(
    p_tracking_number TEXT,
    p_courier_partner TEXT,
    p_recipient_id UUID,
    p_recipient_name_raw TEXT,
    p_recipient_phone_raw TEXT,
    p_raw_ocr_text TEXT,
    p_ocr_confidence NUMERIC(4, 3),
    p_intake_by UUID,
    p_audit_metadata JSONB DEFAULT '{}'::jsonb
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_parcel_id UUID;
    v_hostel_block_id UUID;
    v_received_at TIMESTAMPTZ := now();
    v_norm_tracking TEXT := NULLIF(UPPER(TRIM(COALESCE(p_tracking_number, ''))), '');
BEGIN
    -- Reject empty tracking numbers
    IF v_norm_tracking IS NULL THEN
        RAISE EXCEPTION 'INVALID_TRACKING_NUMBER';
    END IF;

    -- Derive hostel ID from authoritative student record
    SELECT hostel_id INTO v_hostel_block_id
    FROM public.students
    WHERE id = p_recipient_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'STUDENT_NOT_FOUND';
    END IF;

    -- Verify staff user exists and has hub_staff or admin role
    IF NOT EXISTS (
        SELECT 1 FROM public.user_profiles
        WHERE id = p_intake_by AND role IN ('admin'::public.user_role, 'hub_staff'::public.user_role)
    ) THEN
        RAISE EXCEPTION 'UNAUTHORIZED_STAFF';
    END IF;

    INSERT INTO public.parcels (
        tracking_number,
        courier_partner,
        recipient_id,
        recipient_name_raw,
        recipient_phone_raw,
        raw_ocr_text,
        ocr_confidence,
        status,
        hostel_block_id,
        intake_by,
        received_at
    )
    VALUES (
        v_norm_tracking,
        COALESCE(NULLIF(TRIM(p_courier_partner), ''), 'Other'),
        p_recipient_id,
        NULLIF(TRIM(p_recipient_name_raw), ''),
        NULLIF(TRIM(p_recipient_phone_raw), ''),
        NULLIF(TRIM(p_raw_ocr_text), ''),
        p_ocr_confidence,
        'verified'::public.parcel_status,
        v_hostel_block_id,
        p_intake_by,
        v_received_at
    )
    RETURNING id INTO v_parcel_id;

    INSERT INTO public.parcel_audit_logs (
        parcel_id,
        previous_status,
        new_status,
        changed_by,
        change_reason,
        metadata
    )
    VALUES (
        v_parcel_id,
        NULL,
        'verified',
        p_intake_by,
        'Staff confirmed OCR parcel registration',
        COALESCE(p_audit_metadata, '{}'::jsonb)
    );

    RETURN jsonb_build_object(
        'id', v_parcel_id,
        'parcel_id', v_parcel_id,
        'tracking_number', v_norm_tracking,
        'status', 'verified',
        'recipient_id', p_recipient_id,
        'registered_by', p_intake_by,
        'hostel_block_id', v_hostel_block_id,
        'received_at', v_received_at
    );
EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'DUPLICATE_TRACKING_NUMBER';
END;
$$;

REVOKE ALL ON FUNCTION public.register_parcel_with_audit(
    TEXT, TEXT, UUID, TEXT, TEXT, TEXT, NUMERIC, UUID, JSONB
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.register_parcel_with_audit(
    TEXT, TEXT, UUID, TEXT, TEXT, TEXT, NUMERIC, UUID, JSONB
) TO service_role;
