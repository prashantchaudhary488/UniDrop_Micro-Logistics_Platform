from uuid import uuid4

import httpx
import pytest

from app.api.v1.endpoints import expected_parcels
from app.core.config import settings
from app.db.supabase import db
from tests.test_parcel_registration import _valid_payload


BASE = "/api/v1/expected-parcels"
FIELDS = {"shopping_platform": "Synthetic", "tracking_number": " ab-123 ",
          "expected_delivery_date": "2099-01-01", "payment_type": "unknown"}
NOW = "2026-11-27T00:00:00Z"


async def auth(client, role):
    result = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert result.status_code == 200
    payload = result.json()
    return {"Authorization": "Bearer " + payload["access_token"]}, payload["user"]


def row(student, **extra):
    return {**FIELDS, "id": str(uuid4()), "student_id": student, "status": "expected",
            "matched_parcel_id": None, "matched_at": None, "cancelled_at": None,
            "created_at": NOW, "updated_at": NOW, **extra}


@pytest.mark.asyncio
async def test_creation_is_own_and_separate_from_custody(async_client, monkeypatch):
    headers, user = await auth(async_client, "student")
    item = row(user["student_id"])
    parcel_count = len(db._mock_data.get("parcels", []))

    async def rpc(method, url, **kwargs):
        assert method == "POST" and url.endswith("/mutate_expected_parcel")
        assert kwargs["json"]["p_actor"] == user["id"]
        assert "student_id" not in kwargs["json"]["p_fields"]
        return item

    monkeypatch.setattr(db, "_scheduling_request", rpc)
    response = await async_client.post(BASE + "/my", json=FIELDS, headers=headers)
    assert response.status_code == 201
    assert response.json()["status"] == "expected"
    assert len(db._mock_data.get("parcels", [])) == parcel_count
    assert (await async_client.post(BASE + "/my", headers=headers,
                                    json={**FIELDS, "student_id": str(uuid4())})).status_code == 422


@pytest.mark.asyncio
async def test_ownership_and_role_gates(async_client, monkeypatch):
    student, user = await auth(async_client, "student")
    staff, _ = await auth(async_client, "hub_staff")
    from app.api.deps import get_current_user
    from app.main import app
    from app.models.user import UserProfile
    runner = UserProfile.model_validate({**user, "role": "hostel_runner"})
    with monkeypatch.context() as overrides:
        overrides.setitem(app.dependency_overrides, get_current_user, lambda: runner)
        for path in ("/my", "/staff"):
            assert (await async_client.get(BASE + path)).status_code == 403
    item = row(user["student_id"], recipient_name="Synthetic")
    foreign = str(uuid4())

    async def query(method, url, *, params):
        assert params["student_id"] == "eq." + user["student_id"]
        return [] if params.get("id") == "eq." + foreign else [item]

    monkeypatch.setattr(db, "_scheduling_request", query)
    assert (await async_client.get(BASE + "/my")).status_code == 401
    for headers in (staff,):
        assert (await async_client.get(BASE + "/my", headers=headers)).status_code == 403
    for headers in (student,):
        assert (await async_client.get(BASE + "/staff", headers=headers)).status_code == 403
    assert (await async_client.get(BASE + "/my/" + foreign, headers=student)).status_code == 404
    result = (await async_client.get(BASE + "/my", headers=student)).json()
    assert result["items"][0]["recipient_name"] is None
    assert result["has_more"] is False


@pytest.mark.parametrize("patch", [
    {"tracking_number": "A/B"}, {"tracking_number": "a b"},
    {"payment_type": "cod"}, {"payment_type": "cod", "expected_cod_amount": "1.001"},
    {"payment_type": "cod", "expected_cod_amount": "-1"},
    {"payment_type": "prepaid", "expected_cod_amount": "1"},
    {"payment_type": "unknown", "expected_cod_amount": "1"},
])
def test_bad_declarations(patch):
    with pytest.raises(ValueError):
        expected_parcels.Declaration.model_validate({**FIELDS, **patch})


@pytest.mark.asyncio
async def test_duplicate_and_mutation_restrictions(async_client, monkeypatch):
    headers, user = await auth(async_client, "student")
    item = row(user["student_id"])
    responses = iter([{"error": "duplicate"}, item, {**item, "status": "cancelled", "cancelled_at": NOW},
                      {"error": "ineligible"}, {"error": "missing"}])

    async def rpc(*args, **kwargs):
        assert kwargs["json"]["p_actor"] == user["id"]
        return next(responses)

    monkeypatch.setattr(db, "_scheduling_request", rpc)
    path = BASE + "/my/" + item["id"]
    assert (await async_client.post(BASE + "/my", headers=headers, json=FIELDS)).status_code == 409
    assert (await async_client.put(path, headers=headers, json=FIELDS)).status_code == 200
    assert (await async_client.post(path + "/cancel", headers=headers)).json()["status"] == "cancelled"
    assert (await async_client.put(path, headers=headers, json=FIELDS)).status_code == 409
    assert (await async_client.post(path + "/cancel", headers=headers)).status_code == 404


@pytest.mark.asyncio
async def test_match_candidates_use_normalized_tracking_and_recipient(async_client, monkeypatch):
    owner = str(uuid4())
    headers, _ = await auth(async_client, "admin")

    async def query(method, url, *, params):
        assert params["normalized_tracking_number"] == "eq.AB-123"
        assert params["student_id"] == "eq." + owner
        assert params["status"] == "eq.expected"
        return [row(owner, recipient_name="Synthetic recipient")]

    monkeypatch.setattr(db, "_scheduling_request", query)
    response = await async_client.get(BASE + "/staff/matches", headers=headers,
                                      params={"tracking": "ab -123", "recipient": owner})
    assert response.status_code == 200
    assert response.json()["items"][0]["recipient_name"] == "Synthetic recipient"


@pytest.mark.asyncio
@pytest.mark.parametrize(("message", "status"), [
    (None, 201), ("EXPECTED_MATCH_CONFLICT", 409), ("DUPLICATE_TRACKING_NUMBER", 409),
    ("AUDIT_WRITE_FAILED", 502),
])
async def test_optional_atomic_registration_rpc(async_client, monkeypatch, message, status):
    headers, actor = await auth(async_client, "hub_staff")
    item = str(uuid4())
    payload = _valid_payload("ab-123", expected_parcel_id=item)
    monkeypatch.setattr(settings, "AUTH_MODE", "live")
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    from app.api.deps import require_hub_staff
    from app.main import app
    from app.models.user import UserProfile
    app.dependency_overrides[require_hub_staff] = lambda: UserProfile.model_validate(actor)

    requests = []
    class MockHTTP:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, *, json, headers):
            requests.append(url)
            assert url.endswith("/register_expected_parcel_with_audit")
            assert json["p_expected_id"] == item
            assert json["p_recipient_id"] == payload["student_id"]
            if message:
                return httpx.Response(400, json={"message": message})
            parcel = str(uuid4())
            return httpx.Response(200, json={"id": parcel, "parcel_id": parcel, "tracking_number": "AB-123",
                "status": "verified", "recipient_id": payload["student_id"], "registered_by": actor["id"],
                "hostel_block_id": None, "received_at": NOW})

    from app.db import supabase
    monkeypatch.setattr(supabase.httpx, "AsyncClient", MockHTTP)
    try:
        response = await async_client.post("/api/v1/parcels/register", headers=headers, json=payload)
        assert response.status_code == status, response.json()
        assert len(requests) == 1
    finally:
        del app.dependency_overrides[require_hub_staff]
