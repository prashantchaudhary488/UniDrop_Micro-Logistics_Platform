"""Admin-only analytics, aggregate CSV reports and directory operations."""

import csv
from datetime import date, datetime, timedelta
from io import StringIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.deps import require_admin
from app.db.supabase import DatabaseOperationError, db
from app.models.parcel import ParcelStatus
from app.models.user import UserProfile
from app.services.timetable import CAMPUS_TZ

router = APIRouter()
Directory = Literal["students", "users", "hostels", "schedules", "audit"]
Report = Literal["parcels", "status", "hostel", "batches", "runners", "notifications", "exceptions", "audit"]


class Point(BaseModel):
    series: Literal["volume", "status", "courier", "hostel", "method", "hours", "notifications",
                    "ocr", "batches", "runners", "exceptions", "audit"]
    label: str
    value: int
    secondary: int


class Metrics(BaseModel):
    received: int
    today: int
    pending: int
    collected: int
    delivered: int
    exceptions: int
    active_batches: int
    failed_deliveries: int
    processing_minutes: float | None
    pickup_wait_minutes: float | None
    ocr_confidence: float | None
    ocr_scored: int
    ocr_accuracy: None = None
    students: int
    runner_accounts: int
    notifications: int
    real_delivered: int
    mock_receipts: int


class HostelOption(BaseModel):
    id: UUID
    name: str


class Dashboard(BaseModel):
    as_of: datetime
    metrics: Metrics
    points: list[Point]
    hostels: list[HostelOption]


class DirectoryRow(BaseModel):
    id: UUID
    label: str
    happened: datetime | None
    detail: dict[str, str | int | bool | None]


class DirectoryPage(BaseModel):
    total: int
    items: list[DirectoryRow]


class DirectoryEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hostel_id: UUID | None = None
    room: str | None = Field(None, max_length=32)
    delivery_point: str | None = Field(None, max_length=120)


async def admin_rpc(name, **params):
    try:
        return await db._scheduling_request("POST", db._rpc_url(name), json=params)
    except DatabaseOperationError:
        raise HTTPException(502, "Administrative data is unavailable.") from None


def parse(model, data):
    if data is None:
        raise HTTPException(403, "Administrative access denied.")
    try:
        return model.model_validate(data)
    except ValidationError:
        raise HTTPException(502, "Invalid administrative data response.") from None


def filters(
    date_from: date | None = None, date_to: date | None = None,
    hostel_id: UUID | None = None, status: ParcelStatus | None = None,
    courier: Annotated[str | None, Query(max_length=80)] = None,
    method: Literal["hub", "hostel", "undetermined"] | None = None,
    bucket: Literal["day", "week", "month"] = "day",
):
    end = date_to or datetime.now(CAMPUS_TZ).date()
    start = date_from or end - timedelta(days=min(6, end.toordinal() - 1))
    if not 0 <= (end - start).days <= 365 or end == date.max:
        raise HTTPException(422, "Choose a date range of up to 366 days.")
    return {
        "p_from": start.isoformat(), "p_to": end.isoformat(),
        "p_hostel": str(hostel_id) if hostel_id else None,
        "p_status": status.value if status else None,
        "p_courier": (courier or "").strip() or None, "p_method": method, "p_bucket": bucket,
    }


async def analytics(params: dict, admin: UserProfile):
    return parse(Dashboard, await admin_rpc("admin_parcel_analytics", p_admin=admin.id, **params))


@router.get("/analytics", response_model=Dashboard)
async def dashboard(params: dict = Depends(filters), admin: UserProfile = Depends(require_admin)):
    return await analytics(params, admin)


def csv_label(label: str) -> str:
    # Spreadsheet apps may skip leading whitespace and control characters.
    if label.lstrip().startswith(("=", "+", "-", "@", "\uff1d", "\uff0b", "\uff0d", "\uff20")) or label.startswith(("\t", "\r", "\n")):
        return "'" + label
    return label


@router.get("/reports/{report}.csv")
async def export(report: Report, params: dict = Depends(filters), admin: UserProfile = Depends(require_admin)):
    data = await analytics(params, admin)
    series = {"parcels": "volume"}.get(report, report)
    secondary = {"volume": "completed", "runners": "failed_attempts", "exceptions": "failed_deliveries"}
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(["label", "count", secondary.get(series, "secondary_count")])
    for point in data.points:
        if point.series == series:
            writer.writerow([csv_label(point.label), point.value, point.secondary])
    return Response(out.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{report}.csv"', "Cache-Control": "no-store",
    })


DIRECTORY_FIELDS = {
    "students": {"roll", "hostel_id", "hostel", "room"}, "users": {"role"},
    "hostels": {"campus_zone", "delivery_point", "active"},
    "schedules": {"day", "starts", "ends", "active"}, "audit": {"from", "to", "actor_role"},
}


@router.get("/directory/{kind}", response_model=DirectoryPage)
async def directory(
    kind: Directory, query: Annotated[str, Query(max_length=100)] = "",
    page: Annotated[int, Query(ge=1, le=1000)] = 1, size: Annotated[int, Query(ge=1, le=100)] = 20,
    hostel_id: UUID | None = None, admin: UserProfile = Depends(require_admin),
):
    data = parse(DirectoryPage, await admin_rpc(
        "admin_directory_page", p_admin=admin.id, p_kind=kind, p_query=query.strip(),
        p_page=page, p_size=size, p_hostel=str(hostel_id) if hostel_id else None,
    ))
    for item in data.items:
        item.detail = {key: value for key, value in item.detail.items() if key in DIRECTORY_FIELDS[kind]}
    return data


@router.patch("/directory/{kind}/{entity_id}")
async def update_directory(
    kind: Literal["students", "hostels"], entity_id: UUID, body: DirectoryEdit,
    admin: UserProfile = Depends(require_admin),
):
    if kind == "students":
        valid = body.hostel_id and (body.room or "").strip() and body.delivery_point is None
    else:
        valid = (body.delivery_point or "").strip() and body.room is None and body.hostel_id is None
    if not valid:
        raise HTTPException(422, "Provide valid hostel directory fields.")
    result = await admin_rpc(
        "admin_update_hostel_directory", p_admin=admin.id, p_entity=kind, p_id=str(entity_id),
        p_hostel=str(body.hostel_id) if body.hostel_id else None, p_room=body.room, p_point=body.delivery_point,
    )
    if result != "ok":
        code = {"forbidden": 403, "not_found": 404, "invalid": 422}.get(result, 502) if isinstance(result, str) else 502
        raise HTTPException(code, "Directory change could not be saved.")
    return {"status": "ok"}
