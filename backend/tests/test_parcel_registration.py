"""
Integration tests for Phase 3G + 3H — Secure Parcel Registration.

Verifies:
  - Successful confirmed registration by Hub Staff and Admin.
  - Unauthenticated (401) and Student (403) access rejection.
  - Explicit staff confirmation requirement (staff_confirmed=False -> 400).
  - Authoritative student directory validation (nonexistent student -> 404).
  - Missing/invalid required fields validation (422).
  - Duplicate tracking number prevention (409), including concurrent submissions.
  - Live-mode database failure without silent mock fallback (502).
  - Audit log creation and atomic rollback on audit failure.
"""

from __future__ import annotations

import asyncio
import copy
import json
import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import require_hub_staff
from app.core.config import settings
from app.db.supabase import DatabaseOperationError, DuplicateTrackingError, StudentNotFoundError, db
from app.main import app
from app.models.user import UserProfile, UserRole


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def isolate_mock_parcels():
    """Preserve and restore mock parcels and audit logs around each test."""
    orig_parcels = copy.deepcopy(db._mock_data.get("parcels", []))
    orig_audits = copy.deepcopy(db._mock_data.get("parcel_audit_logs", []))
    try:
        yield
    finally:
        db._mock_data["parcels"] = orig_parcels
        db._mock_data["parcel_audit_logs"] = orig_audits


async def _get_role_token(client: AsyncClient, role: str) -> str:
    res = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert res.status_code == 200
    return res.json()["access_token"]


def _valid_payload(tracking_number: str = "UD-TEST-REG-001", **overrides) -> dict:
    base = {
        "student_id": "a5d5e630-5078-546c-bf41-10ff59322250",  # Aarav Sharma in mock_students.json
        "tracking_number": tracking_number,
        "recipient_name": "Aarav Sharma",
        "courier_company": "Delhivery",
        "phone_number": "9876543210",
        "delivery_address": "Hostel Block A, Room B-200",
        "raw_ocr_text": "AARAV SHARMA ROLL NO: 211500101 TRACKING: UD-TEST-REG-001",
        "ocr_confidence": 94.3,
        "staff_confirmed": True,
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_register_parcel_success_hub_staff_and_audit_created():
    """Hub staff can register a confirmed parcel and an audit log entry is created."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload("ud-reg-staff-001"),
        )

    assert res.status_code == 201
    data = res.json()
    assert data["success"] is True
    assert data["parcel_id"]
    assert data["tracking_number"] == "UD-REG-STAFF-001"
    assert data["status"] == "verified"
    assert data["recipient_id"] == "a5d5e630-5078-546c-bf41-10ff59322250"
    assert data["registered_by"] == "00000000-0000-0000-0000-000000000002"

    # Verify audit log created for the registered parcel
    audits = db._mock_data.get("parcel_audit_logs", [])
    matching = [a for a in audits if a["parcel_id"] == data["parcel_id"]]
    assert len(matching) == 1
    assert matching[0]["new_status"] == "verified"
    assert matching[0]["changed_by"] == "00000000-0000-0000-0000-000000000002"


@pytest.mark.asyncio
async def test_register_parcel_success_admin():
    """Admin can register a confirmed parcel and server records admin identity."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "admin")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload("UD-REG-ADMIN-001"),
        )

    assert res.status_code == 201
    assert res.json()["registered_by"] == "00000000-0000-0000-0000-000000000001"


@pytest.mark.asyncio
async def test_register_parcel_unauthorized_and_student_rejected():
    """Unauthenticated requests (401) and students (403) are rejected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        unauth_res = await client.post("/api/v1/parcels/register", json=_valid_payload())
        assert unauth_res.status_code == 401

        student_token = await _get_role_token(client, "student")
        student_res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {student_token}"},
            json=_valid_payload(),
        )
        assert student_res.status_code == 403


@pytest.mark.asyncio
async def test_register_parcel_requires_staff_confirmation():
    """Registration without explicit staff_confirmed=True must be rejected."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload(staff_confirmed=False),
        )

    assert res.status_code == 400
    assert "confirmation" in res.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_register_parcel_nonexistent_student_rejected():
    """Nonexistent student ID must return HTTP 404."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload(student_id="00000000-0000-0000-0000-999999999999"),
        )

    assert res.status_code == 404


@pytest.mark.asyncio
async def test_register_parcel_missing_required_fields():
    """Missing or invalid required fields return HTTP 422."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload(tracking_number=""),
        )

    assert res.status_code == 422


@pytest.mark.asyncio
async def test_register_parcel_duplicate_and_concurrent_tracking_rejected():
    """Duplicate and concurrent submissions with same tracking number only allow one registration."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        headers = {"Authorization": f"Bearer {token}"}

        # Concurrent submissions with identical tracking number (varying case/whitespace)
        r1, r2 = await asyncio.gather(
            client.post("/api/v1/parcels/register", headers=headers, json=_valid_payload("UD-CONC-001")),
            client.post("/api/v1/parcels/register", headers=headers, json=_valid_payload(" ud-conc-001 ")),
        )

    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [201, 409]


@pytest.mark.asyncio
async def test_register_parcel_live_mode_db_failure_no_mock_fallback(monkeypatch):
    """Live database failure must return HTTP 502 without falling back to mock store."""
    async def _fail_live(*args, **kwargs):
        raise DatabaseOperationError("Live database connection failed")

    monkeypatch.setattr(db, "register_parcel_atomic", _fail_live)
    initial_count = len(db._mock_data.get("parcels", []))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload("UD-LIVE-FAIL-001"),
        )

    assert res.status_code == 502
    assert len(db._mock_data.get("parcels", [])) == initial_count


@pytest.mark.asyncio
async def test_register_parcel_atomic_rollback_on_audit_failure(monkeypatch):
    """If audit log insertion fails, the parcel insertion must be rolled back atomically."""
    def _fail_audit(*args, **kwargs):
        raise RuntimeError("Simulated audit write failure")

    monkeypatch.setattr(db, "_append_mock_audit_log", _fail_audit)
    initial_parcels = len(db._mock_data.get("parcels", []))
    initial_audits = len(db._mock_data.get("parcel_audit_logs", []))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload("UD-ROLLBACK-001"),
        )

    assert res.status_code == 502
    assert len(db._mock_data.get("parcels", [])) == initial_parcels
    assert len(db._mock_data.get("parcel_audit_logs", [])) == initial_audits


@pytest.mark.asyncio
async def test_register_parcel_invalid_student_uuid_rejected():
    """Non-UUID student_id must be rejected with HTTP 422."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        token = await _get_role_token(client, "hub_staff")
        res = await client.post(
            "/api/v1/parcels/register",
            headers={"Authorization": f"Bearer {token}"},
            json=_valid_payload(student_id="not-a-valid-uuid"),
        )

    assert res.status_code == 422


@pytest.mark.asyncio
async def test_live_mode_rpc_branch_success_and_no_separate_insert_delete(monkeypatch):
    """Live mode sends a single POST to /rest/v1/rpc/register_parcel_with_audit and no separate inserts/deletes."""
    recorded_requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        recorded_requests.append((request.method, str(request.url), json.loads(request.content.decode("utf-8"))))
        return httpx.Response(
            200,
            json={
                "id": "11111111-1111-1111-1111-111111111111",
                "parcel_id": "11111111-1111-1111-1111-111111111111",
                "tracking_number": "UD-LIVE-RPC-001",
                "status": "verified",
                "recipient_id": "a5d5e630-5078-546c-bf41-10ff59322250",
                "registered_by": "00000000-0000-0000-0000-000000000002",
                "received_at": "2026-11-25T06:00:00+00:00",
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
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            res = await client.post(
                "/api/v1/parcels/register",
                json=_valid_payload("ud-live-rpc-001", ocr_confidence=1.0),
            )
    finally:
        app.dependency_overrides.pop(require_hub_staff, None)

    assert res.status_code == 201
    data = res.json()
    assert data["parcel_id"] == "11111111-1111-1111-1111-111111111111"
    assert data["tracking_number"] == "UD-LIVE-RPC-001"
    assert len(recorded_requests) == 1
    method, url, body = recorded_requests[0]
    assert method == "POST"
    assert url == "https://example.supabase.co/rest/v1/rpc/register_parcel_with_audit"
    assert body["p_ocr_confidence"] == 0.01  # Unambiguous 0-100 scale: 1.0% -> 0.010
    assert body["p_intake_by"] == "00000000-0000-0000-0000-000000000002"
    assert all("/rest/v1/parcels" not in u and "/rest/v1/parcel_audit_logs" not in u and m != "DELETE" for m, u, _ in recorded_requests)


@pytest.mark.asyncio
async def test_live_mode_rpc_duplicate_student_timeout_and_failure(monkeypatch):
    """Live-mode RPC errors map cleanly to 409, 404, and 502 without mock fallback."""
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
    initial_mock_count = len(db._mock_data.get("parcels", []))

    scenarios = [
        (lambda req: httpx.Response(400, json={"code": "P0001", "message": "DUPLICATE_TRACKING_NUMBER"}), 409),
        (lambda req: httpx.Response(400, json={"code": "P0001", "message": "STUDENT_NOT_FOUND"}), 404),
        (lambda req: (_ for _ in ()).throw(httpx.ReadTimeout("RPC timed out")), 502),
        (lambda req: httpx.Response(500, json={"message": "Internal DB error"}), 502),
    ]

    orig_async_client = httpx.AsyncClient
    try:
        transport = ASGITransport(app=app)
        async with orig_async_client(transport=transport, base_url="http://testserver") as client:
            for handler, expected_status in scenarios:
                mock_transport = httpx.MockTransport(handler)
                monkeypatch.setattr(
                    "app.db.supabase.httpx.AsyncClient",
                    lambda *a, _t=mock_transport, **kw: orig_async_client(transport=_t),
                )
                res = await client.post("/api/v1/parcels/register", json=_valid_payload("UD-RPC-ERR-001"))
                assert res.status_code == expected_status
    finally:
        app.dependency_overrides.pop(require_hub_staff, None)

    assert len(db._mock_data.get("parcels", [])) == initial_mock_count
