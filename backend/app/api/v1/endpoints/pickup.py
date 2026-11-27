"""Privacy-safe pickup notification history and staff OTP workflow."""

import asyncio
from base64 import b64encode
import re
from typing import Literal
from uuid import UUID

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, Response, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from app.api.deps import require_hub_staff, require_roles
from app.core.config import settings
from app.db.supabase import DatabaseOperationError
from app.models.user import UserProfile, UserRole
from app.ocr.exceptions import OCRException
from app.ocr.image_validator import validate_image
from app.services.pickup import issue_student_credentials, pickup_rpc, verify_pickup, verify_pickup_qr

class PickupRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if "/verification/" not in self.path:
            return handler

        async def handle(request: Request):
            try:
                return await handler(request)
            except (StarletteHTTPException, RequestValidationError):
                raise
            except Exception:
                raise HTTPException(500, "Pickup service is unavailable.", headers=NO_STORE) from None

        return handle


router = APIRouter(route_class=PickupRoute)
history_access = require_roles([UserRole.STUDENT, UserRole.HUB_STAFF, UserRole.ADMIN])
student_access = require_roles([UserRole.STUDENT])
NO_STORE = {"Cache-Control": "no-store"}
QR_PATTERN = r"^ud1\.[0-9a-f]{32}\.[A-Za-z0-9_-]{43}$"
_scan_slots = asyncio.Semaphore(2)
DeliveryStatus = Literal["pending", "scheduled", "mock_logged", "mock_dispatched",
                         "whatsapp_sent", "whatsapp_delivered", "failed"]


class HistoryRow(BaseModel):
    id: UUID
    parcel_id: UUID
    delivery_status: DeliveryStatus
    scheduled_for: AwareDatetime
    sent_at: AwareDatetime | None
    created_at: AwareDatetime
    mock_flag: bool


class PickupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parcel_id: UUID
    otp: str = Field(pattern=r"^[0-9]{6}$")


@router.get("/notifications/logs")
async def history(
    user: UserProfile = Depends(history_access), status: DeliveryStatus | None = None,
    parcel_id: UUID | None = None, before: UUID | None = None,
    date_from: AwareDatetime | None = None, date_to: AwareDatetime | None = None,
    page_size: int = Query(20, ge=1, le=100),
):
    if user.role == UserRole.STUDENT and not user.student_id:
        raise HTTPException(403, "The account is not linked to a student.")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Invalid date range.")
    try:
        rows = await pickup_rpc(
            "list_pickup_history", p_student=user.student_id if user.role == UserRole.STUDENT else None,
            p_status=status, p_parcel=str(parcel_id) if parcel_id else None,
            p_before=str(before) if before else None, p_limit=page_size + 1,
            p_from=date_from.isoformat() if date_from else None, p_to=date_to.isoformat() if date_to else None,
        )
        items = TypeAdapter(list[HistoryRow]).validate_python(rows)
    except (DatabaseOperationError, ValidationError):
        raise HTTPException(502, "Notification history is unavailable.") from None
    return {"items": items[:page_size], "next_cursor": items[page_size - 1].id if len(items) > page_size else None}


@router.post("/verification/verify")
async def verify(request: PickupRequest, user: UserProfile = Depends(require_hub_staff)):
    try:
        result = await verify_pickup(request.parcel_id, request.otp, user.id)
    except DatabaseOperationError:
        raise HTTPException(502, "Pickup verification is unavailable.") from None
    return _pickup_result(result)


def _pickup_result(result: str):
    if result == "collected":
        return {"status": result}
    if result == "locked":
        raise HTTPException(429, "Pickup verification is temporarily locked.")
    if result == "invalid":
        raise HTTPException(400, "Incorrect pickup code.")
    if result == "expired":
        raise HTTPException(409, "Pickup credential expired.")
    raise HTTPException(409, "Pickup credential unavailable or parcel already collected.")


@router.post("/verification/reissue/{parcel_id}", status_code=202)
async def reissue(parcel_id: UUID, user: UserProfile = Depends(require_hub_staff)):
    try:
        queued = await pickup_rpc("requeue_pickup_otp", p_parcel=str(parcel_id), p_staff=user.id,
                                  p_cooldown=settings.OTP_COOLDOWN_SECONDS)
    except DatabaseOperationError:
        raise HTTPException(502, "Pickup reissuance is unavailable.") from None
    if queued is not True:
        raise HTTPException(409, "Pickup code cannot be reissued yet.")
    return {"status": "queued"}


class QRPickupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    parcel_id: UUID
    qr_token: str = Field(pattern=QR_PATTERN)


@router.post("/verification/verify-qr")
async def verify_qr(request: QRPickupRequest, user: UserProfile = Depends(require_hub_staff)):
    try:
        return _pickup_result(await verify_pickup_qr(request.parcel_id, request.qr_token, user.id))
    except DatabaseOperationError:
        raise HTTPException(502, "Pickup verification is unavailable.") from None


@router.post("/verification/credential/{parcel_id}")
async def issue_credentials(parcel_id: UUID, response: Response, user: UserProfile = Depends(student_access)):
    if not user.student_id:
        raise HTTPException(403, "The account is not linked to a student.", headers=NO_STORE)
    try:
        result = await issue_student_credentials(parcel_id, UUID(user.student_id))
    except (DatabaseOperationError, ValueError):
        raise HTTPException(502, "Pickup credentials are unavailable.", headers=NO_STORE) from None
    if result["status"] == "cooldown":
        headers = {**NO_STORE, "Retry-After": str(settings.STUDENT_CREDENTIAL_REGEN_SECONDS)}
        raise HTTPException(429, "Wait before regenerating pickup credentials.", headers=headers)
    if result["status"] == "locked":
        raise HTTPException(429, "Ask hub staff for help with locked pickup credentials.", headers=NO_STORE)
    if result["status"] != "issued":
        raise HTTPException(409, "Pickup credentials are unavailable for this parcel.", headers=NO_STORE)
    response.headers.update(NO_STORE)
    try:
        result["qr_image"] = await run_in_threadpool(_render_qr, result["qr_token"])
    except (cv2.error, HTTPException):
        # Issuance already succeeded. Keep the usable OTP and manual QR token.
        result["qr_image"] = None
    return result


def _render_qr(token: str) -> str:
    bitmap = cv2.QRCodeEncoder_create().encode(token)
    bitmap = cv2.copyMakeBorder(bitmap, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    bitmap = cv2.resize(bitmap, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
    ok, png = cv2.imencode(".png", bitmap)
    if not ok:
        raise HTTPException(502, "Pickup QR image is unavailable.", headers=NO_STORE)
    return "data:image/png;base64," + b64encode(png).decode("ascii")


def _decode_qr(frame: bytes) -> str:
    try:
        with validate_image(frame) as image:
            if image.width * image.height > 1280 * 960:
                raise HTTPException(422, "Camera frame is too large.")
            pixels = np.asarray(image.convert("L"))
        token, _, _ = cv2.QRCodeDetector().detectAndDecode(pixels)
    except (OCRException, cv2.error):
        raise HTTPException(422, "Invalid camera frame.") from None
    return token


@router.post("/verification/scan-qr/{parcel_id}")
async def scan_qr(parcel_id: UUID, frame: UploadFile = File(...), user: UserProfile = Depends(require_hub_staff)):
    limit = 512 * 1024
    try:
        image = await frame.read(limit + 1)
    finally:
        await frame.close()
    if len(image) > limit:
        raise HTTPException(422, "Camera frame is too large.")
    async with _scan_slots:
        token = await run_in_threadpool(_decode_qr, image)
    if not re.fullmatch(QR_PATTERN, token):
        return Response(status_code=204, headers=NO_STORE)
    try:
        return _pickup_result(await verify_pickup_qr(parcel_id, token, user.id))
    except DatabaseOperationError:
        raise HTTPException(502, "Pickup verification is unavailable.") from None
