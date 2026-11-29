import asyncio

import httpx
import pytest

from app.api.v1.endpoints import auth
from app.core.config import settings
from app.db.supabase import db


@pytest.mark.asyncio
@pytest.mark.parametrize("case,code", [("credentials", 401), ("upstream", 503), ("deadline", 504)])
async def test_live_login_failures(async_client, monkeypatch, caplog, case, code):
    monkeypatch.setattr(settings, "AUTH_MODE", "live")
    monkeypatch.setattr(db, "is_live_configured", lambda: True)
    calls = 0
    async def reply(request):
        nonlocal calls
        calls += 1
        if case == "deadline":
            await asyncio.sleep(1)
        return httpx.Response(400 if case == "credentials" else 503, json={
            "error_code": "invalid_credentials", "msg": "synthetic private error",
        })
    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(reply), **kw))
    monkeypatch.setattr(auth, "LOGIN_DEADLINE_SECONDS", .05)
    result = await async_client.post("/api/v1/auth/login", json={
        "email": "synthetic@example.com", "password": "synthetic-private-password",
    })
    assert result.status_code == code and calls == 1
    assert "synthetic private error" not in (result.text + caplog.text)
    assert "synthetic-private-password" not in (result.text + caplog.text)
    assert (await async_client.post("/api/v1/auth/demo-login", json={"role": "student"})).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,enabled", [("live", False), ("mock", True)])
async def test_demo_capability_is_server_authoritative(async_client, monkeypatch, mode, enabled):
    monkeypatch.setattr(settings, "AUTH_MODE", mode)
    async def status():
        return {"demo_login_enabled": not enabled}
    monkeypatch.setattr(db, "check_connection", status)
    assert (await async_client.get("/api/v1/auth/db-status")).json()["demo_login_enabled"] is enabled
