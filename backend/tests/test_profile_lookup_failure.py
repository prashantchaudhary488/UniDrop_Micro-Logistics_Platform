import httpx
import pytest

from app.api import deps
from app.core.config import settings
from app.db.supabase import db


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario,expected", [("timeout", 503), ("missing", 401), ("upstream-denied", 503)])
async def test_profile_outage_is_distinct_from_missing_profile(async_client, monkeypatch, caplog, scenario, expected):
    caplog.set_level('WARNING', logger='httpx')
    user = "f5000000-0000-4000-8000-000000000001"
    monkeypatch.setattr(deps, "verify_supabase_jwt", lambda _: {"sub": user})
    monkeypatch.setattr(settings, "AUTH_MODE", "live")
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    real_client = httpx.AsyncClient

    def handler(request):
        if scenario == "timeout":
            raise httpx.ReadTimeout("synthetic-private-details", request=request)
        if scenario == "upstream-denied":
            return httpx.Response(401)
        return httpx.Response(200, json=[])

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(handler), **kwargs))
    result = await async_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer synthetic"})
    assert result.status_code == expected
    assert "synthetic-private-details" not in caplog.text
    assert user not in caplog.text
    if scenario == "timeout":
        assert "ReadTimeout" in caplog.text
