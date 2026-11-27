"""Student hostel requests and staff prepared batches."""

from datetime import datetime, timedelta, timezone
from itertools import groupby
from secrets import compare_digest, randbelow
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.api.deps import require_hub_staff, require_roles
from app.core.config import settings
from app.core.security import hash_otp
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole

router = APIRouter()
require_student = require_roles([UserRole.STUDENT])


class RequestState(BaseModel):
    hostel_name: str | None
    room_number: str | None
    delivery_point: str | None
    status: Literal["none", "requested", "assigned", "cancelled"]
    can_request: bool
    can_cancel: bool


class RequestedParcel(BaseModel):
    parcel_id: UUID
    tracking_number: str | None
    recipient: str
    hostel_id: UUID
    hostel_name: str
    room_number: str


class PreparedBatch(BaseModel):
    id: UUID
    hostel_name: str
    manifest: str
    runner_id: UUID | None
    count: int
    status: Literal["prepared"]


class Runner(BaseModel):
    id: UUID
    name: str


class Overview(BaseModel):
    pending: list[RequestedParcel]
    batches: list[PreparedBatch]
    runners: list[Runner]


class BatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    batch_id: UUID
    hostel_block_id: UUID
    parcel_ids: list[UUID] = Field(min_length=1, max_length=100)
    runner_id: UUID | None = None


class RunnerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    runner_id: UUID


async def hostel_rpc(name, **payload):
    try:
        return await db._scheduling_request("POST", db._rpc_url(name), json=payload)
    except DatabaseOperationError:
        raise HTTPException(502, "Hostel logistics is unavailable.") from None


def read(model, payload):
    try:
        return model.model_validate(payload)
    except ValidationError:
        raise HTTPException(502, "Invalid hostel logistics response.") from None


def mutation_status(result):
    if result == "ok":
        return
    if result == "not_found":
        raise HTTPException(404, "Hostel record not found.")
    if result == "forbidden":
        raise HTTPException(403, "Hostel operation is not permitted.")
    if result == "conflict":
        raise HTTPException(409, "Eligibility or batch state changed. Refresh and try again.")
    raise HTTPException(502, "Invalid hostel logistics response.")


def student_identity(user):
    if not user.student_id:
        raise HTTPException(403, "Student directory profile is required.")
    return user.student_id


@router.get("/requests/{parcel_id}", response_model=RequestState)
async def request_state(parcel_id: UUID, user: UserProfile = Depends(require_student)):
    result = await hostel_rpc("hostel_request_state", p_parcel=str(parcel_id), p_student=student_identity(user))
    if result is None:
        raise HTTPException(404, "Parcel not found.")
    return read(RequestState, result)


@router.put("/requests/{parcel_id}")
@router.delete("/requests/{parcel_id}")
async def update_request(
    parcel_id: UUID, request: Request, user: UserProfile = Depends(require_student),
):
    mutation_status(await hostel_rpc("set_hostel_request", p_parcel=str(parcel_id),
                                    p_student=student_identity(user), p_cancel=request.method == "DELETE"))
    return {"status": "ok"}


def suggest_groups(pending: list[RequestedParcel], capacity: int):
    ordered = sorted(pending, key=lambda item: (item.hostel_name, item.hostel_id))
    groups = []
    for hostel_id, items in groupby(ordered, key=lambda item: item.hostel_id):
        parcels = list(items)
        groups.append({
            "hostel_id": hostel_id, "hostel_name": parcels[0].hostel_name, "count": len(parcels),
            "suggested_batches": [parcels[i:i + capacity] for i in range(0, len(parcels), capacity)],
        })
    return groups


@router.get("/batches")
async def overview(user: UserProfile = Depends(require_hub_staff)):
    result = await hostel_rpc("hostel_batch_overview", p_staff=user.id)
    if result is None:
        raise HTTPException(403, "Hostel operation is not permitted.")
    data = read(Overview, result)
    return {
        "groups": suggest_groups(data.pending, settings.HOSTEL_BATCH_CAPACITY),
        "batches": data.batches, "runners": data.runners, "capacity": settings.HOSTEL_BATCH_CAPACITY,
    }


@router.post("/batch", status_code=201)
async def create_batch(request: BatchRequest, user: UserProfile = Depends(require_hub_staff)):
    if len(request.parcel_ids) > settings.HOSTEL_BATCH_CAPACITY or len(set(request.parcel_ids)) != len(request.parcel_ids):
        raise HTTPException(422, "Select unique parcels within the configured batch capacity.")
    mutation_status(await hostel_rpc(
        "create_prepared_hostel_batch", p_staff=user.id, p_batch=str(request.batch_id),
        p_hostel=str(request.hostel_block_id), p_parcels=[str(item) for item in request.parcel_ids],
        p_runner=str(request.runner_id) if request.runner_id else None, p_capacity=settings.HOSTEL_BATCH_CAPACITY,
    ))
    return {"id": request.batch_id, "status": "prepared"}


@router.patch("/batches/{batch_id}/runner")
async def assign_runner(batch_id: UUID, request: RunnerRequest, user: UserProfile = Depends(require_hub_staff)):
    mutation_status(await hostel_rpc(
        "assign_prepared_hostel_runner", p_staff=user.id, p_batch=str(batch_id), p_runner=str(request.runner_id),
    ))
    return {"status": "ok"}



require_runner = require_roles([UserRole.HOSTEL_RUNNER])
require_operations = require_roles([UserRole.HOSTEL_RUNNER, UserRole.HUB_STAFF, UserRole.ADMIN])


class DeliveryTask(BaseModel):
    id: UUID
    tracking: str | None
    recipient: str
    room: str
    state: Literal["pending", "failed", "delivered"]


class DeliveryBatch(BaseModel):
    id: UUID
    hostel_name: str
    delivery_point: str
    manifest: str
    status: Literal["prepared", "in_transit", "delivered"]
    total: int
    returned: int
    runner: str | None
    tasks: list[DeliveryTask]


class HostelProof(BaseModel):
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")
    version: UUID
    student: UUID


class Handover(BaseModel):
    model_config = ConfigDict(extra="forbid")
    otp: str = Field(pattern=r"^[0-9]{6}$")


def handover_digest(otp, parcel, student, version):
    return hash_otp(f"hostel-handover:v1:{parcel}:{student}:{version}:{otp}")


def delivery_result(result):
    if result == "locked":
        raise HTTPException(429, "Hostel verification is temporarily locked.")
    if result == "expired":
        raise HTTPException(409, "Hostel code expired.")
    if result == "invalid":
        raise HTTPException(400, "Incorrect hostel code.")
    mutation_status(result)
    return {"status": "ok"}


@router.get("/operations", response_model=list[DeliveryBatch])
async def delivery_overview(user: UserProfile = Depends(require_operations)):
    try:
        return TypeAdapter(list[DeliveryBatch]).validate_python(
            await hostel_rpc("hostel_delivery_overview", p_actor=user.id))
    except ValidationError:
        raise HTTPException(502, "Invalid hostel operations response.") from None


@router.post("/batches/{batch_id}/dispatch")
async def dispatch_batch(batch_id: UUID, user: UserProfile = Depends(require_hub_staff)):
    return delivery_result(await hostel_rpc("hostel_dispatch_batch", p_staff=user.id, p_batch=str(batch_id)))


@router.post("/deliveries/{parcel_id}/credential")
async def issue_handover(parcel_id: UUID, response: Response, user: UserProfile = Depends(require_student)):
    try:
        student = UUID(student_identity(user))
    except ValueError:
        raise HTTPException(403, "Student directory profile is required.") from None
    version = uuid4()
    otp = f"{randbelow(1_000_000):06d}"
    expires = datetime.now(timezone.utc) + timedelta(minutes=settings.OTP_EXPIRY_MINUTES)
    result = await hostel_rpc("hostel_issue_otp", p_parcel=str(parcel_id), p_student=str(student),
                              p_version=str(version), p_hash=handover_digest(otp, parcel_id, student, version),
                              p_minutes=settings.OTP_EXPIRY_MINUTES, p_attempts=settings.OTP_MAX_ATTEMPTS)
    delivery_result(result)
    response.headers["Cache-Control"] = "no-store"
    return {"otp": otp, "expires_at": expires.isoformat()}


@router.post("/deliveries/{parcel_id}/handover")
async def verify_handover(parcel_id: UUID, body: Handover, user: UserProfile = Depends(require_runner)):
    raw = await hostel_rpc("hostel_read_otp", p_parcel=str(parcel_id), p_runner=user.id)
    if raw is None:
        raise HTTPException(409, "Hostel code unavailable or parcel already delivered.")
    proof = read(HostelProof, raw)
    match = compare_digest(handover_digest(body.otp, parcel_id, proof.student, proof.version), proof.digest)
    return delivery_result(await hostel_rpc("hostel_finish_task", p_actor=user.id, p_parcel=str(parcel_id),
                           p_action="deliver", p_version=str(proof.version), p_match=match,
                           p_cooldown=settings.OTP_COOLDOWN_SECONDS))


@router.post("/deliveries/{parcel_id}/exception")
async def report_failure(parcel_id: UUID, user: UserProfile = Depends(require_runner)):
    return delivery_result(await hostel_rpc("hostel_finish_task", p_actor=user.id, p_parcel=str(parcel_id), p_action="failed"))


@router.post("/deliveries/{parcel_id}/return")
async def return_to_hub(parcel_id: UUID, user: UserProfile = Depends(require_hub_staff)):
    return delivery_result(await hostel_rpc("hostel_finish_task", p_actor=user.id, p_parcel=str(parcel_id), p_action="return"))
