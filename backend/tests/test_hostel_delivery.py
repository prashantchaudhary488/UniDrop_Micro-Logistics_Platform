"""Offline Phase 6 dispatch and handover tests."""

from pathlib import Path
from uuid import uuid4

import pytest

from app.api.deps import get_current_user
from app.api.v1.endpoints import hostel
from app.main import app
from app.models.user import UserProfile, UserRole


@pytest.mark.asyncio
async def test_dispatch_and_runner_scoping(async_client, monkeypatch):
    parcel = uuid4()
    batch = uuid4()
    actor = UserProfile(id=str(uuid4()), email="synthetic@example.com", full_name="Synthetic", role=UserRole.HOSTEL_RUNNER)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: actor)
    calls = []

    async def rpc(name, **payload):
        calls.append((name, payload))
        if name == "hostel_delivery_overview":
            assert payload["p_actor"] == actor.id
            return []
        if name == "hostel_dispatch_batch":
            assert payload["p_staff"] == actor.id
            return "ok"
        assert payload["p_parcel"] == str(parcel)
        return "not_found"

    monkeypatch.setattr(hostel, "hostel_rpc", rpc)
    assert (await async_client.get("/api/v1/hostel/operations")).json() == []
    path = f"/api/v1/hostel/batches/{batch}/dispatch"
    assert (await async_client.post(path)).status_code == 403
    assert (await async_client.post(f"/api/v1/hostel/deliveries/{parcel}/exception")).status_code == 404
    actor.role = UserRole.HUB_STAFF
    assert (await async_client.post(path)).status_code == 200
    assert (await async_client.post(f"/api/v1/hostel/deliveries/{parcel}/exception")).status_code == 403


@pytest.mark.asyncio
async def test_otp_is_owner_issued_runner_redeemed_and_purpose_bound(async_client, monkeypatch):
    from app.services.pickup import otp_digest
    student, parcel = uuid4(), uuid4()
    actor = UserProfile(id=str(uuid4()), student_id=str(student), email="synthetic@example.com",
                        full_name="Synthetic", role=UserRole.STUDENT)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: actor)
    issued = None
    expected_match = False

    async def rpc(name, **payload):
        nonlocal issued
        if name == "hostel_issue_otp":
            if payload["p_parcel"] != str(parcel):
                return "not_found"
            assert payload["p_student"] == str(student)
            issued = payload
            return "ok"
        if name == "hostel_read_otp":
            assert payload["p_runner"] == actor.id
            return {"digest": issued["p_hash"], "student": str(student), "version": issued["p_version"]}
        assert payload["p_match"] is expected_match
        assert "otp" not in payload
        return "ok" if expected_match else "invalid"

    monkeypatch.setattr(hostel, "hostel_rpc", rpc)
    base = f"/api/v1/hostel/deliveries/{parcel}"
    assert (await async_client.post(f"/api/v1/hostel/deliveries/{uuid4()}/credential")).status_code == 404
    response = await async_client.post(base + "/credential")
    otp = response.json()["otp"]
    assert response.headers["cache-control"] == "no-store"
    assert issued["p_hash"] != otp_digest(otp, parcel, student, issued["p_version"])
    assert (await async_client.post(base + "/handover", json={"otp": otp})).status_code == 403
    actor.role = UserRole.HOSTEL_RUNNER
    assert (await async_client.post(base + "/credential")).status_code == 403
    wrong = "000000" if otp != "000000" else "000001"
    assert (await async_client.post(base + "/handover", json={"otp": wrong})).status_code == 400
    expected_match = True
    assert (await async_client.post(base + "/handover", json={"otp": otp})).status_code == 200


def test_sql_serializes_pickup_dispatch_and_handover():
    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261126000002_hostel_dispatch_and_delivery.sql"
    sql = " ".join(path.read_text().lower().split())
    dispatch = sql.split("create function public.hostel_dispatch_batch", 1)[1].split("create function", 1)[0]
    assert dispatch.index("order by p.id for update of p") < dispatch.index("from public.hostel_batches where id=p_batch for update")
    finish = sql.split("create function public.hostel_finish_task", 1)[1].split("create function", 1)[0]
    assert finish.index("from public.parcels where id=p_parcel for update") < finish.index("for update of b0")
    assert "b.assigned_runner_id is distinct from p_actor" in finish
    assert "otp_version is distinct from p_version" in finish
    assert "attempt_count=attempt_count+1" in finish
    assert "insert into public.parcel_audit_logs" in finish and "exception when" not in finish
    assert "update public.parcels set status='delivered'" in finish



def test_hostel_code_route_uses_sensitive_request_log_redaction():
    from app.core.exceptions import _verification_path

    assert _verification_path("/api/v1/hostel/deliveries/synthetic/handover?otp=synthetic")
    assert not _verification_path("/api/v1/admin/analytics")
