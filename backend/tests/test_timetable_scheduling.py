"""Phase 5A+B scheduling tests use synthetic records and mocked HTTP."""

import asyncio
import copy
import json
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest

from app.api.deps import get_current_user
from app.api.v1.endpoints.timetable import current_time
from app.core.config import settings
from app.db.supabase import DatabaseOperationError, db
from app.main import app
from app.models.parcel import ParcelStatus
from app.models.user import UserProfile, UserRole
from app.services.notification_scheduler import notification_due_at, schedule_pending_pickups
from app.services.timetable import Lecture, evaluate_availability

OWNER = "a5d5e630-5078-546c-bf41-10ff59322250"
STAFF = "00000000-0000-0000-0000-000000000002"
MONDAY = datetime(2026, 11, 23, 4, 30, tzinfo=timezone.utc)  # 10:00 IST


def lecture(start, end, day=1, subject="Synthetic lecture"):
    return Lecture(day_of_week=day, start_time=start, end_time=end, subject_name=subject)


@pytest.fixture(autouse=True)
def isolated_scheduling(monkeypatch):
    data = {**db._mock_data, "schedules": [], "parcels": [], "notifications": [], "parcel_audit_logs": []}
    monkeypatch.setattr(db, "_mock_data", data)
    monkeypatch.setattr(settings, "CAMPUS_HOLIDAYS", [])
    monkeypatch.setattr(settings, "NOTIFICATION_MIN_FREE_MINUTES", 15)
    monkeypatch.setattr(settings, "NOTIFICATION_MISSING_TIMETABLE_DELAY_MINUTES", 30)


def test_overlapping_and_consecutive_classes_form_one_busy_block():
    lectures = [
        lecture("09:00", "10:30"), lecture("09:55", "11:00"), lecture("11:00", "12:00"),
    ]
    result = evaluate_availability(lectures, MONDAY)
    assert result.in_class and len(result.active_lectures) == 2
    assert result.upcoming_lecture.starts_at == MONDAY + timedelta(hours=1)
    assert result.class_ends_at == result.next_available_slot == MONDAY + timedelta(hours=2)
    at_end = evaluate_availability(lectures, MONDAY + timedelta(hours=2))
    assert not at_end.in_class and at_end.next_available_slot == MONDAY + timedelta(hours=2)


@pytest.mark.parametrize("next_start,deferred", [("10:10", True), ("10:15", False)])
def test_minimum_free_gap(next_start, deferred):
    result = evaluate_availability([lecture(next_start, "11:00")], MONDAY)
    assert not result.in_class
    assert result.next_available_slot == MONDAY + timedelta(hours=int(deferred))


def test_day_boundary_weekend_and_holiday():
    late_sunday_utc = datetime(2026, 11, 22, 18, 25, tzinfo=timezone.utc)
    classes = [lecture("00:00", "00:30"), lecture("10:00", "11:00", day=6)]
    result = evaluate_availability(classes, late_sunday_utc)
    assert result.upcoming_lecture.starts_at == late_sunday_utc + timedelta(minutes=5)
    assert result.next_available_slot == late_sunday_utc + timedelta(minutes=35)
    holiday = evaluate_availability(classes, MONDAY, holidays=frozenset({date(2026, 11, 23)}))
    assert holiday.next_available_slot == MONDAY
    assert holiday.upcoming_lecture.starts_at == MONDAY + timedelta(days=5)


def test_missing_schedule_has_configurable_fallback(monkeypatch):
    assert not evaluate_availability([], MONDAY).has_timetable
    assert notification_due_at([], MONDAY, MONDAY) == MONDAY + timedelta(minutes=30)
    monkeypatch.setattr(settings, "NOTIFICATION_MISSING_TIMETABLE_DELAY_MINUTES", 0)
    assert notification_due_at([], MONDAY, MONDAY) == MONDAY


def test_notification_due_immediately_or_after_lecture():
    assert notification_due_at([lecture("14:00", "15:00")], MONDAY, MONDAY) == MONDAY
    assert notification_due_at([lecture("09:00", "11:00")], MONDAY, MONDAY) == MONDAY + timedelta(hours=1)


def _record(student_id=OWNER, **overrides):
    return {
        **lecture("09:00", "11:00").model_dump(mode="json"),
        "student_id": student_id, "is_active": True, **overrides,
    }


async def _auth(client, role):
    response = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.mark.asyncio
async def test_timetable_auth_ownership_and_staff_access(async_client, monkeypatch):
    other = next(row["id"] for row in db._mock_data["students"] if row["id"] != OWNER)
    db._mock_data["schedules"] = [
        _record(), _record(is_active=False), _record(other, subject_name="Other lecture"),
    ]
    monkeypatch.setitem(app.dependency_overrides, current_time, lambda: MONDAY)
    base = "/api/v1/students"
    assert (await async_client.get(f"{base}/me/schedule")).status_code == 401
    owner = await _auth(async_client, "student")
    own = await async_client.get(f"{base}/me/schedule", headers=owner)
    assert own.status_code == 200
    assert [row["subject_name"] for row in own.json()["lectures"]] == ["Synthetic lecture"]
    assert (await async_client.get(f"{base}/{other}/schedule/current", headers=owner)).status_code == 403
    current = await async_client.get(f"{base}/{OWNER}/schedule/current", headers=owner)
    assert current.status_code == 200
    assert current.json()["timezone"] == "Asia/Kolkata"
    assert current.json()["next_available_slot"] == "2026-11-23T05:30:00Z"
    for role in ("hub_staff", "admin"):
        staff = await _auth(async_client, role)
        response = await async_client.get(f"{base}/{other}/schedule", headers=staff)
        assert response.status_code == 200
        assert response.json()["lectures"][0]["subject_name"] == "Other lecture"
    assert (await async_client.get(f"{base}/{uuid4()}/schedule", headers=staff)).status_code == 404


def _mock_live(monkeypatch, handler):
    client_type = httpx.AsyncClient
    monkeypatch.setattr(type(settings), "mock_auth_enabled", property(lambda self: False))
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    monkeypatch.setattr(db, "_get_auth_headers", lambda **kwargs: {"apikey": "synthetic"})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=httpx.MockTransport(handler)))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["http", "wrong_owner"])
async def test_live_timetable_failure_does_not_fall_back(async_client, monkeypatch, failure):
    db._mock_data["schedules"] = [_record()]
    profile = UserProfile(id=STAFF, role=UserRole.HUB_STAFF, email="test@example.com", full_name="Test Staff")
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: profile)

    def handler(request):
        if request.url.path.endswith("/students"):
            return httpx.Response(200, json=[{"id": OWNER}])
        assert request.url.path.endswith("/class_schedules")
        assert request.url.params["student_id"] == f"eq.{OWNER}"
        assert request.url.params["is_active"] == "eq.true"
        if failure == "http":
            return httpx.Response(503)
        return httpx.Response(200, json=[_record(str(uuid4()))])

    _mock_live(monkeypatch, handler)
    response = await async_client.get(f"/api/v1/students/{OWNER}/schedule")
    assert response.status_code == 502
    assert "Synthetic lecture" not in response.text


def _parcel(status="verified", recipient_id=OWNER):
    row = {"id": str(uuid4()), "status": status, "recipient_id": recipient_id, "updated_at": MONDAY.isoformat()}
    db._mock_data["parcels"].append(row)
    return row


async def _transition(parcel, status):
    return await db.update_parcel_status_atomic(
        parcel_id=parcel["id"], new_status=ParcelStatus(status), changed_by=STAFF,
        change_reason="Synthetic transition",
    )


@pytest.mark.asyncio
async def test_readiness_queue_is_idempotent_and_skips_historical_or_unassigned_parcels():
    historical = _parcel("ready_for_pickup")
    unassigned = _parcel(recipient_id=None)
    parcel = _parcel()
    await _transition(unassigned, "ready_for_pickup")
    await _transition(parcel, "ready_for_pickup")
    now = datetime.fromisoformat(parcel["updated_at"])
    assert await schedule_pending_pickups(now=now) == (1, 0)
    assert await schedule_pending_pickups(now=now) == (0, 0)
    job, = db._mock_data["notifications"]
    assert job["parcel_id"] == parcel["id"] != historical["id"]
    assert job["delivery_status"] == "scheduled"
    assert datetime.fromisoformat(job["scheduled_for"]) == now + timedelta(minutes=30)
    assert parcel["status"] == "ready_for_pickup"
    assert len(db._mock_data["parcel_audit_logs"]) == 2


@pytest.mark.asyncio
async def test_stale_job_is_suspended_and_reentry_reuses_it():
    parcel = _parcel()
    await _transition(parcel, "ready_for_pickup")
    first = copy.deepcopy((await db.list_pending_pickup_notifications())[0])
    ready_at = datetime.fromisoformat(first["parcel"]["updated_at"])
    await _transition(parcel, "exception")
    assert await db.list_pending_pickup_notifications() == []
    assert not await db.finalize_pickup_schedule(first["id"], ready_at, ready_at)
    await _transition(parcel, "verified")
    await _transition(parcel, "ready_for_pickup")
    assert not await db.finalize_pickup_schedule(first["id"], ready_at, ready_at)
    assert len(db._mock_data["notifications"]) == 1
    assert (await db.list_pending_pickup_notifications())[0]["id"] == first["id"]


@pytest.mark.asyncio
async def test_parallel_workers_can_only_finalize_once(monkeypatch):
    parcel = _parcel()
    await _transition(parcel, "ready_for_pickup")
    original = db.get_student_lectures
    arrived = 0
    both = asyncio.Event()

    async def barrier(student_id):
        nonlocal arrived
        arrived += 1
        if arrived == 2:
            both.set()
        await asyncio.wait_for(both.wait(), timeout=2)
        return await original(student_id)

    monkeypatch.setattr(db, "get_student_lectures", barrier)
    now = datetime.fromisoformat(parcel["updated_at"])
    results = await asyncio.gather(schedule_pending_pickups(now=now), schedule_pending_pickups(now=now))
    assert sorted(results) == [(0, 0), (1, 0)]
    assert len(db._mock_data["notifications"]) == 1


@pytest.mark.asyncio
async def test_live_worker_failure_keeps_job_retryable(monkeypatch):
    notification_id = str(uuid4())
    attempts = 0

    def handler(request):
        nonlocal attempts
        if request.url.path.endswith("/list_pending_pickup_schedules"):
            cursor = json.loads(request.content)["p_after"]
            assert cursor in (None, notification_id)
            rows = [] if cursor else [{
                "id": notification_id, "student_id": OWNER,
                "parcel": {"updated_at": MONDAY.isoformat()},
            }]
            return httpx.Response(200, json=rows)
        if request.url.path.endswith("/class_schedules"):
            return httpx.Response(200, json=[_record()])
        assert request.url.path.endswith("/finalize_pickup_notification_schedule")
        attempts += 1
        assert b"2026-11-23T05:30:00" in request.content
        return httpx.Response(503) if attempts == 1 else httpx.Response(200, json=True)

    _mock_live(monkeypatch, handler)
    assert await schedule_pending_pickups(now=MONDAY) == (0, 1)
    assert await schedule_pending_pickups(now=MONDAY) == (1, 0)



@pytest.mark.asyncio
async def test_failed_readiness_audit_leaves_no_notification_job(monkeypatch):
    parcel = _parcel()

    def fail_audit(_record):
        raise ValueError("Synthetic audit failure")

    monkeypatch.setattr(db, "_append_mock_audit_log", fail_audit)
    with pytest.raises(DatabaseOperationError):
        await _transition(parcel, "ready_for_pickup")
    assert parcel["status"] == "verified"
    assert not db._mock_data["notifications"]


def test_migration_keeps_queue_transition_only_and_rpc_service_only():
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261125000004_schedule_pickup_notifications.sql"
    sql = " ".join(path.read_text(encoding="utf-8").lower().split())
    assert "after update of status on public.parcels" in sql
    assert "when (old.status is distinct from new.status)" in sql
    assert "on conflict (parcel_id) where message_template_name = 'parcel_ready_pickup'" in sql
    assert "p.updated_at = p_ready_at for update of p" in sql
    assert "and (delivery_status = 'pending'" in sql
    assert "from public, anon, authenticated; grant execute on function public.finalize_pickup_notification_schedule" in sql
    assert "to service_role;" in sql



@pytest.mark.asyncio
async def test_missing_phone_is_durable_and_recovers_without_reentry(monkeypatch):
    students = copy.deepcopy(db._mock_data["students"])
    monkeypatch.setitem(db._mock_data, "students", students)
    student = next(row for row in students if row["id"] == OWNER)
    student["phone"] = " "
    parcel = _parcel()
    await _transition(parcel, "ready_for_pickup")
    job, = db._mock_data["notifications"]
    assert (job["delivery_status"], job["failure_reason"], job["recipient_phone"]) == (
        "failed", "missing_recipient_phone", "",
    )
    assert await db.list_pending_pickup_notifications() == []
    student["phone"] = "0000000000"
    now = datetime.fromisoformat(parcel["updated_at"])
    assert await schedule_pending_pickups(now=now) == (1, 0)
    assert job["delivery_status"] == "scheduled" and job["failure_reason"] is None
    assert await schedule_pending_pickups(now=now) == (0, 0)
    assert len(db._mock_data["notifications"]) == 1


@pytest.mark.asyncio
async def test_phone_removed_between_listing_and_finalize_is_recoverable(monkeypatch):
    students = copy.deepcopy(db._mock_data["students"])
    monkeypatch.setitem(db._mock_data, "students", students)
    student = next(row for row in students if row["id"] == OWNER)
    parcel = _parcel()
    await _transition(parcel, "ready_for_pickup")
    snapshot, = await db.list_pending_pickup_notifications()
    now = datetime.fromisoformat(snapshot["parcel"]["updated_at"])
    student["phone"] = ""
    assert not await db.finalize_pickup_schedule(snapshot["id"], now, now)
    job, = db._mock_data["notifications"]
    assert job["failure_reason"] == "missing_recipient_phone"


@pytest.mark.asyncio
async def test_worker_continues_past_malformed_rows_and_timetables(monkeypatch):
    good_ids = [f"00000000-0000-0000-0000-{value:012d}" for value in range(1, 5)]
    rows = [
        {"id": good_ids[0], "student_id": OWNER, "parcel": {"updated_at": "bad"}},
        {"id": "bad"},
        {"id": good_ids[1], "student_id": str(uuid4()), "parcel": {"updated_at": MONDAY.isoformat()}},
        {"id": good_ids[2], "student_id": OWNER, "parcel": {"updated_at": MONDAY.isoformat()}},
    ]
    last = {"id": good_ids[3], "student_id": OWNER, "parcel": {"updated_at": MONDAY.isoformat()}}
    seen = []

    async def list_jobs(cursor):
        if cursor is None:
            return rows
        if cursor == good_ids[2]:
            return [last]
        assert cursor == good_ids[3]
        return []

    async def get_lectures(student_id):
        if student_id != OWNER:
            Lecture.model_validate({"day_of_week": 99})
        return []

    async def finalize(job_id, ready_at, scheduled_for):
        seen.append(job_id)
        return True

    monkeypatch.setattr(db, "list_pending_pickup_notifications", list_jobs)
    monkeypatch.setattr(db, "get_student_lectures", get_lectures)
    monkeypatch.setattr(db, "finalize_pickup_schedule", finalize)
    assert await schedule_pending_pickups(now=MONDAY) == (2, 3)
    assert seen == good_ids[2:]


@pytest.mark.asyncio
async def test_scheduled_job_is_cancelled_then_reused_on_reentry():
    parcel = _parcel()
    await _transition(parcel, "ready_for_pickup")
    ready_at = datetime.fromisoformat(parcel["updated_at"])
    assert await schedule_pending_pickups(now=ready_at) == (1, 0)
    job, = db._mock_data["notifications"]
    await _transition(parcel, "exception")
    assert (job["delivery_status"], job["failure_reason"]) == ("failed", "parcel_not_ready")
    assert await db.list_pending_pickup_notifications() == []
    await _transition(parcel, "verified")
    await _transition(parcel, "ready_for_pickup")
    assert not await db.finalize_pickup_schedule(job["id"], ready_at, ready_at)
    assert await schedule_pending_pickups() == (1, 0)
    assert db._mock_data["notifications"] == [job]


def test_notifications_allowed_when_weekend_or_holiday_has_no_classes(monkeypatch):
    saturday = MONDAY + timedelta(days=5)
    assert notification_due_at([lecture("09:00", "11:00")], saturday, saturday) == saturday
    weekend_lectures = [lecture("09:00", "11:00", day=6)]
    assert notification_due_at(weekend_lectures, saturday, saturday) == saturday + timedelta(hours=1)
    monkeypatch.setattr(settings, "CAMPUS_HOLIDAYS", [saturday.date()])
    assert notification_due_at(weekend_lectures, saturday, saturday) == saturday


def test_queue_uses_existing_notification_types_and_restricts_pending_reads():
    from pathlib import Path

    migrations = Path(__file__).resolve().parents[2] / "supabase/migrations"
    schema = (migrations / "20261124000001_initial_schema.sql").read_text(encoding="utf-8")
    rls = (migrations / "20261124000002_rls_policies.sql").read_text(encoding="utf-8")
    sql = (migrations / "20261125000004_schedule_pickup_notifications.sql").read_text(encoding="utf-8")
    for definition in (
        "recipient_phone TEXT NOT NULL", "failure_reason TEXT", "scheduled_for TIMESTAMPTZ NOT NULL",
        "sent_at TIMESTAMPTZ", "student_id UUID NOT NULL REFERENCES public.students(id)",
        "parcel_id UUID NOT NULL REFERENCES public.parcels(id)",
        "channel public.notification_channel", "delivery_status public.delivery_status",
        "'whatsapp'", "'pending'", "'scheduled'", "'failed'",
    ):
        assert definition in schema
    assert "ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY" in rls
    assert 'CREATE POLICY "notifications_select_policy"' in rls
    assert 'DROP POLICY IF EXISTS "notifications_select_policy"' not in sql
    assert 'DROP POLICY IF EXISTS "notifications_insert_policy"' in sql
    assert "p.recipient_id = n.student_id" in sql
    assert "n.sent_at IS NULL" in sql
    assert "p.status = 'ready_for_pickup' AND btrim(s.phone) <> ''" in sql
    assert "n.id > p_after" in sql and "ORDER BY n.id\n    LIMIT 100" in sql
    assert "GRANT EXECUTE ON FUNCTION public.list_pending_pickup_schedules(uuid) TO service_role" in sql


@pytest.mark.asyncio
async def test_timetable_writes_use_actor_identity_and_same_schedule(async_client, monkeypatch):
    owner = await _auth(async_client, "student")
    staff = await _auth(async_client, "hub_staff")
    now = MONDAY
    monkeypatch.setitem(app.dependency_overrides, current_time, lambda: now)
    profile = (await async_client.get("/api/v1/auth/me", headers=owner)).json()
    assert profile["student_id"] == OWNER
    base = "/api/v1/students/me/schedule"
    fields = {"day_of_week": 1, "subject_name": "  Synthetic class  ", "start_time": "09:00", "end_time": "11:00",
              "room_or_lab": "R1", "faculty_name": "Synthetic instructor"}
    item = str(uuid4())
    db._mock_data["schedules"] = []

    async def rpc(method, url, *, json):
        assert method == "POST" and url.endswith("/mutate_student_timetable")
        assert json["p_actor"] == profile["id"]
        classes = db._mock_data["schedules"]
        if json["p_action"] == "delete":
            return classes.pop()
        assert "student_id" not in json["p_fields"] and "id" not in json["p_fields"]
        row = _record(id=item, **json["p_fields"])
        classes[:] = [row]
        return row

    monkeypatch.setattr(db, "_scheduling_request", rpc)
    assert (await async_client.post(base, headers=staff, json=fields)).status_code == 403
    assert (await async_client.post(base, headers=owner, json={**fields, "student_id": str(uuid4())})).status_code == 422
    assert (await async_client.post(base, headers=owner, json={**fields, "end_time": "09:00"})).status_code == 422
    assert (await async_client.post(base, headers=owner, json={**fields, "end_time": "11:00+05:30"})).status_code == 422
    created = await async_client.post(base, headers=owner, json=fields)
    assert created.status_code == 201 and created.json()["subject_name"] == "Synthetic class"
    listed = (await async_client.get(base, headers=owner)).json()
    assert listed["lectures"][0]["id"] == item
    before = (await async_client.get(base + "/pickup-window", headers=owner)).json()
    assert datetime.fromisoformat(before["starts_at"]) == now + timedelta(hours=1)
    changed = await async_client.put(base + "/" + item, headers=owner, json={**fields, "start_time": "11:00", "end_time": "12:00"})
    assert changed.status_code == 200
    after = (await async_client.get(base + "/pickup-window", headers=owner)).json()
    assert datetime.fromisoformat(after["starts_at"]) == now
    assert datetime.fromisoformat(after["ends_at"]) == now + timedelta(minutes=15)
    assert notification_due_at(await db.get_student_lectures(OWNER), now, now) == now
    assert (await async_client.delete(base + "/" + item, headers=owner)).status_code == 204
    assert (await async_client.get(base + "/pickup-window", headers=owner)).json()["starts_at"] is None


@pytest.mark.asyncio
async def test_timetable_mutations_fail_closed_on_conflict_and_missing(async_client, monkeypatch):
    owner = await _auth(async_client, "student")
    base = "/api/v1/students/me/schedule"
    requests = []

    async def rpc(method, url, *, json):
        requests.append(json)
        if json["p_action"] == "delete":
            return {"error": "missing"}
        return {"error": "overlap"}

    monkeypatch.setattr(db, "_scheduling_request", rpc)
    fields = {"day_of_week": 1, "subject_name": "Synthetic", "start_time": "09:00", "end_time": "11:00"}
    responses = await asyncio.gather(*[async_client.post(base, headers=owner, json=fields) for _ in range(2)])
    assert [r.status_code for r in responses] == [409, 409]
    assert (await async_client.delete(base + "/" + str(uuid4()), headers=owner)).status_code == 404
    assert len(requests) == 3
