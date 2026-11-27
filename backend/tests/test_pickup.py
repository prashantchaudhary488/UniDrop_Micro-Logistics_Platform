"""Synthetic worker and API tests. Database transaction contracts are checked statically."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.v1.endpoints import pickup as endpoints
from app.core.config import settings
from app.db.supabase import DatabaseOperationError
from app.services import pickup
from app.services.timetable import CAMPUS_TZ, Lecture


async def auth(client, role):
    response = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}, response.json()["user"]


def test_context_bound_otp_digest():
    parcel, student, version = uuid4(), uuid4(), uuid4()
    digest = pickup.otp_digest("000001", parcel, student, version)
    assert len(digest) == 64
    assert digest == pickup.otp_digest("000001", parcel, student, version)
    assert digest != pickup.otp_digest("000001", uuid4(), student, version)
    assert digest != pickup.otp_digest("000001", parcel, uuid4(), version)
    assert digest != pickup.otp_digest("000001", parcel, student, uuid4())


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome,http_status", [
    ("collected", 200), ("invalid", 400), ("expired", 409), ("locked", 429), ("unavailable", 409),
])
async def test_pickup_proof_and_status_mapping(async_client, monkeypatch, outcome, http_status):
    parcel, student, version = uuid4(), uuid4(), uuid4()
    otp = "123456"
    calls = []

    async def rpc(name, **body):
        calls.append((name, body))
        if name == "read_pickup_otp":
            return {"otp_hash": pickup.otp_digest("000001" if outcome == "invalid" else otp, parcel, student, version),
                    "otp_version": str(version), "recipient_id": str(student)}
        assert body["p_match"] == (outcome != "invalid")
        assert body["p_version"] == str(version)
        return outcome

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    student_headers, _ = await auth(async_client, "student")
    staff, staff_user = await auth(async_client, "hub_staff")
    body = {"parcel_id": str(parcel), "otp": otp}
    path = "/api/v1/verification/verify"
    assert (await async_client.post(path, json=body)).status_code == 401
    assert (await async_client.post(path, headers=student_headers, json=body)).status_code == 403
    assert not calls
    response = await async_client.post(path, headers=staff, json=body)
    assert response.status_code == http_status
    assert otp not in response.text
    assert calls[-1][1]["p_staff"] == staff_user["id"]
    assert all("otp" not in fields and otp not in fields.values() for _, fields in calls)


@pytest.mark.asyncio
async def test_history_scope_filters_and_privacy(async_client, monkeypatch):
    owner, user = await auth(async_client, "student")
    admin, _ = await auth(async_client, "admin")
    row = {
        "id": str(uuid4()), "parcel_id": str(uuid4()),
        "delivery_status": "mock_dispatched", "mock_flag": True,
        "created_at": "2026-11-23T00:00:00Z", "scheduled_for": "2026-11-23T00:00:00Z",
        "sent_at": "2026-11-23T00:00:00Z",
        "recipient_phone": "synthetic-private-phone", "message_body": "synthetic-private-body", "otp_hash": "synthetic-hash",
    }
    scopes = []

    async def rpc(name, **body):
        assert name == "list_pickup_history"
        assert body["p_parcel"] == row["parcel_id"]
        assert body["p_status"] == "mock_dispatched" and body["p_limit"] == 2
        assert body["p_from"].startswith("2026-11-23")
        scopes.append(body["p_student"])
        return [row, {**row, "id": str(uuid4())}]

    monkeypatch.setattr(endpoints, "pickup_rpc", rpc)
    path = "/api/v1/notifications/logs"
    params = {"page_size": 1, "parcel_id": row["parcel_id"], "status": "mock_dispatched",
              "date_from": "2026-11-23T00:00:00Z"}
    assert (await async_client.get(path)).status_code == 401
    for account in (owner, admin):
        response = await async_client.get(path, headers=account, params=params)
        assert response.status_code == 200
        assert "synthetic-" not in response.text
        assert response.json()["next_cursor"] == row["id"]
    assert scopes == [user["student_id"], None]


@pytest.mark.asyncio
async def test_reissue_queues_without_returning_a_code(async_client, monkeypatch):
    staff, _ = await auth(async_client, "hub_staff")
    student, _ = await auth(async_client, "student")
    parcel = uuid4()
    queued = iter((True, False))

    async def rpc(name, **payload):
        assert name == "requeue_pickup_otp" and payload["p_parcel"] == str(parcel)
        return next(queued)

    monkeypatch.setattr(endpoints, "pickup_rpc", rpc)
    path = f"/api/v1/verification/reissue/{parcel}"
    assert (await async_client.post(path, headers=student)).status_code == 403
    assert (await async_client.post(path, headers=staff)).json() == {"status": "queued"}
    assert (await async_client.post(path, headers=staff)).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["due", "timetable_changed", "cancelled", "future", "provider_failure"])
async def test_dispatch_worker_synthetic_transport(monkeypatch, scenario):
    now = datetime.now(timezone.utc)
    version = now - timedelta(hours=2)
    job, parcel, student = uuid4(), uuid4(), uuid4()
    actions = []
    synthetic_codes = []

    class TestProvider:
        async def prepare(self, key, otp):
            assert key == job
            if scenario == "provider_failure":
                raise RuntimeError("synthetic provider failure")
            synthetic_codes.append(otp)

    async def lectures(_):
        if scenario == "timetable_changed":
            local = now.astimezone(CAMPUS_TZ)
            # Force an active lecture without depending on the host clock.
            return [Lecture(day_of_week=local.isoweekday(), subject_name="Test",
                            start_time="00:00:00", end_time="23:59:59")]
        return []

    async def rpc(name, **payload):
        if name == "list_due_pickup_dispatch":
            if payload["p_after"] is not None or scenario == "future":
                return []
            return [{"id": str(job), "student_id": str(student), "ready_at": version.isoformat()}]
        action = payload["p_action"]
        actions.append(action)
        if action == "finish":
            otp = synthetic_codes[0]
            assert otp not in payload.values()
            assert payload["p_digest"] == pickup.otp_digest(otp, parcel, student, pickup.UUID(payload["p_version"]))
        return None if scenario == "cancelled" else str(parcel)

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    monkeypatch.setattr(pickup.db, "get_student_lectures", lectures)
    assert await pickup.dispatch_due_pickups(TestProvider()) == (
        int(scenario == "due"), int(scenario == "provider_failure"),
    )
    assert actions == {
        "due": ["claim", "finish"], "timetable_changed": ["claim", "defer"], "cancelled": ["claim"],
        "future": [], "provider_failure": ["claim", "retry"],
    }[scenario]


@pytest.mark.asyncio
async def test_worker_loses_concurrent_claim_without_issuing(monkeypatch):
    job, parcel, student = uuid4(), uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    claimed = False
    preparations = 0

    class TestProvider:
        async def prepare(self, key, otp):
            nonlocal preparations
            preparations += 1
            await asyncio.sleep(0)

    async def rpc(name, **body):
        nonlocal claimed
        if name == "list_due_pickup_dispatch":
            return [] if body["p_after"] else [
                {"id": str(job), "student_id": str(student), "ready_at": now - timedelta(hours=2)},
            ]
        if body["p_action"] == "claim":
            if claimed:
                return None
            claimed = True
        return str(parcel)

    async def lectures(_):
        return []

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    monkeypatch.setattr(pickup.db, "get_student_lectures", lectures)
    assert sorted(await asyncio.gather(*(pickup.dispatch_due_pickups(TestProvider()) for _ in range(2)))) == [
        (0, 0), (1, 0),
    ]
    assert preparations == 1


@pytest.mark.asyncio
async def test_live_failure_does_not_fall_back(async_client, monkeypatch):
    staff, _ = await auth(async_client, "hub_staff")

    async def rpc(*args, **kwargs):
        raise DatabaseOperationError("private synthetic upstream data")

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    response = await async_client.post("/api/v1/verification/verify", headers=staff,
                                       json={"parcel_id": str(uuid4()), "otp": "000001"})
    assert response.status_code == 502
    assert "private synthetic upstream data" not in response.text


def test_atomic_migration_invariants():
    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261125000005_pickup_dispatch_and_otp.sql"
    sql = " ".join(path.read_text(encoding="utf-8").lower().split())
    assert "n.scheduled_for <= statement_timestamp()" in sql
    assert "job.dispatch_attempts >= p_limit" in sql
    assert "job.dispatch_token is distinct from p_token" in sql
    assert "job.dispatch_until <= current_time_value" in sql
    assert "parcel.updated_at is distinct from p_ready_at" in sql
    assert "job.student_id is distinct from parcel.recipient_id" in sql
    assert "from public.parcels where id = p_parcel for update" in sql
    assert "credential.otp_version is distinct from p_version" in sql
    assert "credential.otp_recipient_id is distinct from parcel.recipient_id" in sql
    assert "credential.expires_at <= current_time_value" in sql
    assert "attempt_count = attempt_count + 1" in sql
    assert "and (otp_locked_until is null or otp_locked_until <= current_time_value)" in sql
    complete = sql.split("create function public.complete_pickup_otp", 1)[1].split("create function", 1)[0]
    assert complete.index("set verified_at") < complete.index("set status = 'collected'") < complete.index("insert into public.parcel_audit_logs")
    assert "exception when" not in complete  # Audit errors must roll back the entire RPC.
    assert "revoke all on function %s from public, anon, authenticated" in sql
    assert "revoke select (recipient_phone, message_body" in sql
    assert sql.endswith("commit;")



@pytest.mark.asyncio
async def test_concurrent_verification_relies_on_atomic_result(async_client, monkeypatch):
    staff, _ = await auth(async_client, "hub_staff")
    parcel, student, version = uuid4(), uuid4(), uuid4()
    otp = "123456"
    readers = 0
    both_read = asyncio.Event()
    consumed = False

    async def rpc(name, **body):
        nonlocal readers, consumed
        if name == "read_pickup_otp":
            readers += 1
            if readers == 2:
                both_read.set()
            await asyncio.wait_for(both_read.wait(), timeout=2)
            return {"otp_hash": pickup.otp_digest(otp, parcel, student, version),
                    "otp_version": str(version), "recipient_id": str(student)}
        assert body["p_version"] == str(version) and body["p_match"] is True
        if consumed:
            return "unavailable"
        consumed = True
        return "collected"

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    results = await asyncio.gather(*(
        async_client.post("/api/v1/verification/verify", headers=staff,
                          json={"parcel_id": str(parcel), "otp": otp})
        for _ in range(2)
    ))
    assert sorted(item.status_code for item in results) == [200, 409]



@pytest.mark.asyncio
async def test_combined_cycle_schedules_before_dispatching(monkeypatch):
    stop = asyncio.Event()
    states = ["pending"]
    provider = pickup.MockWhatsApp()

    async def schedule(*, stop):
        assert not stop.is_set()
        states[0] = "scheduled"
        return 1, 0

    async def dispatch(actual_provider, actual_stop):
        assert actual_provider is provider and actual_stop is stop
        assert states == ["scheduled"]
        return 1, 0

    monkeypatch.setattr(pickup, "schedule_pending_pickups", schedule)
    monkeypatch.setattr(pickup, "dispatch_due_pickups", dispatch)
    assert await pickup.run_pickup_cycle(provider, stop) == (1, 1, 0)


@pytest.mark.asyncio
async def test_slow_finish_reconciles_without_generating_another_code(monkeypatch):
    now = datetime.now(timezone.utc)
    job, parcel, student = uuid4(), uuid4(), uuid4()
    finishes = []
    preparations = []

    class TestProvider:
        async def prepare(self, key, otp):
            preparations.append(key)

    async def rpc(name, **payload):
        if name == "list_due_pickup_dispatch":
            return [] if payload["p_after"] else [
                {"id": str(job), "student_id": str(student), "ready_at": now - timedelta(hours=2)},
            ]
        if payload["p_action"] == "claim":
            return str(parcel)
        assert payload["p_action"] == "finish"
        finishes.append(payload)
        if len(finishes) == 1:
            raise DatabaseOperationError("Synthetic timeout after commit")
        return str(parcel)

    async def lectures(_):
        return []

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    monkeypatch.setattr(pickup.db, "get_student_lectures", lectures)
    monkeypatch.setattr(settings, "NOTIFICATION_MIN_FREE_MINUTES", 3)
    assert await pickup.dispatch_due_pickups(TestProvider()) == (1, 0)
    assert finishes[0] == finishes[1]
    assert datetime.fromisoformat(finishes[0]["p_due"]) >= now + timedelta(minutes=3)
    assert preparations == [job]


def test_legacy_credentials_and_mock_receipts_are_protected_in_migration():
    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261125000005_pickup_dispatch_and_otp.sql"
    sql = " ".join(path.read_text(encoding="utf-8").lower().split())
    assert "v.otp_version = p_version and v.otp_hash = p_digest" in sql
    assert "job.delivery_status = 'mock_dispatched' and job.mock_flag" in sql
    assert "v.otp_version is null) then update public.notifications" in sql
    assert "and verifications.otp_version is not null and verifications.is_invalidated" in sql
    assert "parcel.id, p_digest, '', current_time_value" in sql
    assert "if p_due <= current_time_value then update public.notifications" in sql
