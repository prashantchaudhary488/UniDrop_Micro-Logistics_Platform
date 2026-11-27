"""Offline Phase 7 API coverage and database contract checks."""
from pathlib import Path
from uuid import uuid4

import pytest

from app.api.v1.endpoints import analytics


async def auth(client, role):
    response = await client.post("/api/v1/auth/demo-login", json={"role": role})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def report(points=()):
    return {
        "as_of": "2026-11-26T10:00:00Z", "points": list(points), "hostels": [],
        "metrics": {
            **dict.fromkeys(("received", "today", "pending", "collected", "delivered", "exceptions",
                             "active_batches", "failed_deliveries", "ocr_scored", "students", "runner_accounts",
                             "notifications", "real_delivered", "mock_receipts"), 0),
            "processing_minutes": None, "pickup_wait_minutes": None, "ocr_confidence": None,
        },
    }


@pytest.mark.asyncio
async def test_admin_analytics_filters_empty_data_and_denials(async_client, monkeypatch):
    admin = await auth(async_client, "admin")
    staff = await auth(async_client, "hub_staff")
    hostel = str(uuid4())
    calls = []

    async def rpc(name, **payload):
        calls.append(name)
        assert payload["p_from"] == "2026-11-01" and payload["p_to"] == "2026-11-26"
        assert payload["p_hostel"] == hostel and payload["p_method"] == "hostel"
        assert payload["p_courier"] == "Synthetic" and payload["p_status"] == "delivered"
        assert payload["p_bucket"] == "week"
        return report()

    monkeypatch.setattr(analytics, "admin_rpc", rpc)
    url = "/api/v1/admin/analytics"
    assert (await async_client.get(url)).status_code == 401
    assert (await async_client.get(url, headers=staff)).status_code == 403
    assert (await async_client.get(url, headers=admin, params={"date_from":"2026-11-26", "date_to":"2026-11-01"})).status_code == 422
    response = await async_client.get(url, headers=admin, params={
        "date_from":"2026-11-01", "date_to":"2026-11-26", "hostel_id":hostel,
        "status":"delivered", "method":"hostel", "courier":" Synthetic ", "bucket":"week",
    })
    assert response.status_code == 200
    assert response.json()["metrics"]["ocr_accuracy"] is None and response.json()["points"] == []
    assert calls == ["admin_parcel_analytics"]


@pytest.mark.asyncio
async def test_csv_is_admin_only_aggregate_and_formula_safe(async_client, monkeypatch):
    admin = await auth(async_client, "admin")
    student = await auth(async_client, "student")

    async def rpc(name, **payload):
        return report([
            {"series":"runners", "label":"  =1+1", "value":4, "secondary":1, "otp":"private"},
            {"series":"notifications", "label":"mock: mock_dispatched", "value":1, "secondary":0},
        ])

    monkeypatch.setattr(analytics, "admin_rpc", rpc)
    url = "/api/v1/admin/reports/runners.csv"
    assert (await async_client.get(url, headers=student)).status_code == 403
    response = await async_client.get(url, headers=admin)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert "'  =1+1,4,1" in response.text
    assert "private" not in response.text and "mock_dispatched" not in response.text


@pytest.mark.asyncio
async def test_directory_projection_and_authorized_updates(async_client, monkeypatch):
    admin = await auth(async_client, "admin")
    staff = await auth(async_client, "hub_staff")
    record, hostel_id = str(uuid4()), str(uuid4())

    async def rpc(name, **payload):
        if name == "admin_directory_page":
            assert payload["p_page"] == 2 and payload["p_query"] == "sample"
            return {"total":21,"items":[{"id":record,"label":"Synthetic","happened":None,
                    "detail":{"roll":"0001","otp_hash":"secret","room":"A"}}]}
        assert payload["p_entity"] == "students" and payload["p_hostel"] == hostel_id
        return "ok"

    monkeypatch.setattr(analytics, "admin_rpc", rpc)
    path = "/api/v1/admin/directory/students"
    assert (await async_client.get(path, headers=staff)).status_code == 403
    response = await async_client.get(path, headers=admin, params={"page":2,"query":" sample "})
    assert response.json()["items"][0]["detail"] == {"roll":"0001","room":"A"}
    data = {"hostel_id":hostel_id,"room":"B"}
    assert (await async_client.patch(path+"/"+record, headers=staff, json=data)).status_code == 403
    assert (await async_client.patch(path+"/"+record, headers=admin, json={**data,"role":"admin"})).status_code == 422
    assert (await async_client.patch(path+"/"+record, headers=admin, json=data)).status_code == 200


def test_sql_aggregation_scope_and_audited_edits():
    migration = Path(__file__).resolve().parents[2] / "supabase/migrations/20261126000003_admin_analytics.sql"
    sql = " ".join(migration.read_text(encoding="utf-8").lower().split())
    assert "p.received_at>=d.lo and p.received_at<d.hi" in sql
    assert "at time zone 'asia/kolkata'" in sql
    assert "whatsapp_delivered' and not mock_flag" in sql
    assert "avg(ocr_confidence)" in sql and "'ocr_accuracy',null" in sql
    assert "p_method is null or p_method=case" in sql
    assert "insert into public.admin_directory_audit" in sql
    assert "service_role" in sql and "client-reachable analytics rpc" in sql



def test_completion_audit_compares_text_to_text():
    migration = Path(__file__).resolve().parents[2] / "supabase/migrations/20261126000003_admin_analytics.sql"
    assert "e.new_status=c.status::text" in migration.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_unexpected_directory_rpc_result_fails_closed(async_client, monkeypatch):
    admin = await auth(async_client, "admin")

    async def rpc(*args, **kwargs):
        return {"unexpected": "private rpc response"}

    monkeypatch.setattr(analytics, "admin_rpc", rpc)
    path = f"/api/v1/admin/directory/hostels/{uuid4()}"
    response = await async_client.patch(path, headers=admin, json={"delivery_point": "Synthetic"})
    assert response.status_code == 502
    assert "private rpc response" not in response.text
