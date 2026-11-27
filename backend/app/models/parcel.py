"""Pydantic models and status lifecycle rules for UniDrop Parcel Management."""

from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Dict, List, Literal, Optional, Set
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ParcelStatus(str, Enum):
    """Authoritative parcel lifecycle statuses matching public.parcel_status enum."""

    RECEIVED = "received"
    SCANNED = "scanned"
    VERIFIED = "verified"
    NOTIFIED = "notified"
    READY_FOR_PICKUP = "ready_for_pickup"
    HOSTEL_DISPATCH = "hostel_dispatch"
    COLLECTED = "collected"
    DELIVERED = "delivered"
    EXCEPTION = "exception"


# Statuses reserved for dedicated verification/delivery workflows (Phase 5 & Phase 6)
RESERVED_WORKFLOW_STATUSES: Set[ParcelStatus] = {
    ParcelStatus.NOTIFIED,
    ParcelStatus.HOSTEL_DISPATCH,
    ParcelStatus.COLLECTED,
    ParcelStatus.DELIVERED,
}

# Explicit forward-only staff transition graph; never bypasses OTP/QR or hostel delivery
ALLOWED_STATUS_TRANSITIONS: Dict[ParcelStatus, Set[ParcelStatus]] = {
    ParcelStatus.RECEIVED: {ParcelStatus.SCANNED, ParcelStatus.VERIFIED, ParcelStatus.EXCEPTION},
    ParcelStatus.SCANNED: {ParcelStatus.VERIFIED, ParcelStatus.EXCEPTION},
    ParcelStatus.VERIFIED: {
        ParcelStatus.READY_FOR_PICKUP,
        ParcelStatus.EXCEPTION,
    },
    ParcelStatus.NOTIFIED: {
        ParcelStatus.READY_FOR_PICKUP,
        ParcelStatus.EXCEPTION,
    },
    ParcelStatus.READY_FOR_PICKUP: {
        ParcelStatus.EXCEPTION,
    },
    ParcelStatus.HOSTEL_DISPATCH: {
        ParcelStatus.EXCEPTION,
    },
    ParcelStatus.EXCEPTION: {
        ParcelStatus.VERIFIED,
    },
    ParcelStatus.COLLECTED: set(),
    ParcelStatus.DELIVERED: set(),
}


class ParcelSummary(BaseModel):
    """Privacy-safe parcel representation without raw OCR text or verification hashes."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    tracking_number: Optional[str] = None
    courier_partner: str = "Other"
    recipient_id: Optional[str] = None
    status: ParcelStatus
    shelf_location: Optional[str] = None
    hostel_block_id: Optional[str] = None
    exception_reason: Optional[str] = None
    received_at: Optional[str] = None
    updated_at: Optional[str] = None


class ParcelDetail(ParcelSummary):
    """Detail response with server-authorized manual transition options for staff."""

    allowed_status_transitions: List[ParcelStatus] = Field(default_factory=list)


class ParcelListResponse(BaseModel):
    """Paginated parcel listing response."""

    items: List[ParcelSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class ParcelStatusUpdateRequest(BaseModel):
    """Payload for authorized manual parcel status transitions."""

    model_config = ConfigDict(extra="forbid")

    new_status: ParcelStatus
    reason: str = Field(..., min_length=3, max_length=500, description="Mandatory audit reason for status change")
    expected_status: Optional[ParcelStatus] = Field(
        None, description="Optional expected current status for optimistic concurrency control"
    )
    shelf_location: Optional[str] = Field(None, max_length=64)
    exception_reason: Optional[str] = Field(None, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Change reason must be at least 3 non-whitespace characters.")
        return cleaned


class ParcelStatusUpdateResponse(BaseModel):
    """Response returned after atomic parcel status update and audit log creation."""

    success: bool = True
    parcel_id: str
    tracking_number: Optional[str] = None
    previous_status: ParcelStatus
    new_status: ParcelStatus
    changed_by: str
    change_reason: str
    updated_at: str


class ParcelFilterParams(BaseModel):
    """Validated query filter parameters for parcel listing."""

    page: int = 1
    page_size: int = 20
    search: Optional[str] = None
    status: Optional[ParcelStatus] = None
    courier: Optional[str] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    sort_by: Literal["received_at", "updated_at", "tracking_number", "status"] = "received_at"
    sort_order: Literal["asc", "desc"] = "desc"
    recipient_id: Optional[uuid.UUID] = None
