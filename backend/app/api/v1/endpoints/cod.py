"""Parcel payment coordination without payment processing."""
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.api.deps import require_admin, require_hub_staff, require_roles
from app.api.v1.endpoints.parcels import ParcelRegisterRequest
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole

router = APIRouter()
student_only = require_roles([UserRole.STUDENT])
Status = Literal["pending", "confirmed", "failed", "cancelled", "received"]


class RequestPayment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    student_id: UUID
    expected_id: UUID | None = None
    tracking_number: str = Field(min_length=3, max_length=64)
    courier: str = Field(min_length=1, max_length=64)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)

    @field_validator("tracking_number")
    @classmethod
    def tracking(cls, value):
        return ParcelRegisterRequest.normalize_tracking(value)


class PaymentAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    action: Literal["confirm", "fail", "cancel", "reattempt", "receive"]
    confirmed: bool = False
    reviewed: bool = False
    reason: str | None = Field(None, min_length=1, max_length=200)
    reference: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{1,64}$")

    @model_validator(mode="after")
    def required_fields(self):
        if self.action in ("confirm", "receive") and not self.confirmed:
            raise ValueError("Explicit staff confirmation required.")
        if self.action in ("fail", "cancel") and not self.reason:
            raise ValueError("A reason is required.")
        return self


async def rpc(user, action, fields=None, item=None):
    try:
        result = await db._scheduling_request("POST", db._rpc_url("cod_payment"), json={
            "p_actor": user.id, "p_action": action, "p_id": str(item) if item else None, "p_fields": fields,
        })
    except DatabaseOperationError:
        raise HTTPException(502, "Payment coordination unavailable.") from None
    if isinstance(result, dict) and "error" in result:
        errors = {"forbidden": (403, "Payment action forbidden."), "missing": (404, "Payment record not found."),
                  "invalid": (422, "Invalid payment declaration."), "conflict": (409, "Payment or receipt state changed.")}
        raise HTTPException(*errors.get(str(result["error"]), (502, "Payment coordination unavailable.")))
    if action == "list":
        if not isinstance(result, list) or any(not isinstance(row, dict) or not row.get("id") for row in result):
            raise HTTPException(502, "Invalid payment response.")
    elif not isinstance(result, dict) or (action != "metrics" and not result.get("id")):
        raise HTTPException(502, "Invalid payment response.")
    return result


async def page(user, tracking, status, offset):
    try:
        tracking = ParcelRegisterRequest.normalize_tracking(tracking) if tracking else None
    except ValueError:
        raise HTTPException(422, "Invalid tracking number.") from None
    rows = await rpc(user, "list", {"tracking_number": tracking, "status": status, "offset": offset})
    if user.role == UserRole.STUDENT:
        if not user.student_id or any(str(row.get("student_id")) != str(user.student_id) for row in rows):
            raise HTTPException(502, "Unexpected payment response.")
        for row in rows:
            for key in ("student_id", "confirmed_by", "reference"):
                row.pop(key, None)
    return {"items": rows[:50], "has_more": len(rows) > 50}


@router.get("/my")
async def mine(tracking: str | None = Query(None, max_length=64), status: Status | None = None,
               offset: int = Query(0, ge=0, le=25000), user: UserProfile = Depends(student_only)):
    return await page(user, tracking, status, offset)


@router.get("/staff")
async def staff(tracking: str | None = Query(None, max_length=64), status: Status | None = None,
                offset: int = Query(0, ge=0, le=25000), user: UserProfile = Depends(require_hub_staff)):
    return await page(user, tracking, status, offset)


@router.post("/staff", status_code=201)
async def request_payment(payload: RequestPayment, user: UserProfile = Depends(require_hub_staff)):
    return await rpc(user, "request", payload.model_dump(mode="json"))


@router.post("/staff/{item}")
async def payment_action(item: UUID, payload: PaymentAction, user: UserProfile = Depends(require_hub_staff)):
    return await rpc(user, payload.action, payload.model_dump(mode="json", exclude={"action"}), item)


@router.get("/metrics")
async def metrics(user: UserProfile = Depends(require_admin)):
    return await rpc(user, "metrics")

@router.get("/staff/recipient")
async def recipient(roll: str = Query(pattern=r"^[A-Za-z0-9_-]{2,40}$"),
                    user: UserProfile = Depends(require_hub_staff)):
    try:
        rows = await db._scheduling_request("GET", db._rest_url("students"), params={
            "select": "id,full_name,roll_number", "roll_number": f"eq.{roll}", "limit": 2,
        })
        if not isinstance(rows, list) or len(rows) > 1:
            raise ValueError()
        if not rows:
            raise HTTPException(404, "Recipient not found.")
        row = rows[0]
        if row["roll_number"] != roll or not isinstance(row["full_name"], str):
            raise ValueError()
        return {"student_id": UUID(row["id"]), "full_name": row["full_name"], "roll_number": roll}
    except (DatabaseOperationError, ValueError, KeyError, TypeError):
        raise HTTPException(502, "Recipient lookup unavailable.") from None
