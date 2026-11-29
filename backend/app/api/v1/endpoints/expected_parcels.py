"""Expected parcel declarations and intake candidate lookup."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, field_validator, model_validator

from app.api.deps import require_hub_staff, require_roles
from app.api.v1.endpoints.parcels import ParcelRegisterRequest
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole

router = APIRouter()
student_only = require_roles([UserRole.STUDENT])
Payment = Literal["prepaid", "cod", "unknown"]
Status = Literal["expected", "matched", "received", "cancelled", "expired"]


class Declaration(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    shopping_platform: str = Field(min_length=1, max_length=64)
    courier_name: str | None = Field(default=None, max_length=64)
    tracking_number: str = Field(min_length=3, max_length=64)
    expected_delivery_date: date
    payment_type: Payment
    expected_cod_amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    notes: str | None = Field(default=None, max_length=500)

    @field_validator("tracking_number")
    @classmethod
    def validate_tracking(cls, value):
        ParcelRegisterRequest.normalize_tracking(value)
        return value

    @model_validator(mode="after")
    def validate_payment(self):
        if (self.payment_type == "cod") != (self.expected_cod_amount is not None):
            raise ValueError("A positive declared amount is required only for COD.")
        return self


class ExpectedParcel(Declaration):
    model_config = ConfigDict(extra="ignore")
    id: UUID
    student_id: UUID
    status: Status
    matched_parcel_id: UUID | None
    created_at: datetime
    updated_at: datetime
    matched_at: datetime | None
    cancelled_at: datetime | None
    recipient_name: str | None = None


class Page(BaseModel):
    items: list[ExpectedParcel]
    has_more: bool


async def request(method, url, **kwargs):
    try:
        return await db._scheduling_request(method, url, **kwargs)
    except DatabaseOperationError:
        raise HTTPException(502, "Expected parcels are unavailable.") from None


def read(adapter, data):
    try:
        return adapter.validate_python(data)
    except ValidationError:
        raise HTTPException(502, "Invalid expected parcel response.") from None


def owner(user):
    if not user.student_id:
        raise HTTPException(403, "Student directory link required.")
    return UUID(str(user.student_id))


async def listing(*, student=None, item=None, tracking=None, status=None, payment=None, delivery_date=None,
                  size=20, page=1, staff=False):
    params = {"order": "created_at.desc,id.desc", "offset": (page - 1) * size, "limit": size + 1}
    if student:
        params["student_id"] = f"eq.{student}"
    if item:
        params["id"] = f"eq.{item}"
    if tracking:
        try:
            normalized = ParcelRegisterRequest.normalize_tracking(tracking)
        except ValueError:
            raise HTTPException(422, "Invalid tracking number.") from None
        params["normalized_tracking_number"] = f"eq.{normalized}"
    if status:
        params["status"] = f"eq.{status}"
    if payment:
        params["payment_type"] = f"eq.{payment}"
    if delivery_date:
        params["expected_delivery_date"] = f"eq.{delivery_date}"
    data = await request("GET", db._rest_url("expected_parcel_list"), params=params)
    rows = read(TypeAdapter(list[ExpectedParcel]), data)
    for row in rows:
        if (student and row.student_id != student) or (item and row.id != item):
            raise HTTPException(502, "Unexpected expected parcel response.")
        if staff:
            row.notes = None
        else:
            row.recipient_name = None
    return Page(items=rows[:size], has_more=len(rows) > size)


async def mutate(action, user, item=None, fields=None):
    student = owner(user)
    data = await request("POST", db._rpc_url("mutate_expected_parcel"), json={
        "p_actor": str(user.id), "p_action": action, "p_id": str(item) if item else None,
        "p_fields": fields.model_dump(mode="json") if fields else None,
    })
    errors = {
        "forbidden": (403, "Student directory link required."),
        "missing": (404, "Expected parcel not found."),
        "ineligible": (409, "Expected parcel is no longer editable."),
        "duplicate": (409, "An active declaration already uses this tracking number."),
        "invalid": (422, "Expected delivery date cannot be in the past."),
    }
    if isinstance(data, dict) and isinstance(data.get("error"), str) and data["error"] in errors:
        raise HTTPException(*errors[data["error"]])
    row = read(TypeAdapter(ExpectedParcel), data)
    if row.student_id != student or (item and row.id != item):
        raise HTTPException(502, "Unexpected expected parcel response.")
    row.recipient_name = None
    return row


@router.post("/my", response_model=ExpectedParcel, status_code=201)
async def create(fields: Declaration, user: UserProfile = Depends(student_only)):
    return await mutate("create", user, fields=fields)


@router.get("/my", response_model=Page)
async def mine(tracking: str | None = Query(None, max_length=64), status: Status | None = None,
               page: int = Query(1, ge=1, le=500), size: int = Query(20, ge=1, le=50),
               user: UserProfile = Depends(student_only)):
    return await listing(student=owner(user), tracking=tracking, status=status, page=page, size=size)


@router.get("/my/{item}", response_model=ExpectedParcel)
async def detail(item: UUID, user: UserProfile = Depends(student_only)):
    result = await listing(student=owner(user), item=item, size=1)
    if not result.items:
        raise HTTPException(404, "Expected parcel not found.")
    return result.items[0]


@router.put("/my/{item}", response_model=ExpectedParcel)
async def update(item: UUID, fields: Declaration, user: UserProfile = Depends(student_only)):
    return await mutate("update", user, item, fields)


@router.post("/my/{item}/cancel", response_model=ExpectedParcel)
async def cancel(item: UUID, user: UserProfile = Depends(student_only)):
    return await mutate("cancel", user, item)


@router.get("/staff", response_model=Page)
async def staff_list(tracking: str | None = Query(None, max_length=64), status: Status | None = None,
                     payment: Payment | None = None, delivery_date: date | None = None,
                     page: int = Query(1, ge=1, le=500), size: int = Query(20, ge=1, le=50),
                     user: UserProfile = Depends(require_hub_staff)):
    return await listing(tracking=tracking, status=status, payment=payment, delivery_date=delivery_date,
                         page=page, size=size, staff=True)


@router.get("/staff/matches", response_model=Page)
async def matches(tracking: str = Query(min_length=3, max_length=64),
                  recipient: UUID | None = None,
                  page: int = Query(1, ge=1, le=500),
                  user: UserProfile = Depends(require_hub_staff)):
    return await listing(student=recipient, tracking=tracking, status="expected", page=page, staff=True)
