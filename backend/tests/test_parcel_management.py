"""
Integration tests for Phase 4A + 4B — Parcel Management APIs & Status Lifecycle.

Covers:
  - Student-owned parcel access (/my and /{parcel_id}) & cross-student IDOR rejection.
  - Staff/Admin parcel listing, search, filters, deterministic sorting, pagination.
  - Privacy-safe field projection (no raw_ocr_text, otp_hash, qr_token_hash).
  - Missing parcel (404) & invalid UUID (422).
  - Valid, invalid, backward, and reserved workflow status transitions.
  - Unauthorized status update rejection (401/403).
  - Concurrent status update conflict handling (409).
  - Audit log creation and atomic rollback on audit failure.
  - Live-mode RPC request via mocked HTTP transport and DB failure without mock fallback.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_user, require_hub_staff
from app.core.config import settings
from app.db.supabase import DatabaseOperationError, db
from app.main import app
from app.models.user import UserProfile, UserRole


STUDENT_1_ID = "a5d5e630-5078-546c-bf41-10ff59322250"  # Aarav Sharma (demo student)
STUDENT_2_ID = "b6e6f741-6189-657d-cf52-21006a433361"  # Different student


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def isolate_mock_store():
    """Preserve and restore mock parcels and audit logs around each test."""
    orig_parcels = copy.deepcopy(db._mock_data.get("parcels", []))
    orig_audits = copy.deepcopy(db._mock_data.get("parcel_audit_logs", []))
    db._mock_data["parcels"] = []
    db._mock_data["parcel_audit_logs"] = []
    try:
        yield
    finally:
        db._mock_data["parcels"] = orig_parcels
        db._mock_data["parcel_audit_logs"] = orig_audits


async def _get_role_token(client: AsyncClient, role: str) -> str:
    res = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert res.status_code == 200
    return res.json()["access_token"]


def _seed_parcel(
    *,
    parcel_id: str | None = None,
    tracking_number: str = "UD-P4-001",
    courier_partner: str = "Delhivery",
    recipient_id: str = STUDENT_1_ID,
    status: str = "verified",
    received_at: str = "2026-11-25T10:00:00+00:00",
) -> dict:
    pid = parcel_id or str(uuid.uuid4())
    record = {
        "id": pid,
        "tracking_number": tracking_number,
        "courier_partner": courier_partner,
        "recipient_id": recipient_id,
        "recipient_name_raw": "Sensitive Raw Name",
        "recipient_phone_raw": "9876543210",
        "raw_ocr_text": "SENSITIVE RAW OCR TEXT",
        "otp_hash": "secret-otp-hash",
        "qr_token_hash": "secret-qr-hash",
        "ocr_confidence": 0.94,
        "status": status,
        "shelf_location": "A-12",
        "hostel_block_id": None,
        "intake_by": "00000000-0000-0000-0000-000000000002",
        "received_at": received_at,
        "updated_at": received_at,
    }
    db._mock_data.setdefault("parcels", []).append(record)
    return record


@pytest.mark.asyncio
async def test_student_my_parcels_and_privacy_projection():
    """Student /my returns only their own parcels, without shadowing by /{parcel_id} or leaking sensitive fields."""
    own = _seed_parcel(tracking_number="UD-OWN-001", recipient_id=STUDENT_1_ID)
    _seed_parcel(tracking_number="UD-OTHER-001", recipient_id=STUDENT_2_ID)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "student")
        res = await client.get("/api/v1/parcels/my", headers={"Authorization": f"Bearer {token}"})

    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 1
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["id"] == own["id"]
    assert item["tracking_number"] == "UD-OWN-001"
    for forbidden in ("raw_ocr_text", "otp_hash", "qr_token_hash", "recipient_phone_raw", "recipient_name_raw"):
        assert forbidden not in item


@pytest.mark.asyncio
async def test_cross_student_idor_rejected_and_own_detail_allowed():
    """Students can view their own parcel details but get 403 for another student's parcel."""
    own = _seed_parcel(tracking_number="UD-OWN-DET", recipient_id=STUDENT_1_ID)
    other = _seed_parcel(tracking_number="UD-OTH-DET", recipient_id=STUDENT_2_ID)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "student")
        own_res = await client.get(f"/api/v1/parcels/{own['id']}", headers={"Authorization": f"Bearer {token}"})
        other_res = await client.get(f"/api/v1/parcels/{other['id']}", headers={"Authorization": f"Bearer {token}"})

    assert own_res.status_code == 200
    assert own_res.json()["id"] == own["id"]
    assert other_res.status_code == 403


@pytest.mark.asyncio
async def test_staff_and_admin_listing_search_filters_and_pagination():
    """Staff and admin can list parcels with search, status/courier/date filters, sorting, and pagination."""
    _seed_parcel(tracking_number="UD-FLT-001", courier_partner="Delhivery", status="verified", received_at="2026-11-23T09:00:00+00:00")
    _seed_parcel(tracking_number="UD-FLT-002", courier_partner="Blue Dart", status="notified", received_at="2026-11-24T10:00:00+00:00")
    _seed_parcel(tracking_number="UD-FLT-003", courier_partner="Delhivery", status="notified", received_at="2026-11-25T11:00:00+00:00")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        unauth = await client.get("/api/v1/parcels")
        assert unauth.status_code == 401

        student_tok = await _get_role_token(client, "student")
        stud_res = await client.get("/api/v1/parcels", headers={"Authorization": f"Bearer {student_tok}"})
        assert stud_res.status_code == 403

        staff_tok = await _get_role_token(client, "hub_staff")
        filtered = await client.get(
            "/api/v1/parcels",
            headers={"Authorization": f"Bearer {staff_tok}"},
            params={"courier": "Delhivery", "status": "notified", "search": "FLT-003", "date_from": "2026-11-25"},
        )
        assert filtered.status_code == 200
        assert filtered.json()["total"] == 1
        assert filtered.json()["items"][0]["tracking_number"] == "UD-FLT-003"

        admin_tok = await _get_role_token(client, "admin")
        paged = await client.get(
            "/api/v1/parcels",
            headers={"Authorization": f"Bearer {admin_tok}"},
            params={"page": 1, "page_size": 2, "sort_by": "received_at", "sort_order": "desc"},
        )
        assert paged.status_code == 200
        p_data = paged.json()
        assert p_data["total"] == 3
        assert p_data["total_pages"] == 2
        assert [i["tracking_number"] for i in p_data["items"]] == ["UD-FLT-003", "UD-FLT-002"]


@pytest.mark.asyncio
async def test_missing_parcel_and_invalid_uuid():
    """Missing parcel returns 404 and invalid UUID returns 422."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        headers = {"Authorization": f"Bearer {token}"}

        missing = await client.get(f"/api/v1/parcels/{uuid.uuid4()}", headers=headers)
        invalid = await client.get("/api/v1/parcels/not-a-uuid", headers=headers)
        missing_patch = await client.patch(
            f"/api/v1/parcels/{uuid.uuid4()}/status",
            headers=headers,
            json={"new_status": "ready_for_pickup", "reason": "Place on shelf"},
        )

    assert missing.status_code == 404
    assert invalid.status_code == 422
    assert missing_patch.status_code == 404


@pytest.mark.asyncio
async def test_valid_invalid_unauthorized_and_reserved_status_transitions():
    """Enforce allowed transitions, reject backward/reserved workflow transitions, and verify audit logs."""
    p = _seed_parcel(tracking_number="UD-LIFE-001", status="verified")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Unauthenticated & student rejected
        assert (await client.patch(
            f"/api/v1/parcels/{p['id']}/status",
            json={"new_status": "ready_for_pickup", "reason": "Place on shelf"},
        )).status_code == 401

        stud_tok = await _get_role_token(client, "student")
        assert (await client.patch(
            f"/api/v1/parcels/{p['id']}/status",
            headers={"Authorization": f"Bearer {stud_tok}"},
            json={"new_status": "ready_for_pickup", "reason": "Place on shelf"},
        )).status_code == 403

        staff_tok = await _get_role_token(client, "hub_staff")
        headers = {"Authorization": f"Bearer {staff_tok}"}

        # Reserved Phase 5/6 statuses must be blocked (409)
        for reserved in ("notified", "hostel_dispatch", "collected", "delivered"):
            res = await client.patch(
                f"/api/v1/parcels/{p['id']}/status",
                headers=headers,
                json={"new_status": reserved, "reason": "Attempt manual bypass"},
            )
            assert res.status_code == 409

        # Valid forward transition: verified -> ready_for_pickup
        ok_res = await client.patch(
            f"/api/v1/parcels/{p['id']}/status",
            headers=headers,
            json={"new_status": "ready_for_pickup", "reason": "Placed on counter shelf B2", "shelf_location": "B2"},
        )
        assert ok_res.status_code == 200
        ok_data = ok_res.json()
        assert ok_data["previous_status"] == "verified"
        assert ok_data["new_status"] == "ready_for_pickup"
        assert ok_data["changed_by"] == "00000000-0000-0000-0000-000000000002"

        # Backward transition: ready_for_pickup -> verified must fail (409)
        back_res = await client.patch(
            f"/api/v1/parcels/{p['id']}/status",
            headers=headers,
            json={"new_status": "verified", "reason": "Revert status"},
        )
        assert back_res.status_code == 409

    audits = [a for a in db._mock_data.get("parcel_audit_logs", []) if a["parcel_id"] == p["id"]]
    assert len(audits) == 1
    assert audits[0]["previous_status"] == "verified"
    assert audits[0]["new_status"] == "ready_for_pickup"
    assert audits[0]["change_reason"] == "Placed on counter shelf B2"


@pytest.mark.asyncio
async def test_concurrent_status_update_conflict():
    """Concurrent status updates with expected_status allow only one winner and return 409 for the loser."""
    p = _seed_parcel(tracking_number="UD-CONC-ST-001", status="verified")

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        staff_tok = await _get_role_token(client, "hub_staff")
        headers = {"Authorization": f"Bearer {staff_tok}"}
        payload = {
            "new_status": "ready_for_pickup",
            "expected_status": "verified",
            "reason": "Concurrent shelf assignment",
        }
        r1, r2 = await asyncio.gather(
            client.patch(f"/api/v1/parcels/{p['id']}/status", headers=headers, json=payload),
            client.patch(f"/api/v1/parcels/{p['id']}/status", headers=headers, json=payload),
        )

    assert sorted([r1.status_code, r2.status_code]) == [200, 409]


@pytest.mark.asyncio
async def test_status_update_atomic_rollback_on_audit_failure(monkeypatch):
    """If audit log write fails, parcel status must roll back atomically and return 502."""
    p = _seed_parcel(tracking_number="UD-ROLL-ST-001", status="verified")

    def _fail_audit(*args, **kwargs):
        raise RuntimeError("Simulated audit write failure")

    monkeypatch.setattr(db, "_append_mock_audit_log", _fail_audit)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        staff_tok = await _get_role_token(client, "hub_staff")
        res = await client.patch(
            f"/api/v1/parcels/{p['id']}/status",
            headers={"Authorization": f"Bearer {staff_tok}"},
            json={"new_status": "ready_for_pickup", "reason": "Should roll back"},
        )

    assert res.status_code == 502
    stored = next(row for row in db._mock_data["parcels"] if row["id"] == p["id"])
    assert stored["status"] == "verified"


@pytest.mark.asyncio
async def test_live_mode_status_rpc_and_db_failure_no_mock_fallback(monkeypatch):
    """Live mode sends a single RPC POST to update_parcel_status_with_audit and never falls back to mock."""
    parcel_id = str(uuid.uuid4())
    recorded = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append((request.method, str(request.url), json.loads(request.content.decode("utf-8"))))
        return httpx.Response(
            200,
            json={
                "id": parcel_id,
                "parcel_id": parcel_id,
                "tracking_number": "UD-LIVE-ST-001",
                "previous_status": "verified",
                "status": "ready_for_pickup",
                "changed_by": "00000000-0000-0000-0000-000000000002",
                "change_reason": "Shelf B1 ready",
                "updated_at": "2026-11-25T10:30:00+00:00",
            },
        )

    orig_async_client = httpx.AsyncClient
    mock_transport = httpx.MockTransport(handler)
    monkeypatch.setattr(
        "app.db.supabase.httpx.AsyncClient",
        lambda *a, **kw: orig_async_client(transport=mock_transport),
    )
    monkeypatch.setattr(type(settings), "mock_auth_enabled", property(lambda self: False))
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_test_key")

    staff_user = UserProfile(
        id="00000000-0000-0000-0000-000000000002",
        email="hubstaff@example.com",
        full_name="Hub Operator",
        role=UserRole.HUB_STAFF,
    )
    app.dependency_overrides[require_hub_staff] = lambda: staff_user
    try:
        transport = ASGITransport(app=app)
        async with orig_async_client(transport=transport, base_url="http://testserver") as client:
            res = await client.patch(
                f"/api/v1/parcels/{parcel_id}/status",
                json={"new_status": "ready_for_pickup", "reason": "Shelf B1 ready", "expected_status": "verified"},
            )
            assert res.status_code == 200
            assert res.json()["new_status"] == "ready_for_pickup"

            # Verify live DB failure on list endpoint returns 502 without mock fallback
            _seed_parcel(tracking_number="UD-MOCK-SHOULD-NOT-LEAK")
            monkeypatch.setattr(
                "app.db.supabase.httpx.AsyncClient",
                lambda *a, **kw: orig_async_client(
                    transport=httpx.MockTransport(lambda req: httpx.Response(500, json={"message": "DB down"}))
                ),
            )
            fail_list = await client.get("/api/v1/parcels")
            assert fail_list.status_code == 502
    finally:
        app.dependency_overrides.pop(require_hub_staff, None)

    assert len(recorded) == 1
    assert recorded[0][0] == "POST"
    assert recorded[0][1] == "https://example.supabase.co/rest/v1/rpc/update_parcel_status_with_audit"
    assert recorded[0][2]["p_expected_status"] == "verified"


@pytest.fixture
def live_http(monkeypatch):
    """Exercise real parcel client methods while intercepting all outbound HTTP."""
    monkeypatch.setattr(type(settings), "mock_auth_enabled", property(lambda self: False))
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://unidrop-test.invalid")
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    monkeypatch.setattr(db, "_get_auth_headers", lambda **kwargs: {"apikey": "synthetic"})
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: UserProfile(
        id=LIVE_STAFF_ID, email="staff@example.com", full_name="Test Staff", role=UserRole.HUB_STAFF,
    ))

    def intercept(handler):
        transport = httpx.MockTransport(handler)
        monkeypatch.setattr("app.db.supabase.httpx.AsyncClient", lambda **kwargs: AsyncClient(transport=transport))

    return intercept


LIVE_STAFF_ID = "00000000-0000-0000-0000-000000000002"
PARCEL_URL = "/api/v1/parcels"
STATUS_PAYLOAD = {"new_status": "ready_for_pickup", "expected_status": "verified", "reason": "Shelf ready"}


@pytest.mark.asyncio
async def test_live_student_ownership_and_pagination(async_client, live_http, monkeypatch):
    parcel = _seed_parcel()
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: UserProfile(
        id=LIVE_STAFF_ID, email="student@example.com", full_name="Test Student",
        role=UserRole.STUDENT, student_id=STUDENT_1_ID,
    ))

    def handler(request):
        params = request.url.params
        assert request.method == "GET"
        assert request.url.path == "/rest/v1/parcels"
        assert "raw_ocr_text" not in params["select"]
        if "id" in params:
            assert params["id"] == f"eq.{parcel['id']}"
            return httpx.Response(200, json=[parcel])
        assert request.headers["prefer"] == "count=exact"
        assert params["recipient_id"] == f"eq.{STUDENT_1_ID}"
        assert params["limit"] == "2"
        assert params["offset"] == "2"
        assert params["order"] == "received_at.desc,id.desc"
        return httpx.Response(206, json=[parcel], headers={"Content-Range": "2-2/3"})

    live_http(handler)
    response = await async_client.get(f"{PARCEL_URL}/my?page=2&page_size=2&recipient_id={STUDENT_2_ID}")
    assert response.status_code == 200
    page = response.json()
    assert (page["page"], page["page_size"], page["total"], page["total_pages"]) == (2, 2, 3, 2)
    assert [row["id"] for row in page["items"]] == [parcel["id"]]
    assert "raw_ocr_text" not in page["items"][0]
    assert (await async_client.get(f"{PARCEL_URL}/{parcel['id']}")).status_code == 200
    parcel["recipient_id"] = STUDENT_2_ID
    assert (await async_client.get(f"{PARCEL_URL}/{parcel['id']}")).status_code == 403
    assert (await async_client.get(f"{PARCEL_URL}/my?page=2&page_size=2")).status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", ["invalid_json", "null", "object", "scalar", "invalid_row", "missing_field", "invalid_status"])
@pytest.mark.parametrize("detail", [False, True])
async def test_live_read_rejects_malformed_response(async_client, live_http, shape, detail):
    parcel = _seed_parcel()
    data = {
        "null": None, "object": {}, "scalar": 12, "invalid_row": [None],
        "missing_field": [{key: value for key, value in parcel.items() if key != "recipient_id"}],
        "invalid_status": [dict(parcel, status="unknown")],
    }
    if shape == "invalid_json":
        response = httpx.Response(200, content=b"{")
    else:
        response = httpx.Response(200, content=json.dumps(data[shape]), headers={"Content-Range": "0-0/1"})
    live_http(lambda request: response)
    url = f"{PARCEL_URL}/{parcel['id']}" if detail else PARCEL_URL
    assert (await async_client.get(url)).status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize("content_range", ["", "0-0/*", "1-1/1", "0-0/0"])
async def test_live_list_rejects_invalid_pagination(async_client, live_http, content_range):
    parcel = _seed_parcel()
    live_http(lambda request: httpx.Response(200, json=[parcel], headers={"Content-Range": content_range}))
    assert (await async_client.get(PARCEL_URL)).status_code == 502


@pytest.mark.asyncio
async def test_live_empty_list_and_missing_detail(async_client, live_http):
    live_http(lambda request: httpx.Response(200, json=[], headers={"Content-Range": "*/0"}))
    listing = await async_client.get(PARCEL_URL)
    assert listing.status_code == 200
    assert listing.json()["total"] == 0
    assert (await async_client.get(f"{PARCEL_URL}/{uuid.uuid4()}")).status_code == 404


def _status_rpc_result(parcel_id):
    return {
        "id": parcel_id,
        "previous_status": "verified",
        "status": "ready_for_pickup",
        "changed_by": LIVE_STAFF_ID,
        "change_reason": "Shelf ready",
        "updated_at": "2026-11-25T10:30:00+00:00",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario,expected", [
    ("timeout", 502), ("PARCEL_NOT_FOUND", 404), ("INVALID_STATUS_TRANSITION", 409),
    ("invalid_json", 502), ("missing_field", 502), ("wrong_id", 502), ("invalid_error", 502),
])
async def test_live_status_rpc_failures(async_client, live_http, scenario, expected):
    parcel_id = str(uuid.uuid4())

    def handler(request):
        assert request.method == "POST"
        assert request.url.path == "/rest/v1/rpc/update_parcel_status_with_audit"
        if scenario == "timeout":
            raise httpx.ReadTimeout("Synthetic timeout", request=request)
        if scenario == "invalid_json":
            return httpx.Response(200, content=b"{")
        if scenario == "invalid_error":
            return httpx.Response(400, json={"message": ["PARCEL_NOT_FOUND"]})
        if scenario.isupper():
            return httpx.Response(400, json={"code": "P0001", "message": scenario})
        row = _status_rpc_result(parcel_id)
        if scenario == "missing_field":
            del row["previous_status"]
        else:
            row["id"] = str(uuid.uuid4())
        return httpx.Response(200, json=row)

    live_http(handler)
    response = await async_client.patch(f"{PARCEL_URL}/{parcel_id}/status", json=STATUS_PAYLOAD)
    assert response.status_code == expected
    assert db._mock_data["parcel_audit_logs"] == []


@pytest.mark.asyncio
async def test_live_concurrent_rpc_conflict(async_client, live_http):
    parcel_id = str(uuid.uuid4())
    arrivals = 0
    both_arrived = asyncio.Event()

    async def handler(request):
        nonlocal arrivals
        assert request.url.path == "/rest/v1/rpc/update_parcel_status_with_audit"
        body = json.loads(request.content)
        assert body["p_parcel_id"] == parcel_id
        assert body["p_expected_status"] == "verified"
        assert body["p_new_status"] == "ready_for_pickup"
        arrivals += 1
        if arrivals == 1:
            await asyncio.wait_for(both_arrived.wait(), timeout=2)
            return httpx.Response(200, json=_status_rpc_result(parcel_id))
        both_arrived.set()
        return httpx.Response(400, json={"code": "P0001", "message": "CONCURRENT_STATUS_CONFLICT"})

    live_http(handler)
    responses = await asyncio.gather(*(
        async_client.patch(f"{PARCEL_URL}/{parcel_id}/status", json=STATUS_PAYLOAD)
        for _ in range(2)
    ))
    assert sorted(response.status_code for response in responses) == [200, 409]
    assert arrivals == 2


@pytest.mark.asyncio
async def test_live_registration_rejects_incomplete_rpc_result(async_client, live_http):
    def handler(request):
        assert request.url.path == "/rest/v1/rpc/register_parcel_with_audit"
        return httpx.Response(201, json={"id": str(uuid.uuid4()), "status": "verified"})

    live_http(handler)
    response = await async_client.post(f"{PARCEL_URL}/register", json={
        "student_id": STUDENT_1_ID,
        "tracking_number": "UD-TEST-001",
        "recipient_name": "Test Student",
        "staff_confirmed": True,
    })
    assert response.status_code == 502




@pytest.mark.asyncio
async def test_parcel_detail_reports_manual_transitions_to_staff_only(async_client):
    parcel = _seed_parcel(status="verified")
    detail_url = f"/api/v1/parcels/{parcel['id']}"

    for role, expected in (
        ("student", []),
        ("hub_staff", ["exception", "ready_for_pickup"]),
        ("admin", ["exception", "ready_for_pickup"]),
    ):
        token = await _get_role_token(async_client, role)
        response = await async_client.get(detail_url, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert response.json()["allowed_status_transitions"] == expected
