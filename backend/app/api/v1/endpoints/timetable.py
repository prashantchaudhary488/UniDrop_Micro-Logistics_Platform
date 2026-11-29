"""Role-scoped timetable and availability endpoints."""

from datetime import datetime, timedelta, timezone
import asyncio
import re
import subprocess
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from PIL import Image
from app.ocr.exceptions import OCRTimeoutError, OCRExecutionError, OCRDisabledError, TesseractUnavailableError
from app.services.timetable_scan import MAX_BYTES, document_entries
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.api.deps import require_roles
from app.core.config import settings
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole
from app.services.timetable import Availability, Lecture, TIMEZONE_NAME, evaluate_availability

router = APIRouter()
require_student = require_roles([UserRole.STUDENT])
require_timetable_access = require_roles([UserRole.STUDENT, UserRole.HUB_STAFF, UserRole.ADMIN])


class TimetableResponse(BaseModel):
    timezone: str = TIMEZONE_NAME
    lectures: list[Lecture]


def current_time() -> datetime:
    return datetime.now(timezone.utc)


async def _student_lectures(student_id: str, user: UserProfile) -> list[Lecture]:
    if student_id == "me":
        student_id = user.student_id or ""
    try:
        student_id = str(UUID(student_id))
    except ValueError:
        if not student_id:
            raise HTTPException(403, "The account is not linked to a student.") from None
        raise HTTPException(422, "Invalid student ID.") from None

    if user.role == UserRole.STUDENT and student_id != user.student_id:
        raise HTTPException(403, "You can only view your own timetable.")
    try:
        student = await db.get_student_by_id(student_id)
        if student is None:
            raise HTTPException(404, "Student not found.")
        if not isinstance(student, dict) or student.get("id") != student_id:
            raise DatabaseOperationError("Unexpected student record.")
        return await db.get_student_lectures(student_id)
    except DatabaseOperationError:
        raise HTTPException(502, "Could not retrieve the timetable.") from None


@router.get("/{student_id}/schedule", response_model=TimetableResponse)
async def get_timetable(student_id: str, user: UserProfile = Depends(require_timetable_access)):
    return TimetableResponse(lectures=await _student_lectures(student_id, user))


@router.get("/{student_id}/schedule/current", response_model=Availability)
async def get_availability(
    student_id: str, user: UserProfile = Depends(require_timetable_access),
    now: datetime = Depends(current_time),
):
    return evaluate_availability(
        await _student_lectures(student_id, user), now,
        minimum_gap=timedelta(minutes=settings.NOTIFICATION_MIN_FREE_MINUTES),
        holidays=frozenset(settings.CAMPUS_HOLIDAYS),
    )

class ClassInput(Lecture):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    subject_name: str = Field(min_length=1, max_length=120)
    room_or_lab: str | None = Field(default=None, max_length=100)
    faculty_name: str | None = Field(default=None, max_length=100)

    @field_validator("start_time", "end_time", mode="before")
    @classmethod
    def require_local_text(cls, value):
        if not isinstance(value, str) or not re.fullmatch(
            r"(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?", value
        ):
            raise ValueError("Enter campus-local time as HH:MM or HH:MM:SS.")
        return value

    @field_validator("id")
    @classmethod
    def reject_id(cls, value):
        if value is not None:
            raise ValueError("Provide class IDs through the URL only.")
        return value


async def mutate_class(user, action, item=None, fields=None):
    if not user.student_id:
        raise HTTPException(403, "The account is not linked to a student.")
    try:
        result = await db._scheduling_request("POST", db._rpc_url("mutate_student_timetable"), json={
            "p_actor": user.id, "p_action": action, "p_id": str(item) if item else None,
            "p_fields": fields.model_dump(mode="json", exclude={"id"}) if fields else None,
        })
        if not isinstance(result, dict):
            raise DatabaseOperationError("Unexpected timetable response.")
        if "error" in result:
            errors = {"missing": (404, "Class not found."), "overlap": (409, "Class overlaps an existing class or another edit. Refresh and try again."),
                      "forbidden": (403, "Timetable changes are forbidden."), "invalid": (422, "Invalid class fields.")}
            raise HTTPException(*errors.get(str(result["error"]), (502, "Timetable update unavailable.")))
        lecture = Lecture.model_validate(result)
        if not lecture.id or (item and lecture.id != item) or result.get("student_id") != user.student_id:
            raise DatabaseOperationError("Unexpected timetable identity.")
        return lecture
    except (DatabaseOperationError, ValidationError):
        raise HTTPException(502, "Timetable update unavailable.") from None


@router.post("/me/schedule", response_model=Lecture, status_code=201)
async def add_class(fields: ClassInput, user: UserProfile = Depends(require_student)):
    return await mutate_class(user, "add", fields=fields)


@router.put("/me/schedule/{item}", response_model=Lecture)
async def update_class(item: UUID, fields: ClassInput, user: UserProfile = Depends(require_student)):
    return await mutate_class(user, "update", item, fields)


@router.delete("/me/schedule/{item}", status_code=204)
async def delete_class(item: UUID, user: UserProfile = Depends(require_student)):
    await mutate_class(user, "delete", item)


class PickupWindow(BaseModel):
    timezone: str = TIMEZONE_NAME
    starts_at: datetime | None
    ends_at: datetime | None


@router.get("/me/schedule/pickup-window", response_model=PickupWindow)
async def get_pickup_window(user: UserProfile = Depends(require_student), now: datetime = Depends(current_time)):
    gap = timedelta(minutes=settings.NOTIFICATION_MIN_FREE_MINUTES)
    result = evaluate_availability(await _student_lectures("me", user), now, minimum_gap=gap,
                                   holidays=frozenset(settings.CAMPUS_HOLIDAYS))
    start = result.next_available_slot
    return PickupWindow(starts_at=start, ends_at=start + gap if start else None)

class ScanEntry(BaseModel):
    day_of_week: int | None
    subject_name: str
    start_time: str | None
    end_time: str | None
    room_or_lab: str | None
    faculty_name: str | None
    review_status: Literal["review", "incomplete"]
    warnings: list[str]


class ScanResult(BaseModel):
    entries: list[ScanEntry]


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["merge", "replace"]
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")
    confirmed: Literal[True]
    classes: list[ClassInput] = Field(min_length=1, max_length=100)


class ImportPreview(BaseModel):
    revision: str = Field(pattern=r"^[a-f0-9]{32}$")
    existing: int = Field(ge=0)


class ImportResult(BaseModel):
    added: int = Field(ge=0)
    skipped: int = Field(ge=0)
    replaced: int = Field(ge=0)


scan_slots = asyncio.Semaphore(2)


class UploadTooLarge(MultiPartException):
    pass


@router.post("/me/schedule/scan", response_model=ScanResult, openapi_extra={
    "requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {"type": "object", "required": ["file"], "properties": {
            "file": {"type": "string", "format": "binary"},
        }},
    }}},
})
async def scan_schedule(request: Request, user: UserProfile = Depends(require_student)):
    if not user.student_id:
        raise HTTPException(403, "The account is not linked to a student.")
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(415, "Use a multipart timetable upload.")

    async def bounded_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_BYTES + 64 * 1024:
                raise UploadTooLarge("Upload exceeds limit")
            yield chunk

    try:
        form = await MultiPartParser(request.headers, bounded_stream(), max_files=1, max_fields=0).parse()
    except UploadTooLarge:
        raise HTTPException(413, "Timetable upload exceeds 5 MiB.") from None
    except (MultiPartException, ValueError):
        raise HTTPException(422, "Invalid timetable upload.") from None
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(422, "A timetable file is required.")
        data = await file.read(MAX_BYTES + 1)
    finally:
        await form.close()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Timetable upload exceeds 5 MiB.")
    if not data.startswith((b"%PDF-", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        raise HTTPException(415, "Upload a JPEG, PNG or PDF timetable.")
    if scan_slots.locked():
        raise HTTPException(429, "Timetable scanning is busy. Try again later.")
    async with scan_slots:
        try:
            return ScanResult(entries=await asyncio.to_thread(document_entries, data))
        except (subprocess.TimeoutExpired, OCRTimeoutError):
            raise HTTPException(504, "Timetable scanning timed out.") from None
        except (OCRExecutionError, OCRDisabledError, TesseractUnavailableError, RuntimeError):
            raise HTTPException(503, "Timetable OCR is unavailable.") from None
        except (subprocess.CalledProcessError, Image.DecompressionBombError, OSError, ValueError):
            raise HTTPException(422, "The timetable file is malformed, encrypted or exceeds processing limits.") from None


async def import_rpc(user, mode, response_model, revision=None, entries=None):
    if not user.student_id:
        raise HTTPException(403, "The account is not linked to a student.")
    try:
        result = await db._scheduling_request("POST", db._rpc_url("import_student_timetable"), json={
            "p_actor": user.id, "p_mode": mode, "p_revision": revision, "p_classes": entries,
        })
        if isinstance(result, dict) and "error" in result:
            errors = {"forbidden": (403, "Timetable import is forbidden."),
                      "invalid": (422, "Review the class fields before importing."),
                      "stale": (409, "Your timetable changed. Review it before trying again."),
                      "overlap": (409, "Classes overlap. Review the draft and existing timetable.")}
            raise HTTPException(*errors.get(str(result["error"]), (502, "Timetable import unavailable.")))
        return response_model.model_validate(result)
    except (DatabaseOperationError, ValidationError):
        raise HTTPException(502, "Timetable import unavailable. Refresh before retrying.") from None


@router.get("/me/schedule/import", response_model=ImportPreview)
async def preview_import(user: UserProfile = Depends(require_student)):
    return await import_rpc(user, "preview", ImportPreview)


@router.post("/me/schedule/import", response_model=ImportResult)
async def import_schedule(payload: ImportRequest, user: UserProfile = Depends(require_student)):
    return await import_rpc(user, payload.mode, ImportResult, payload.revision,
                            [entry.model_dump(mode="json", exclude={"id"}) for entry in payload.classes])
