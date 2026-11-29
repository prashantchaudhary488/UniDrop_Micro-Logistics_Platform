import asyncio
from uuid import uuid4

import pytest

from app.db.supabase import DatabaseOperationError, db
from tests.test_expected_parcels import auth
from tests.test_parcel_registration import _valid_payload

ROOT = "/api/v1/payments"


@pytest.mark.asyncio
async def test_pending_request_duplicate_and_no_custody(async_client, monkeypatch):
    staff, actor = await auth(async_client, "hub_staff")
    _, student = await auth(async_client, "student")
    body = {"tracking_number": "ud -cod1", "courier": "Synthetic",
            "student_id": student["student_id"], "amount": "20.50"}
    count = len(db._mock_data.get("parcels", []))
    outcomes = iter([{"id": str(uuid4()), "status": "pending"}, {"error": "conflict"}])

    async def backend(method, url, *, json):
        assert url.endswith("/cod_payment")
        assert json["p_actor"] == actor["id"]
        assert json["p_action"] == "request"
        assert json["p_fields"]["tracking_number"] == "UD-COD1"
        assert json["p_fields"]["amount"] == "20.50"
        return next(outcomes)

    monkeypatch.setattr(db, "_scheduling_request", backend)
    for status in (201, 409):
        response = await async_client.post(ROOT + "/staff", headers=staff, json=body)
        assert response.status_code == status
    assert len(db._mock_data.get("parcels", [])) == count
    for amount in ("0", "-1", "1.001", "NaN"):
        response = await async_client.post(ROOT + "/staff", headers=staff, json={**body, "amount": amount})
        assert response.status_code == 422


@pytest.mark.asyncio
async def test_role_and_student_isolation(async_client, monkeypatch):
    student, actor = await auth(async_client, "student")
    staff, _ = await auth(async_client, "hub_staff")
    item = str(uuid4())
    row = {"id": item, "student_id": actor["student_id"], "reference": "PRIVATE_REF", "confirmed_by": str(uuid4())}
    responses = iter([[row], [{**row, "student_id": str(uuid4())}]])

    async def backend(method, url, *, json):
        assert json["p_actor"] == actor["id"] and json["p_action"] == "list"
        return next(responses)

    monkeypatch.setattr(db, "_scheduling_request", backend)
    assert (await async_client.get(ROOT + "/my")).status_code == 401
    assert (await async_client.get(ROOT + "/my", headers=staff)).status_code == 403
    assert (await async_client.post(ROOT + "/staff/" + item, headers=student,
                                    json={"action": "confirm", "confirmed": True})).status_code == 403
    result = await async_client.get(ROOT + "/my", headers=student)
    assert result.status_code == 200
    assert result.json()["items"] == [{"id": item}]
    assert (await async_client.get(ROOT + "/my", headers=student)).status_code == 502


@pytest.mark.asyncio
async def test_courier_confirmation_receipt_and_failure_contract(async_client, monkeypatch):
    staff, actor = await auth(async_client, "hub_staff")
    item = str(uuid4())
    expected_id = str(uuid4())
    path = ROOT + "/staff/" + item
    outcomes = iter(("confirmed", "received", "conflict", "failed", "cancelled", "failure"))

    async def backend(method, url, *, json):
        assert json["p_actor"] == actor["id"] and json["p_id"] == item
        outcome = next(outcomes)
        if outcome == "failure":
            raise DatabaseOperationError("synthetic rollback")
        if outcome == "conflict":
            return {"error": "conflict"}
        return {"id": item, "status": outcome, "expected_id": expected_id}

    monkeypatch.setattr(db, "_scheduling_request", backend)
    for action in ("confirm", "receive"):
        assert (await async_client.post(path, headers=staff, json={"action": action})).status_code == 422
    assert (await async_client.post(path, headers=staff, json={"action": "confirm", "confirmed": True})).status_code == 200
    receipts = await asyncio.gather(*[
        async_client.post(path, headers=staff, json={"action": "receive", "confirmed": True}) for _ in range(2)
    ])
    assert sorted(response.status_code for response in receipts) == [200, 409]
    assert next(response for response in receipts if response.status_code == 200).json()["expected_id"] == expected_id
    for action in ("fail", "cancel"):
        assert (await async_client.post(path, headers=staff, json={"action": action, "reason": "Synthetic"})).status_code == 200
    result = await async_client.post(path, headers=staff, json={"action": "receive", "confirmed": True})
    assert result.status_code == 502 and "synthetic rollback" not in result.text


@pytest.mark.asyncio
async def test_prepaid_receipt_and_payment_gate(async_client):
    staff, _ = await auth(async_client, "hub_staff")
    path = "/api/v1/parcels/register"
    payload = _valid_payload("UD-COD-PREPAID")
    for payment_type in ("unknown", "cod"):
        assert (await async_client.post(path, headers=staff,
                                        json={**payload, "payment_type": payment_type})).status_code == 409
    response = await async_client.post(path, headers=staff, json={**payload, "payment_type": "prepaid"})
    assert response.status_code == 201


@pytest.mark.asyncio
async def test_manual_recipient_lookup_is_exact_and_staff_only(async_client, monkeypatch):
    staff, _ = await auth(async_client, "hub_staff")
    student, _ = await auth(async_client, "student")
    identifier = str(uuid4())

    async def backend(method, url, *, params):
        assert method == "GET" and url.endswith("/students")
        assert params == {"select": "id,full_name,roll_number", "roll_number": "eq.UD-001", "limit": 2}
        return [{"id": identifier, "full_name": "Synthetic recipient", "roll_number": "UD-001"}]

    monkeypatch.setattr(db, "_scheduling_request", backend)
    path = ROOT + "/staff/recipient"
    assert (await async_client.get(path, params={"roll": "UD-001"}, headers=student)).status_code == 403
    assert (await async_client.get(path, params={"roll": "UD.001"}, headers=staff)).status_code == 422
    result = await async_client.get(path, params={"roll": "UD-001"}, headers=staff)
    assert result.json() == {"student_id": identifier, "full_name": "Synthetic recipient", "roll_number": "UD-001"}
