-- ==============================================================================
-- UniDrop Migration: 20261125000002_parcel_status_lifecycle_rpc.sql
-- Description: Atomic parcel status transition and audit log RPC
-- Note: Prepared for Phase 4B; review and apply explicitly to live Supabase.
-- ==============================================================================

BEGIN;

CREATE OR REPLACE FUNCTION public.update_parcel_status_with_audit(
    p_parcel_id UUID,
    p_new_status public.parcel_status,
    p_changed_by UUID,
    p_change_reason TEXT,
    p_expected_status public.parcel_status DEFAULT NULL,
    p_shelf_location TEXT DEFAULT NULL,
    p_exception_reason TEXT DEFAULT NULL,
    p_audit_metadata JSONB DEFAULT '{}'::jsonb
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pg_temp
AS $$
DECLARE
    v_parcel public.parcels%ROWTYPE;
    v_now TIMESTAMPTZ := now();
    v_clean_reason TEXT := regexp_replace(p_change_reason, '^[[:space:]]+|[[:space:]]+$', '', 'g');
    v_allowed BOOLEAN := FALSE;
BEGIN
    IF p_new_status IS NULL THEN
        RAISE EXCEPTION 'INVALID_STATUS_TRANSITION';
    END IF;

    IF v_clean_reason IS NULL OR char_length(v_clean_reason) < 3
        OR char_length(p_change_reason) > 500 THEN
        RAISE EXCEPTION 'INVALID_CHANGE_REASON';
    END IF;

    -- Verify staff user exists and has hub_staff or admin role
    IF NOT EXISTS (
        SELECT 1 FROM public.user_profiles
        WHERE id = p_changed_by AND role IN ('admin'::public.user_role, 'hub_staff'::public.user_role)
    ) THEN
        RAISE EXCEPTION 'UNAUTHORIZED_STAFF';
    END IF;

    -- Lock target row to prevent concurrent conflicting transitions
    SELECT * INTO v_parcel
    FROM public.parcels
    WHERE id = p_parcel_id
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'PARCEL_NOT_FOUND';
    END IF;

    -- Optional optimistic concurrency check
    IF p_expected_status IS NOT NULL AND v_parcel.status <> p_expected_status THEN
        RAISE EXCEPTION 'CONCURRENT_STATUS_CONFLICT';
    END IF;

    -- Explicit forward-only transition matrix; dedicated workflow targets are excluded
    v_allowed := CASE v_parcel.status
        WHEN 'received' THEN p_new_status IN ('scanned', 'verified', 'exception')
        WHEN 'scanned' THEN p_new_status IN ('verified', 'exception')
        WHEN 'verified' THEN p_new_status IN ('ready_for_pickup', 'exception')
        WHEN 'notified' THEN p_new_status IN ('ready_for_pickup', 'exception')
        WHEN 'ready_for_pickup' THEN p_new_status = 'exception'
        WHEN 'hostel_dispatch' THEN p_new_status IN ('exception')
        WHEN 'exception' THEN p_new_status IN ('verified')
        ELSE FALSE
    END;

    IF v_allowed IS NOT TRUE THEN
        RAISE EXCEPTION 'INVALID_STATUS_TRANSITION';
    END IF;

    UPDATE public.parcels
    SET
        status = p_new_status,
        shelf_location = COALESCE(NULLIF(TRIM(p_shelf_location), ''), shelf_location),
        exception_reason = CASE
            WHEN p_new_status = 'exception' THEN COALESCE(NULLIF(TRIM(p_exception_reason), ''), v_clean_reason)
            ELSE NULL
        END,
        updated_at = v_now
    WHERE id = p_parcel_id;

    INSERT INTO public.parcel_audit_logs (
        parcel_id,
        previous_status,
        new_status,
        changed_by,
        change_reason,
        metadata,
        created_at
    )
    VALUES (
        p_parcel_id,
        v_parcel.status::text,
        p_new_status::text,
        p_changed_by,
        v_clean_reason,
        COALESCE(p_audit_metadata, '{}'::jsonb),
        v_now
    );

    RETURN jsonb_build_object(
        'id', v_parcel.id,
        'parcel_id', v_parcel.id,
        'tracking_number', v_parcel.tracking_number,
        'courier_partner', v_parcel.courier_partner,
        'recipient_id', v_parcel.recipient_id,
        'previous_status', v_parcel.status::text,
        'status', p_new_status::text,
        'shelf_location', COALESCE(NULLIF(TRIM(p_shelf_location), ''), v_parcel.shelf_location),
        'hostel_block_id', v_parcel.hostel_block_id,
        'changed_by', p_changed_by,
        'change_reason', v_clean_reason,
        'received_at', v_parcel.received_at,
        'updated_at', v_now
    );
END;
$$;

REVOKE ALL ON FUNCTION public.update_parcel_status_with_audit(
    UUID, public.parcel_status, UUID, TEXT, public.parcel_status, TEXT, TEXT, JSONB
) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.update_parcel_status_with_audit(
    UUID, public.parcel_status, UUID, TEXT, public.parcel_status, TEXT, TEXT, JSONB
) TO service_role;

COMMIT;
