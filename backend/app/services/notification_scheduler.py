"""Resolve durable, pending pickup schedules. This worker never sends messages."""

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import UUID

from pydantic import AwareDatetime, BaseModel

from app.core.config import settings
from app.db.supabase import DatabaseOperationError, SupabaseDatabaseClient, db
from app.services.timetable import Lecture, evaluate_availability


class ReadinessSnapshot(BaseModel):
    updated_at: AwareDatetime


class PendingPickup(BaseModel):
    id: UUID
    student_id: UUID
    parcel: ReadinessSnapshot


def notification_due_at(lectures: list[Lecture], ready_at: datetime, now: datetime) -> datetime | None:
    now = max(now, ready_at).astimezone(timezone.utc)
    availability = evaluate_availability(
        lectures, now, minimum_gap=timedelta(minutes=settings.NOTIFICATION_MIN_FREE_MINUTES),
        holidays=frozenset(settings.CAMPUS_HOLIDAYS),
    )
    if not availability.has_timetable:
        fallback = ready_at.astimezone(timezone.utc) + timedelta(minutes=settings.NOTIFICATION_MISSING_TIMETABLE_DELAY_MINUTES)
        return max(now, fallback)
    return availability.next_available_slot


async def schedule_pending_pickups(
    database: SupabaseDatabaseClient = db, *, now: datetime | None = None,
    stop: asyncio.Event | None = None,
) -> tuple[int, int]:
    """Schedule pending jobs once. Failures stay pending and can be retried."""
    if now is not None and now.utcoffset() is None:
        raise ValueError("Current time must be timezone-aware.")
    cursor = None
    scheduled = failures = 0
    while stop is None or not stop.is_set():
        try:
            rows = await database.list_pending_pickup_notifications(cursor)
        except DatabaseOperationError:
            return scheduled, failures + 1
        if not rows:
            return scheduled, failures

        previous_cursor = cursor
        for row in rows:
            if stop is not None and stop.is_set():
                break
            try:
                job_id = str(UUID(str(row.get("id")))) if isinstance(row, dict) else None
            except ValueError:
                job_id = None
            if job_id is None or (previous_cursor is not None and job_id <= previous_cursor):
                failures += 1
                continue
            cursor = max(cursor or job_id, job_id)
            try:
                job = PendingPickup.model_validate(row)
                ready_at = job.parcel.updated_at
                lectures = await database.get_student_lectures(str(job.student_id))
                due_at = notification_due_at(lectures, ready_at, now or datetime.now(timezone.utc))
                if due_at is not None:
                    scheduled += await database.finalize_pickup_schedule(job_id, ready_at, due_at)
            except (DatabaseOperationError, ValueError):
                failures += 1

        if cursor == previous_cursor:
            return scheduled, failures

    return scheduled, failures


if __name__ == "__main__":
    scheduled, failures = asyncio.run(schedule_pending_pickups())
    print(f"Notifications scheduled: {scheduled}. Scheduling failures: {failures}.")
    raise SystemExit(int(failures > 0))
