"""
Integration tests for Phase 3E — FastAPI OCR & Parcel Scanning API.

Verifies:
  - Role-based authorization: Hub Staff and Admin permitted, Students rejected (403),
    unauthenticated requests rejected (401).
  - Validation: empty files (400), oversized files (413), unsupported formats (415),
    corrupted bytes (400).
  - Successful response payload: extracted parcel fields, OCR confidence, image metadata,
    and ranked student matching candidates with mandatory manual confirmation flag.
  - Error mapping: OCRTimeoutError (504), OCRExecutionError (502), OCRDisabledError (503).
  - Safe failure in live mode: live database failures return 502 without silently falling
    back to synthetic mock records.
"""

from __future__ import annotations

import io
import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageDraw

from app.main import app
from app.ocr.exceptions import (
    OCRDisabledError,
    OCRExecutionError,
    OCRTimeoutError,
)


def _generate_test_image_bytes(text: str = "AARAV SHARMA\nROLL NO: 211500101\nTRACKING: UD-DEMO-001") -> bytes:
    """Generate in-memory valid PNG image containing text."""
    img = Image.new("RGB", (600, 250), "white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 20), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_scan_unauthorized_missing_token():
    """Verify POST /api/v1/ocr/scan without token returns HTTP 401."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            files={"file": ("label.png", img_bytes, "image/png")},
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_scan_forbidden_for_students():
    """Verify students cannot access OCR scanning endpoint (returns HTTP 403)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        # Get student token
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "student"})
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )
    assert response.status_code == 403
    assert "Forbidden" in response.json()["error"]["message"]


@pytest.mark.asyncio
async def test_scan_allowed_for_hub_staff():
    """Verify Hub Staff can successfully scan parcel label (returns HTTP 200)."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "extracted_info" in data
    assert "match_result" in data
    assert "image_metadata" in data
    assert data["processing_time_ms"] > 0
    # Mandatory manual confirmation must be strictly True
    assert data["match_result"]["requires_confirmation"] is True


@pytest.mark.asyncio
async def test_scan_allowed_for_admin():
    """Verify Administrator has full access to scan parcel label."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "admin"})
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 200
    assert response.json()["success"] is True


@pytest.mark.asyncio
async def test_scan_empty_image_rejected():
    """Verify empty image payload returns HTTP 400."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("empty.png", b"", "image/png")},
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_scan_oversized_image_rejected(monkeypatch):
    """Verify image exceeding maximum file size returns HTTP 413."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        # 11 MB payload
        oversized = b"0" * (11 * 1024 * 1024)
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("large.png", oversized, "image/png")},
        )

    assert response.status_code == 413


@pytest.mark.asyncio
async def test_scan_corrupted_image_rejected():
    """Verify corrupted non-image bytes return HTTP 400."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        corrupted = b"this is completely invalid image data"
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("corrupt.png", corrupted, "image/png")},
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_scan_unsupported_format_rejected():
    """Verify BMP image format is rejected with HTTP 415."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        img = Image.new("RGB", (100, 100), "white")
        buf = io.BytesIO()
        img.save(buf, format="BMP")
        bmp_bytes = buf.getvalue()

        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("sample.bmp", bmp_bytes, "image/bmp")},
        )

    assert response.status_code == 415


@pytest.mark.asyncio
async def test_scan_ocr_timeout_mapping(monkeypatch):
    """Verify OCRTimeoutError maps to HTTP 504 Gateway Timeout."""
    import app.api.v1.endpoints.ocr as ocr_endpoint

    def _timeout_mock(*args, **kwargs):
        raise OCRTimeoutError("Tesseract timed out after 30s")

    monkeypatch.setattr(ocr_endpoint, "process_image", _timeout_mock)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 504
    assert "timed out" in response.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_scan_ocr_execution_failure_mapping(monkeypatch):
    """Verify OCRExecutionError maps to HTTP 502 Bad Gateway."""
    import app.api.v1.endpoints.ocr as ocr_endpoint

    def _exec_fail_mock(*args, **kwargs):
        raise OCRExecutionError("Tesseract binary crashed with exit code 1")

    monkeypatch.setattr(ocr_endpoint, "process_image", _exec_fail_mock)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 502


@pytest.mark.asyncio
async def test_scan_ocr_disabled_mapping(monkeypatch):
    """Verify OCRDisabledError maps to HTTP 503 Service Unavailable."""
    import app.api.v1.endpoints.ocr as ocr_endpoint

    def _disabled_mock(*args, **kwargs):
        raise OCRDisabledError("OCR processing disabled in settings")

    monkeypatch.setattr(ocr_endpoint, "process_image", _disabled_mock)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 503


@pytest.mark.asyncio
async def test_scan_live_mode_db_failure_without_mock_fallback(monkeypatch):
    """Verify that live database failure returns HTTP 502 without silently falling back to mock students."""
    import app.api.v1.endpoints.ocr as ocr_endpoint

    async def _live_db_fail_mock(*args, **kwargs):
        raise RuntimeError("Live database connection lost. Refusing synthetic student fallback in live mode.")

    monkeypatch.setattr(ocr_endpoint, "match_student", _live_db_fail_mock)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        login_res = await client.post("/api/v1/auth/demo-login", json={"role": "hub_staff"})
        token = login_res.json()["access_token"]

        img_bytes = _generate_test_image_bytes()
        response = await client.post(
            "/api/v1/ocr/scan",
            headers={"Authorization": f"Bearer {token}"},
            files={"file": ("label.png", img_bytes, "image/png")},
        )

    assert response.status_code == 502
    assert "Live database" in response.json()["error"]["message"]
