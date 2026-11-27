"""Synthetic QR endpoint and shared-verification tests."""

from base64 import b64decode
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.v1.endpoints import pickup as api
from app.services import pickup


async def headers(client, role):
    result = await client.post("/api/v1/auth/demo-login", json={"role": role})
    return {"Authorization": f"Bearer {result.json()['access_token']}"}, result.json()["user"]


@pytest.mark.asyncio
async def test_issuance_scope_no_store_and_qr_render(async_client, monkeypatch):
    parcel = uuid4()
    student, profile = await headers(async_client, "student")
    admin, _ = await headers(async_client, "admin")
    calls = []

    async def rpc(name, **payload):
        assert name == "issue_student_pickup_credentials"
        calls.append(payload)
        return "issued" if payload["p_parcel"] == str(parcel) else "unavailable"

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    url = f"/api/v1/verification/credential/{parcel}"
    assert (await async_client.post(url, headers=admin)).status_code == 403
    assert not calls
    assert (await async_client.post(f"/api/v1/verification/credential/{uuid4()}", headers=student)).status_code == 409
    response = await async_client.post(url, headers=student)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    payload = calls[-1]
    assert payload["p_student"] == profile["student_id"]
    assert body["otp"] not in payload.values() and body["qr_token"] not in payload.values()
    assert api._decode_qr(b64decode(body["qr_image"].split(",", 1)[1])) == body["qr_token"]


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["correct", "incorrect", "expired", "replay", "legacy", "obsolete"])
async def test_qr_verification_uses_bound_digest_and_shared_completion(monkeypatch, state):
    parcel, version, student, staff = (uuid4() for _ in range(4))
    token = f"ud1.{uuid4().hex if state == 'obsolete' else version.hex}." + "a" * 43
    expires = 12345678
    result = {"correct": "collected", "incorrect": "invalid", "expired": "expired",
              "replay": "unavailable", "legacy": "unavailable", "obsolete": "unavailable"}[state]

    async def rpc(name, **payload):
        assert payload["p_parcel"] == str(parcel)
        if name == "read_pickup_qr":
            return {
                "qr_hash": "" if state == "legacy" else pickup.qr_digest(
                    token if state != "incorrect" else "different", parcel, student, version, expires),
                "recipient_id": str(student), "otp_version": str(version), "expires": expires,
            }
        assert state not in ("legacy", "obsolete") and name == "complete_pickup_credential"
        assert payload["p_method"] == "qr"
        assert payload["p_match"] == (state != "incorrect")
        assert token not in payload.values()
        return result

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    assert await pickup.verify_pickup_qr(parcel, token, str(staff)) == result


@pytest.mark.asyncio
async def test_camera_returns_no_token_and_rejects_student(async_client, monkeypatch):
    student, _ = await headers(async_client, "student")
    staff, _ = await headers(async_client, "hub_staff")
    token = "ud1." + "0" * 32 + "." + "a" * 43
    url = f"/api/v1/verification/scan-qr/{uuid4()}"
    image = b64decode(api._render_qr(token).split(",", 1)[1])

    async def verify(parcel, captured, officer):
        assert captured == token
        return "collected"

    monkeypatch.setattr(api, "verify_pickup_qr", verify)
    assert (await async_client.post(url, headers=student, files={"frame": ("test.png", image)})).status_code == 403
    result = await async_client.post(url, headers=staff, files={"frame": ("test.png", image)})
    assert result.status_code == 200
    assert result.json() == {"status": "collected"}


def test_migration_preserves_counters_and_shared_atomic_path():
    path = Path(__file__).resolve().parents[2] / "supabase/migrations/20261125000006_student_pickup_qr.sql"
    sql = " ".join(path.read_text(encoding="utf-8").lower().split())
    assert "parcel.recipient_id is distinct from p_student" in sql
    assert "credential.attempt_count >= credential.max_attempts" in sql
    issue = sql.split("update public.verifications", 1)[1].split("create function", 1)[0]
    assert "attempt_count =" not in issue and "otp_locked_until =" not in issue
    assert "credential.created_at + make_interval(secs => p_regen_seconds)" in sql
    assert "v.qr_version = v.otp_version" in sql
    assert "for update" in sql
    assert "p_cooldown, 'otp'" in sql
    assert "jsonb_build_object('method', p_method)" in sql
    assert "insert into public.parcel_audit_logs" in sql



@pytest.mark.parametrize("suffix", ["A", "z", "_"])
def test_opencv_qr_encode_decode_round_trip(suffix):
    token = "ud1." + "a" * 32 + "." + "b" * 42 + suffix
    image = b64decode(api._render_qr(token).split(",", 1)[1])
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert api._decode_qr(image) == token


@pytest.mark.asyncio
async def test_render_failure_keeps_credentials_and_retry_respects_cooldown(async_client, monkeypatch):
    student, _ = await headers(async_client, "student")
    replies = iter(("issued", "cooldown"))

    async def rpc(name, **payload):
        assert payload["p_regen_seconds"] == 120
        return next(replies)

    def render_failure(_):
        raise api.cv2.error("Synthetic rendering failure")

    monkeypatch.setattr(pickup, "pickup_rpc", rpc)
    monkeypatch.setattr(api.settings, "STUDENT_CREDENTIAL_REGEN_SECONDS", 120)
    monkeypatch.setattr(api, "_render_qr", render_failure)
    path = f"/api/v1/verification/credential/{uuid4()}"
    issue = await async_client.post(path, headers=student)
    assert issue.status_code == 200 and issue.json()["qr_image"] is None
    assert issue.headers["cache-control"] == "no-store"
    retry = await async_client.post(path, headers=student)
    assert retry.status_code == 429 and retry.headers["retry-after"] == "120"
    assert issue.json()["qr_token"] not in retry.text


@pytest.mark.asyncio
async def test_pickup_validation_redacts_bodies_and_camera_filenames(async_client, caplog):
    staff, _ = await headers(async_client, "hub_staff")
    marker = "synthetic-private-pickup-code"
    prefix = "/api/v1/verification"
    for method, field in (("verify", "otp"), ("verify-qr", "qr_token")):
        result = await async_client.post(
            f"{prefix}/{method}", headers=staff, json={"parcel_id": str(uuid4()), field: marker},
        )
        assert result.status_code == 422 and marker not in result.text
    result = await async_client.post(
        f"{prefix}/scan-qr/{uuid4()}", headers=staff, files={"frame": (marker, marker.encode())},
    )
    assert result.status_code == 422 and marker not in result.text
    assert marker not in caplog.text


def test_uvicorn_access_filter_removes_verification_target():
    import logging
    from app.core.exceptions import _VerificationAccessFilter

    marker = "synthetic-private-pickup-code"
    record = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s "%s %s HTTP/%s" %d',
                               ("local", "POST", f"/api/v1/verification/{marker}?otp={marker}", "1.1", 422), None)
    assert _VerificationAccessFilter().filter(record)
    assert marker not in record.getMessage()
    assert "422" in record.getMessage()



@pytest.mark.asyncio
async def test_manual_qr_api_staff_only_and_response_contains_no_token(async_client, monkeypatch):
    staff, _ = await headers(async_client, "hub_staff")
    student, _ = await headers(async_client, "student")
    token = "ud1." + "0" * 32 + "." + "a" * 43
    body = {"parcel_id": str(uuid4()), "qr_token": token}
    called = 0

    async def verify(parcel, candidate, officer):
        nonlocal called
        called += 1
        assert str(parcel) == body["parcel_id"] and candidate == token
        return "collected"

    monkeypatch.setattr(api, "verify_pickup_qr", verify)
    path = "/api/v1/verification/verify-qr"
    assert (await async_client.post(path, json=body)).status_code == 401
    assert (await async_client.post(path, headers=student, json=body)).status_code == 403
    response = await async_client.post(path, headers=staff, json=body)
    assert called == 1 and response.json() == {"status": "collected"}
    assert token not in response.text
