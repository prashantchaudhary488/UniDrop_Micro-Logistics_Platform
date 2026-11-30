import asyncio

import pytest
from fastapi import HTTPException

from app.ocr import admission


@pytest.mark.asyncio
async def test_cross_endpoint_slot_survives_cancellation_and_timeout(monkeypatch):
    monkeypatch.setattr(admission, "_shared", asyncio.Semaphore(1))
    started, finish = asyncio.Event(), asyncio.Event()

    async def worker(operation, *args):
        started.set()
        await finish.wait()
        return operation(*args)

    monkeypatch.setattr(admission, "run_in_threadpool", worker)
    active = asyncio.create_task(admission.run_ocr("parcel", lambda: None))
    await started.wait()
    active.cancel()
    with pytest.raises(asyncio.CancelledError):
        await active
    with pytest.raises(HTTPException) as busy:
        await admission.run_ocr("timetable", lambda: None)
    assert busy.value.status_code == 429
    finish.set()
    await asyncio.sleep(0)
    await asyncio.sleep(0)

    def timeout():
        raise TimeoutError

    with pytest.raises(TimeoutError):
        await admission.run_ocr("timetable", timeout)
    assert await admission.run_ocr("parcel", str, 42) == "42"

def test_production_settings_reject_mock_and_default_dispatch_off():
    from pydantic import ValidationError
    from app.core.config import Settings

    with pytest.raises(ValidationError, match="Mock mode is restricted"):
        Settings(APP_ENV="production", AUTH_MODE="mock", _env_file=None)
    cfg = Settings(APP_ENV="production", AUTH_MODE="live", DEBUG=False,
                   SUPABASE_URL="https://synthetic-demo.supabase.co",
                   SUPABASE_PUBLISHABLE_KEY="synthetic", SUPABASE_SECRET_KEY="synthetic",
                   CORS_ORIGINS="https://demo.example.invalid", _env_file=None)
    assert cfg.CORS_ORIGINS == ["https://demo.example.invalid"]
    assert not cfg.mock_auth_enabled and not cfg.PICKUP_DISPATCH_ENABLED


@pytest.mark.asyncio
async def test_production_origin_is_the_only_allowed_cors_origin(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.core.config import settings
    from app.main import create_application

    allowed = "https://demo.example.invalid"
    monkeypatch.setattr(settings, "CORS_ORIGINS", [allowed])
    async with AsyncClient(transport=ASGITransport(app=create_application()), base_url="http://test") as client:
        for origin, status in ((allowed, 200), ("https://other.example.invalid", 400)):
            response = await client.options("/api/v1/auth/login", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,authorization",
            })
            assert response.status_code == status
            assert response.headers.get("Access-Control-Allow-Origin") == (allowed if status == 200 else None)
