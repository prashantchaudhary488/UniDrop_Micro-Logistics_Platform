"""Role-scoped timetable and availability endpoints."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import require_roles
from app.core.config import settings
from app.db.supabase import DatabaseOperationError, db
from app.models.user import UserProfile, UserRole
from app.services.timetable import Availability, Lecture, TIMEZONE_NAME, evaluate_availability

router = APIRouter()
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
