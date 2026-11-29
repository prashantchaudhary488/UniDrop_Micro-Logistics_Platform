"""Deterministic weekly timetable evaluation in campus time."""

from datetime import date, datetime, time, timedelta, timezone
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, model_validator

try:
    CAMPUS_TZ = ZoneInfo("Asia/Kolkata")
except ZoneInfoNotFoundError:
    # Windows without an IANA database: modern Kolkata has no seasonal offset changes.
    CAMPUS_TZ = timezone(timedelta(hours=5, minutes=30), "Asia/Kolkata")

TIMEZONE_NAME = "Asia/Kolkata"


class Lecture(BaseModel):
    id: UUID | None = None
    day_of_week: int = Field(ge=1, le=7)
    subject_name: str
    start_time: time
    end_time: time
    room_or_lab: str | None = None
    faculty_name: str | None = None

    @model_validator(mode="after")
    def validate_times(self):
        if self.start_time.tzinfo or self.end_time.tzinfo or self.end_time <= self.start_time:
            raise ValueError("Lecture times must be ordered campus-local times.")
        return self


class LectureOccurrence(BaseModel):
    subject_name: str
    starts_at: datetime
    ends_at: datetime


class Availability(BaseModel):
    timezone: str = TIMEZONE_NAME
    has_timetable: bool
    in_class: bool
    active_lectures: list[LectureOccurrence]
    upcoming_lecture: LectureOccurrence | None
    class_ends_at: datetime | None = None
    next_available_slot: datetime | None


def evaluate_availability(
    lectures: list[Lecture],
    now: datetime,
    *,
    minimum_gap: timedelta = timedelta(minutes=15),
    holidays: frozenset[date] = frozenset(),
) -> Availability:
    """Use half-open lecture intervals and find the first gap long enough for scheduling."""
    if now.utcoffset() is None:
        raise ValueError("Current time must be timezone-aware.")
    now = now.astimezone(timezone.utc)
    if not lectures:
        return Availability(has_timetable=False, in_class=False, active_lectures=[],
                            upcoming_lecture=None, next_available_slot=None)

    local_date = now.astimezone(CAMPUS_TZ).date()
    occurrences = []
    for offset in range(15):
        day = local_date + timedelta(days=offset)
        if day in holidays:
            continue
        for lecture in lectures:
            if lecture.day_of_week == day.isoweekday():
                start = datetime.combine(day, lecture.start_time, CAMPUS_TZ).astimezone(timezone.utc)
                end = datetime.combine(day, lecture.end_time, CAMPUS_TZ).astimezone(timezone.utc)
                if end > now:
                    occurrences.append(LectureOccurrence(subject_name=lecture.subject_name, starts_at=start, ends_at=end))

    occurrences.sort(key=lambda item: (item.starts_at, item.ends_at, item.subject_name))
    active = [item for item in occurrences if item.starts_at <= now]
    upcoming = next((item for item in occurrences if item.starts_at > now), None)
    candidate = now
    class_ends_at = None
    for item in occurrences:
        if item.starts_at >= candidate + minimum_gap:
            break
        candidate = max(candidate, item.ends_at)
    if active:
        class_ends_at = max(item.ends_at for item in active)
        for item in occurrences:
            if item.starts_at > class_ends_at:
                break
            class_ends_at = max(class_ends_at, item.ends_at)

    horizon = datetime.combine(local_date + timedelta(days=15), time.min, CAMPUS_TZ).astimezone(timezone.utc)
    return Availability(
        has_timetable=True, in_class=bool(active), active_lectures=active,
        upcoming_lecture=upcoming, class_ends_at=class_ends_at,
        next_available_slot=candidate if candidate + minimum_gap <= horizon else None,
    )
