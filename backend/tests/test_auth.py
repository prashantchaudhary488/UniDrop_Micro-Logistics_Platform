"""Automated Tests for Authentication, JWT Validation, and RBAC Guards."""

from datetime import timedelta
import pytest
from httpx import ASGITransport, AsyncClient
from app.core.security import create_access_token, hash_otp, verify_otp
from app.main import app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_login_success():
    """Verify standard email/password login returns valid JWT and UserProfile."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "student101@example.com", "password": "password123"},
        )

    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "student101@example.com"
    assert data["user"]["role"] == "student"


@pytest.mark.asyncio
async def test_login_invalid_password():
    """Verify invalid password returns HTTP 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.post(
            "/api/v1/auth/login",
            json={"email": "student101@example.com", "password": "wrongpassword!"},
        )

    assert response.status_code == 401
    assert "Invalid email or password" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_demo_login_roles():
    """Verify one-click demo login works for all 3 primary university roles."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # 1. Student Demo Login
        res_student = await client.post("/api/v1/auth/demo-login", json={"role": "student"})
        assert res_student.status_code == 200
        assert res_student.json()["user"]["role"] == "student"

        # 2. Hub Staff Demo Login
        res_staff = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        assert res_staff.status_code == 200
        assert res_staff.json()["user"]["role"] == "hub_staff"

        # 3. Admin Demo Login
        res_admin = await client.post("/api/v1/auth/demo-login", json={"role": "admin"})
        assert res_admin.status_code == 200
        assert res_admin.json()["user"]["role"] == "admin"


@pytest.mark.asyncio
async def test_get_me_protected():
    """Verify GET /api/v1/auth/me returns authenticated user's profile."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Get token
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "student"})
        token = login_res.json()["access_token"]

        # Call /me with Bearer token
        me_res = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )

    assert me_res.status_code == 200
    assert me_res.json()["email"] == "student101@example.com"


@pytest.mark.asyncio
async def test_unauthorized_missing_token():
    """Verify accessing protected routes without Bearer token returns HTTP 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/v1/auth/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_tampered_jwt_rejection():
    """Verify tampered JWT signature is rejected with HTTP 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        fake_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.fake_signature_abc123"
        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {fake_token}"},
        )

    assert response.status_code == 401
    msg = response.json()["error"]["message"]
    # A tampered token is rejected with a signature or format error
    assert any(phrase in msg for phrase in [
        "Invalid authentication token signature",
        "Invalid authentication token format",
        "Invalid authentication",
    ]), f"Unexpected error message: {msg}"


@pytest.mark.asyncio
async def test_expired_jwt_rejection():
    """Verify expired token returns HTTP 401 session expired message."""
    expired_token = create_access_token(
        subject="00000000-0000-0000-0000-000000000003",
        role="student",
        expires_delta=timedelta(seconds=-10), # Expired 10 seconds ago
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {expired_token}"},
        )

    assert response.status_code == 401
    assert "Session has expired" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_rbac_student_privileges_and_restrictions():
    """Verify student role is blocked from Hub Staff and Admin endpoints."""
    student_token = create_access_token(
        subject="00000000-0000-0000-0000-000000000003",
        role="student",
    )
    headers = {"Authorization": f"Bearer {student_token}"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Student accesses student-only -> Allowed (200)
        res_stud = await client.get("/api/v1/auth/student-only", headers=headers)
        assert res_stud.status_code == 200

        # Student accesses staff-only -> Forbidden (403)
        res_staff = await client.get("/api/v1/auth/staff-only", headers=headers)
        assert res_staff.status_code == 403
        assert "Forbidden" in res_staff.json()["error"]["message"]

        # Student accesses admin-only -> Forbidden (403)
        res_admin = await client.get("/api/v1/auth/admin-only", headers=headers)
        assert res_admin.status_code == 403


@pytest.mark.asyncio
async def test_rbac_staff_privileges():
    """Verify hub staff can access staff terminal but is blocked from admin console."""
    staff_token = create_access_token(
        subject="00000000-0000-0000-0000-000000000002",
        role="hub_staff",
    )
    headers = {"Authorization": f"Bearer {staff_token}"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Staff accesses staff-only -> Allowed (200)
        res_staff = await client.get("/api/v1/auth/staff-only", headers=headers)
        assert res_staff.status_code == 200

        # Staff accesses admin-only -> Forbidden (403)
        res_admin = await client.get("/api/v1/auth/admin-only", headers=headers)
        assert res_admin.status_code == 403


@pytest.mark.asyncio
async def test_rbac_admin_full_access():
    """Verify administrator has authorized access to all protected domains."""
    admin_token = create_access_token(
        subject="00000000-0000-0000-0000-000000000001",
        role="admin",
    )
    headers = {"Authorization": f"Bearer {admin_token}"}

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        res_admin = await client.get("/api/v1/auth/admin-only", headers=headers)
        assert res_admin.status_code == 200

        res_staff = await client.get("/api/v1/auth/staff-only", headers=headers)
        assert res_staff.status_code == 200

        res_student = await client.get("/api/v1/auth/student-only", headers=headers)
        assert res_student.status_code == 200


@pytest.mark.asyncio
async def test_database_status_transparency():
    """Verify database status endpoint reports simulated mode without fabricating live connection."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/api/v1/auth/db-status")

    assert response.status_code == 200
    data = response.json()
    assert data["live_connected"] is False
    assert data["mode"] == "simulated_mock"
    assert "Live Supabase credentials are placeholder" in data["detail"]


def test_otp_keyed_hmac_hashing():
    """Verify OTP hashing uses keyed HMAC-SHA256 and constant-time equality."""
    otp = "492817"
    hashed = hash_otp(otp)
    assert len(hashed) == 64 # SHA-256 hex length
    assert verify_otp(otp, hashed) is True
    assert verify_otp("000000", hashed) is False

    # Changing pepper must produce different hash
    diff_hash = hash_otp(otp, pepper="different-pepper-secret")
    assert diff_hash != hashed
    assert verify_otp(otp, hashed, pepper="different-pepper-secret") is False


@pytest.mark.asyncio
async def test_live_rejects_mock_token_and_demo(monkeypatch):
    from app.core.config import settings
    token = create_access_token("00000000-0000-0000-0000-000000000003", "student")
    monkeypatch.setattr(settings, "AUTH_MODE", "live")
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://test-project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test_only")
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_test_only")
    assert settings.is_live_configured
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        assert (await client.post("/api/v1/auth/demo-login", json={"role": "admin"})).status_code == 403
        assert (await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401


def test_rest_url_and_modern_headers(monkeypatch):
    from app.core.config import settings
    from app.db.supabase import db
    monkeypatch.setattr(settings, "SUPABASE_URL", "https://test-project.supabase.co")
    monkeypatch.setattr(settings, "SUPABASE_SECRET_KEY", "sb_secret_test_only")
    assert db._rest_url("students") == "https://test-project.supabase.co/rest/v1/students"
    assert db._get_auth_headers()["apikey"] == "sb_secret_test_only"
    assert "Authorization" not in db._get_auth_headers()


@pytest.mark.asyncio
async def test_swagger_uses_http_bearer_with_json_login(async_client):
    schema_response = await async_client.get("/openapi.json")
    assert schema_response.status_code == 200
    schema = schema_response.json()
    schemes = schema["components"]["securitySchemes"]
    assert all(scheme["type"] != "oauth2" for scheme in schemes.values())
    for path in ("/api/v1/auth/me", "/api/v1/auth/admin-only", "/api/v1/parcels/my"):
        security = schema["paths"][path]["get"]["security"]
        assert security == [{"HTTPBearer": []}]
    assert schemes["HTTPBearer"]["scheme"] == "bearer"
    assert schemes["HTTPBearer"]["bearerFormat"] == "JWT"

    login = schema["paths"]["/api/v1/auth/login"]["post"]
    assert "application/json" in login["requestBody"]["content"]
    assert not login.get("security")

    response = await async_client.post("/api/v1/auth/login", json={
        "email": "student101@example.com", "password": "password123",
    })
    assert response.status_code == 200
    authorization = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await async_client.get("/api/v1/auth/me", headers=authorization)).status_code == 200
    assert (await async_client.get("/api/v1/parcels/my", headers=authorization)).status_code == 200
    assert (await async_client.get("/api/v1/auth/admin-only", headers=authorization)).status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("authorization", [None, "Basic c3ludGhldGlj", "Bearer"])
async def test_protected_endpoint_challenges_missing_bearer(async_client, authorization):
    headers = {"Authorization": authorization} if authorization is not None else {}
    response = await async_client.get("/api/v1/auth/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.asyncio
@pytest.mark.parametrize("media_type,body", [
    ("application/x-www-form-urlencoded", b"username=demo&password=synthetic-password-marker"),
    ("application/json", b'{"password":"synthetic-password-marker","token":"synthetic-token-marker"'),
    ("application/json", b'{"email":"synthetic-token-marker","password":"synthetic-password-marker"}'),
    ("application/json", b'\xffsynthetic-password-marker'),
    ("application/octet-stream", b'\xff\x00synthetic-password-marker'),
    ("multipart/form-data; boundary=test", b'--test\r\nContent-Disposition: form-data; name="password"\r\n'
                                           b'\r\nsynthetic-password-marker\r\n--test--\r\n'),
])
async def test_invalid_login_body_is_redacted(async_client, caplog, media_type, body):
    response = await async_client.post(
        "/api/v1/auth/login", headers={"Content-Type": media_type}, content=body,
    )
    assert response.status_code == 422
    assert response.json() == {
        "success": False,
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "Request payload validation failed",
            "details": None,
        },
    }
    for value in ("synthetic-password-marker", "synthetic-token-marker"):
        assert value not in response.text
        assert value not in caplog.text
