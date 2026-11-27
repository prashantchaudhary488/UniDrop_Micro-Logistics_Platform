"""Pytest fixtures and test configuration."""

import os
import secrets
import pytest

os.environ["APP_ENV"] = "development"
os.environ["AUTH_MODE"] = "mock"
os.environ["SUPABASE_URL"] = "https://your-project.supabase.co"
for name in ("SUPABASE_PUBLISHABLE_KEY", "SUPABASE_SECRET_KEY", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_JWT_SECRET"):
    os.environ[name] = ""
os.environ["LOCAL_JWT_SECRET"] = secrets.token_hex(32)
os.environ["OTP_PEPPER"] = secrets.token_hex(32)
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.core import config as config_module
from app.db.supabase import db as database_client


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def force_mock_mode(monkeypatch):
    """Force mock mode for all unit tests regardless of .env contents.

    Prevents tests from accidentally hitting live Supabase and ensures
    deterministic, isolated test execution.
    """
    # Patch the actual configuration fields so computed properties resolve correctly
    monkeypatch.setattr(config_module.settings, "AUTH_MODE", "mock")
    monkeypatch.setattr(config_module.settings, "SUPABASE_URL", "https://your-project.supabase.co")
    monkeypatch.setattr(config_module.settings, "SUPABASE_PUBLISHABLE_KEY", "")
    monkeypatch.setattr(config_module.settings, "SUPABASE_SECRET_KEY", "")

    # Ensure LOCAL_JWT_SECRET is populated for token creation
    if not config_module.settings.LOCAL_JWT_SECRET:
        monkeypatch.setattr(config_module.settings, "LOCAL_JWT_SECRET", "test-local-jwt-secret-for-pytest")

    # Patch the database client's is_live_configured method so it returns False
    # Database mode follows settings; no separate mode override.

    yield


@pytest.fixture
async def async_client():
    """Asynchronous HTTP test client for FastAPI."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client