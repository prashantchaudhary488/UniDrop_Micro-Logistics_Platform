"""Phase 6A–C endpoint boundaries and transactional contract."""

import asyncio
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.v1.endpoints import hostel
from app.db.supabase import DatabaseOperationError


async def auth(client, role):
    response = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    data = response.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]


@pytest.mark.asyncio
async def test_student_identity_duplicate_and_cancellation(async_client, monkeypatch):
    student, user = await auth(async_client, "student")
    staff, _ = await auth(async_client, "hub_staff")
    parcel = str(uuid4())
    route = f"/api/v1/hostel/requests/{parcel}"
    calls = []

    async def rpc(name, **payload):
        assert payload["p_student"] == user["student_id"]
        calls.append((name, payload))
        if payload["p_parcel"] != parcel:
            return "not_found"
        if name == "hostel_request_state":
            return {"hostel_name": "Synthetic", "room_number": "A1", "delivery_point": "Hall",
                    "status": "none", "can_request": True, "can_cancel": False}
        return "conflict" if len(calls) == 6 else "ok"

    monkeypatch.setattr(hostel, "hostel_rpc", rpc)
    assert (await async_client.get(route)).status_code == 401
    assert (await async_client.put(route, headers=staff)).status_code == 403
    assert (await async_client.get(route, headers=student)).json()["can_request"]
    foreign = f"/api/v1/hostel/requests/{uuid4()}"
    assert (await async_client.put(foreign, headers=student)).status_code == 404
    assert (await async_client.put(route, headers=student)).status_code == 200
    assert (await async_client.put(route, headers=student)).status_code == 200
    assert (await async_client.delete(route, headers=student)).status_code == 200
    assert calls[-1][1]["p_cancel"] is True
    assert (await async_client.put(route, headers=student)).status_code == 409


@pytest.mark.asyncio
async def test_staff_group_preview_runner_and_conflict(async_client, monkeypatch):
    staff, user = await auth(async_client, "hub_staff")
    student, _ = await auth(async_client, "student")
    block, runner = str(uuid4()), str(uuid4())
    other = str(uuid4())
    pending = []
    for i, hostel_id in enumerate((block, other, block, block)):
        pending.append({"parcel_id": str(uuid4()), "tracking_number": str(i), "recipient": "Synthetic",
                        "hostel_id": hostel_id, "hostel_name": "A" if hostel_id == block else "B", "room_number": "1"})
    monkeypatch.setattr(hostel.settings, "HOSTEL_BATCH_CAPACITY", 2)

    async def rpc(name, **payload):
        assert payload["p_staff"] == user["id"]
        if name == "hostel_batch_overview":
            return {"pending": pending, "batches": [], "runners": [{"id": runner, "name": "Synthetic"}]}
        return "ok" if payload["p_runner"] == runner else "conflict"

    monkeypatch.setattr(hostel, "hostel_rpc", rpc)
    base = "/api/v1/hostel"
    assert (await async_client.get(f"{base}/batches", headers=student)).status_code == 403
    view = (await async_client.get(f"{base}/batches", headers=staff)).json()
    assert [[p["tracking_number"] for p in group] for group in view["groups"][0]["suggested_batches"]] == [["0", "2"], ["3"]]
    body = {"batch_id": str(uuid4()), "hostel_block_id": block, "parcel_ids": [pending[0]["parcel_id"]],
            "runner_id": runner}
    assert (await async_client.post(f"{base}/batch", headers=student, json=body)).status_code == 403
    assert (await async_client.post(f"{base}/batch", headers=staff, json=body)).status_code == 201
    assert (await async_client.post(f"{base}/batch", headers=staff,
                                    json={**body, "parcel_ids": body["parcel_ids"] * 2})).status_code == 422
    assignment = f"{base}/batches/{body['batch_id']}/runner"
    assert (await async_client.patch(assignment, headers=student, json={"runner_id": runner})).status_code == 403
    assert (await async_client.patch(assignment, headers=staff, json={"runner_id": str(uuid4())})).status_code == 409
    assert (await async_client.patch(assignment, headers=staff, json={"runner_id": runner})).status_code == 200


@pytest.mark.asyncio
async def test_conflicting_batch_results_and_live_failure_are_safe(async_client, monkeypatch):
    staff, _ = await auth(async_client, "admin")
    chosen = str(uuid4())
    started = 0
    both = asyncio.Event()

    async def request(method, url, **kwargs):
        nonlocal started
        assert url.endswith("/create_prepared_hostel_batch")
        assert kwargs["json"]["p_parcels"] == [chosen]
        started += 1
        turn = started
        if turn == 2:
            both.set()
        await asyncio.wait_for(both.wait(), timeout=2)
        return "ok" if turn == 1 else "conflict"

    monkeypatch.setattr(hostel.db, "_scheduling_request", request)
    route = "/api/v1/hostel/batch"
    result = await asyncio.gather(*(async_client.post(route, headers=staff, json={
        "batch_id": str(uuid4()), "hostel_block_id": str(uuid4()), "parcel_ids": [chosen],
    }) for _ in range(2)))
    assert sorted(row.status_code for row in result) == [201, 409]

    async def failure(*args, **kwargs):
        raise DatabaseOperationError("synthetic private data")

    monkeypatch.setattr(hostel.db, "_scheduling_request", failure)
    response = await async_client.get("/api/v1/hostel/batches", headers=staff)
    assert response.status_code == 502 and "private data" not in response.text


def test_migration_keeps_batch_atomic_and_hub_collection_compatible():
    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261126000001_hostel_requests_and_batches.sql"
    sql = " ".join(path.read_text(encoding="utf-8").lower().split())
    assert sql.startswith("begin;") and sql.endswith("commit;")
    assert "hostel_batch_items_one_batch_per_parcel on public.hostel_batch_items(parcel_id)" in sql
    batch = sql.split("create function public.create_prepared_hostel_batch", 1)[1].split("create function", 1)[0]
    assert batch.index("order by id for update") < batch.index("insert into public.hostel_batches")
    assert batch.index("insert into public.hostel_batch_items") < batch.index("insert into public.parcel_audit_logs")
    assert "exception when" not in batch and "update public.parcels" not in batch
    assert "after update of status, recipient_id on public.parcels" in sql
    assert "new.status not in ('ready_for_pickup','hostel_dispatch')" in sql
    assert "role = 'hostel_runner' for share" in sql
