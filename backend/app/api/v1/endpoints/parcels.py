"""
Phase 3G — Secure Parcel Registration Endpoint.

Registers a staff-confirmed parcel into the database with:
  - Role-gated access (Admin & Hub Staff only).
  - Explicit staff confirmation check.
  - Server-side field normalization and validation.
  - Authoritative student directory validation.
  - Atomic parcel + audit log creation and duplicate tracking prevention.
  - Server-derived staff identity (never trusts client-supplied roles or staff IDs).
"""

from __future__ import annotations

from datetime import date
import logging
import re
from typing import Literal, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.api.deps import get_current_user, require_hub_staff, require_roles
from app.db.supabase import (
    ConcurrentStatusConflictError,
    DatabaseOperationError,
    DuplicateTrackingError,
    InvalidStatusTransitionError,
    ParcelNotFoundError,
    StudentNotFoundError,
    db,
)
from app.models.parcel import (
    ALLOWED_STATUS_TRANSITIONS,
    ParcelDetail,
    ParcelFilterParams,
    ParcelListResponse,
    ParcelStatus,
    ParcelStatusUpdateRequest,
    ParcelStatusUpdateResponse,
    ParcelSummary,
    RESERVED_WORKFLOW_STATUSES,
)
from app.models.user import UserProfile, UserRole

logger = logging.getLogger("unidrop.parcels.api")

router = APIRouter()


class ParcelRegisterRequest(BaseModel):
    """Payload for confirming and registering a scanned parcel."""
    model_config = ConfigDict(extra="forbid")

    student_id: uuid.UUID = Field(..., description="Authoritative student UUID")
    tracking_number: str = Field(..., min_length=3, max_length=64, description="Normalized tracking or AWB number")
    recipient_name: str = Field(..., min_length=2, max_length=120, description="Confirmed recipient name")
    courier_company: Optional[str] = Field("Other", max_length=64, description="Courier partner name")
    phone_number: Optional[str] = Field(None, max_length=32, description="Recipient phone number from label")
    delivery_address: Optional[str] = Field(None, max_length=255, description="Delivery address or hostel/room")
    raw_ocr_text: Optional[str] = Field(None, max_length=4000, description="Original OCR text if scanned")
    ocr_confidence: Optional[float] = Field(None, ge=0.0, le=100.0, description="OCR confidence percentage (0-100)")
    expected_parcel_id: uuid.UUID | None = None
    payment_type: Literal["prepaid", "cod", "unknown"] | None = None
    staff_confirmed: bool = Field(..., description="Must be True to confirm manual staff verification")

    @field_validator("tracking_number")
    @classmethod
    def normalize_tracking(cls, v: str) -> str:
        cleaned = re.sub(r"\s+", "", v).upper()
        if len(cleaned) < 3 or not re.match(r"^[A-Z0-9\-_]+$", cleaned):
            raise ValueError("Tracking number must contain at least 3 alphanumeric/hyphen characters.")
        return cleaned

    @field_validator("recipient_name")
    @classmethod
    def normalize_recipient(cls, v: str) -> str:
        cleaned = re.sub(r"\s+", " ", v).strip()
        if len(cleaned) < 2:
            raise ValueError("Recipient name must be at least 2 characters.")
        return cleaned

    @field_validator("courier_company")
    @classmethod
    def normalize_courier(cls, v: Optional[str]) -> str:
        cleaned = re.sub(r"\s+", " ", (v or "")).strip()
        return cleaned or "Other"


class ParcelRegisterResponse(BaseModel):
    """Response returned after atomic parcel and audit log registration."""
    model_config = ConfigDict(from_attributes=True)

    success: bool = True
    parcel_id: str
    tracking_number: str
    status: str
    recipient_id: str
    registered_by: str
    received_at: str


@router.post(
    "/register",
    response_model=ParcelRegisterResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register Confirmed Parcel",
    description=(
        "Persist a staff-confirmed parcel record and its initial audit log entry. "
        "Restricted to Hub Staff and Administrators."
    ),
)
async def register_parcel(
    payload: ParcelRegisterRequest,
    current_user: UserProfile = Depends(require_hub_staff),
) -> ParcelRegisterResponse:
    """Validate staff confirmation, student record, and atomically register parcel."""
    if not payload.staff_confirmed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit staff confirmation is required before parcel registration.",
        )

    if payload.payment_type in ("cod", "unknown"):
        raise HTTPException(409, "Resolve payment type or use COD coordination before receipt.")

    # Normalize OCR confidence percentage (0-100) to DB NUMERIC(4,3) range [0.000, 1.000]
    norm_conf: Optional[float] = None
    if payload.ocr_confidence is not None:
        norm_conf = round(min(1.0, max(0.0, payload.ocr_confidence / 100.0)), 3)

    audit_metadata = {
        "courier_partner": payload.courier_company,
        "delivery_address": payload.delivery_address,
        "staff_confirmed": True,
    }

    try:
        parcel_record = await db.register_parcel_atomic(
            tracking_number=payload.tracking_number,
            courier_partner=payload.courier_company or "Other",
            recipient_id=str(payload.student_id),
            recipient_name_raw=payload.recipient_name,
            recipient_phone_raw=payload.phone_number.strip() if payload.phone_number else None,
            raw_ocr_text=payload.raw_ocr_text,
            ocr_confidence=norm_conf,
            intake_by=current_user.id,
            audit_metadata=audit_metadata,
            **({"prepaid": True} if payload.payment_type == "prepaid" else {}),
            **({"expected_parcel_id": str(payload.expected_parcel_id)} if payload.expected_parcel_id else {}),
        )
    except StudentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ConcurrentStatusConflictError as exc:
        raise HTTPException(409, "Expected parcel is no longer eligible or does not match.") from exc
    except DuplicateTrackingError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (DatabaseOperationError, RuntimeError) as exc:
        logger.error("Parcel registration database failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Database registration failed. Please retry or check database connectivity.",
        ) from exc

    logger.info(
        "Parcel %s registered by staff %s (status=%s)",
        parcel_record["id"],
        current_user.id,
        parcel_record["status"],
    )

    return ParcelRegisterResponse(
        success=True,
        parcel_id=str(parcel_record.get("parcel_id") or parcel_record["id"]),
        tracking_number=str(parcel_record["tracking_number"]),
        status=str(parcel_record["status"]),
        recipient_id=str(parcel_record["recipient_id"]),
        registered_by=current_user.id,
        received_at=str(parcel_record["received_at"]),
    )


def _build_filter_params(
    page: int,
    page_size: int,
    search: Optional[str],
    status_filter: Optional[ParcelStatus],
    courier: Optional[str],
    date_from: Optional[date],
    date_to: Optional[date],
    sort_by: Literal["received_at", "updated_at", "tracking_number", "status"],
    sort_order: Literal["asc", "desc"],
    recipient_id: Optional[uuid.UUID] = None,
) -> ParcelFilterParams:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="date_from cannot be after date_to.",
        )
    return ParcelFilterParams(
        page=page,
        page_size=page_size,
        search=search,
        status=status_filter,
        courier=courier,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        sort_order=sort_order,
        recipient_id=recipient_id,
    )


@router.get(
    "/my",
    response_model=ParcelListResponse,
    summary="List My Parcels",
    description="Retrieve parcels belonging strictly to the authenticated student.",
)
async def list_my_parcels(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=64),
    status_filter: Optional[ParcelStatus] = Query(None, alias="status"),
    courier: Optional[str] = Query(None, max_length=64),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    sort_by: Literal["received_at", "updated_at", "tracking_number", "status"] = Query("received_at"),
    sort_order: Literal["asc", "desc"] = Query("desc"),
    current_user: UserProfile = Depends(require_roles([UserRole.STUDENT])),
) -> ParcelListResponse:
    if not current_user.student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated account is not linked to a student directory profile.",
        )
    try:
        student_uuid = uuid.UUID(str(current_user.student_id))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid student profile mapping.",
        ) from exc

    filters = _build_filter_params(
        page, page_size, search, status_filter, courier, date_from, date_to, sort_by, sort_order,
        recipient_id=student_uuid,
    )
    try:
        result = await db.list_parcels_filtered(filters)
    except DatabaseOperationError as exc:
        logger.error("Student parcel list failure: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to retrieve parcels.") from exc

    return ParcelListResponse(
        items=[ParcelSummary(**row) for row in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
        total_pages=result["total_pages"],
    )


@router.get(
    "",
    response_model=ParcelListResponse,
    summary="List All Parcels",
    description="Paginated, filterable parcel listing restricted to Hub Staff and Administrators.",
)
async def list_all_parcels(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=64),
    status_filter: Optional[ParcelStatus] = Query(None, alias="status"),
    courier: Optional[str] = Query(None, max_length=64),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    sort_by: Literal["received_at", "updated_at", "tracking_number", "status"] = Query("received_at"),
    sort_order: Literal["asc", "desc"] = Query("desc"),
    current_user: UserProfile = Depends(require_hub_staff),
) -> ParcelListResponse:
    filters = _build_filter_params(
        page, page_size, search, status_filter, courier, date_from, date_to, sort_by, sort_order,
    )
    try:
        result = await db.list_parcels_filtered(filters)
    except DatabaseOperationError as exc:
        logger.error("Staff parcel list failure: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to retrieve parcels.") from exc

    return ParcelListResponse(
        items=[ParcelSummary(**row) for row in result["items"]],
        total=result["total"],
        page=result["page"],
        page_size=result["page_size"],
        total_pages=result["total_pages"],
    )


@router.get(
    "/{parcel_id}",
    response_model=ParcelDetail,
    summary="Get Parcel Details",
    description="Retrieve parcel details. Staff/Admin can view any parcel; students can view only their own.",
)
async def get_parcel_details(
    parcel_id: uuid.UUID,
    current_user: UserProfile = Depends(get_current_user),
) -> ParcelDetail:
    if current_user.role not in (UserRole.ADMIN, UserRole.HUB_STAFF, UserRole.STUDENT):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient permissions.")

    try:
        parcel = await db.get_parcel_by_id(str(parcel_id))
    except DatabaseOperationError as exc:
        logger.error("Parcel detail lookup failure: %s", exc)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Failed to retrieve parcel.") from exc

    if not parcel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    if current_user.role == UserRole.STUDENT:
        if not current_user.student_id or str(parcel.get("recipient_id") or "") != str(current_user.student_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorized to view this parcel.",
            )

    detail = ParcelDetail.model_validate({**parcel, "allowed_status_transitions": []})
    if current_user.role in (UserRole.ADMIN, UserRole.HUB_STAFF):
        detail.allowed_status_transitions = sorted(ALLOWED_STATUS_TRANSITIONS[detail.status])
    return detail


@router.patch(
    "/{parcel_id}/status",
    response_model=ParcelStatusUpdateResponse,
    summary="Update Parcel Status",
    description="Atomically transition a parcel's lifecycle status and record an audit log entry.",
)
async def update_parcel_status(
    parcel_id: uuid.UUID,
    payload: ParcelStatusUpdateRequest,
    current_user: UserProfile = Depends(require_hub_staff),
) -> ParcelStatusUpdateResponse:
    if payload.new_status in RESERVED_WORKFLOW_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Status '{payload.new_status.value}' cannot be set manually; "
                "it is reserved for a dedicated notification, hostel dispatch, or handover workflow."
            ),
        )

    try:
        updated = await db.update_parcel_status_atomic(
            parcel_id=str(parcel_id),
            new_status=payload.new_status,
            changed_by=current_user.id,
            change_reason=payload.reason,
            expected_status=payload.expected_status,
            shelf_location=payload.shelf_location,
            exception_reason=payload.exception_reason,
            audit_metadata={"role": current_user.role.value, "source": "hub_api"},
        )
    except ParcelNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (InvalidStatusTransitionError, ConcurrentStatusConflictError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except DatabaseOperationError as exc:
        logger.error("Parcel status update failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Database status update failed. Please retry.",
        ) from exc

    return ParcelStatusUpdateResponse(
        success=True,
        parcel_id=str(updated.get("parcel_id") or updated["id"]),
        tracking_number=updated.get("tracking_number"),
        previous_status=ParcelStatus(str(updated["previous_status"])),
        new_status=ParcelStatus(str(updated["status"])),
        changed_by=current_user.id,
        change_reason=str(updated["change_reason"]),
        updated_at=str(updated["updated_at"]),
    )
