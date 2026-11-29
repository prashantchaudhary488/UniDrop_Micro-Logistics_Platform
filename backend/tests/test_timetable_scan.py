import asyncio
from io import BytesIO
from uuid import uuid4

import cv2
import httpx
import numpy as np
from PIL import Image
import pytest

from app.api.v1.endpoints import timetable
from app.ocr.exceptions import OCRTimeoutError, OCRExecutionError
from app.services.timetable_scan import document_entries, extract_rows
from tests.test_timetable_scheduling import _auth


def timetable_image(kind="PNG"):
    image = np.full((340, 1450), 255, dtype=np.uint8)
    for i, line in enumerate(("Monday", "09:00-10:00 Mathematics", "10:00-11:00 Physics")):
        cv2.putText(image, line, (30, 80 + i*100), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4, cv2.LINE_AA)
    output = BytesIO()
    Image.fromarray(image).save(output, format=kind)
    return output.getvalue()


def text_pdf(pages=1):
    stream = b"BT /F1 22 Tf 30 400 Td (Monday 09:00-10:00 Mathematics) Tj ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Count {pages} /Kids [".encode()
        + b" ".join(f"{i+5} 0 R".encode() for i in range(pages)) + b"] >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ] + [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 500] /Resources << /Font << /F1 3 0 R >> >> /Contents 4 0 R >>"] * pages
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    offset = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for entry in offsets[1:]:
        pdf.extend(f"{entry:010} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{offset}\n%%EOF\n".encode())
    return bytes(pdf)


@pytest.mark.parametrize("kind", ["PNG", "JPEG", "PDF"])
def test_local_image_and_scanned_pdf(kind):
    if kind == "PDF":
        stream = BytesIO()
        with Image.open(BytesIO(timetable_image())) as image:
            image.convert("RGB").save(stream, format="PDF")
        document = stream.getvalue()
    else:
        document = timetable_image(kind)
    found = document_entries(document)
    assert [(row["day_of_week"], row["start_time"], row["subject_name"]) for row in found] == [
        (1, "09:00", "Mathematics"), (1, "10:00", "Physics"),
    ]


def test_selectable_pdf_and_page_limit():
    from subprocess import CalledProcessError
    assert document_entries(text_pdf())[0]["subject_name"] == "Mathematics"
    with pytest.raises(CalledProcessError):
        document_entries(text_pdf(4))


@pytest.mark.parametrize("rows", [
    [["Day", "9:00 am - 10:00 am", "10:00 - 11:00"], ["Mon", "Math; R2; Faculty", "Free period"]],
    [["Time", "MON", "Tue"], ["09.00 to 10.00", "Math; R2; Faculty", "Lunch"]],
])
def test_grid_orientations(rows):
    assert extract_rows(rows) == [{
        "day_of_week": 1, "subject_name": "Math", "start_time": "09:00", "end_time": "10:00",
        "room_or_lab": "R2", "faculty_name": "Faculty", "review_status": "review", "warnings": [],
    }]


def test_uncertain_fields_are_not_fabricated():
    rows = extract_rows([["09:00-10:00 Math"], ["Tue Physics"]])
    assert [(row["day_of_week"], row["start_time"], row["room_or_lab"], row["review_status"]) for row in rows] == [
        (None, "09:00", None, "incomplete"), (2, None, None, "incomplete"),
    ]


@pytest.mark.asyncio
async def test_scan_validation_and_role_gates(async_client, monkeypatch):
    route = "/api/v1/students/me/schedule/scan"
    owner = await _auth(async_client, "student")
    staff = await _auth(async_client, "hub_staff")
    file = {"file": ("wrong.png", b"not an image", "image/png")}
    assert (await async_client.post(route, files=file)).status_code == 401
    assert (await async_client.post(route, headers=staff, files=file)).status_code == 403
    assert (await async_client.post(route, headers=owner, files=file)).status_code == 415
    assert (await async_client.post(route, headers=owner, files={"file": ("bad.pdf", b"%PDF-invalid")})).status_code == 422
    monkeypatch.setattr(timetable, "MAX_BYTES", 8)
    assert (await async_client.post(route, headers=owner, files=file)).status_code == 413


@pytest.mark.asyncio
@pytest.mark.parametrize("failure,status", [(OCRTimeoutError, 504), (OCRExecutionError, 503)])
async def test_scan_failure_is_sanitized(async_client, monkeypatch, failure, status):
    def fail(_):
        raise failure("synthetic private input")
    monkeypatch.setattr(timetable, "document_entries", fail)
    owner = await _auth(async_client, "student")
    response = await async_client.post("/api/v1/students/me/schedule/scan", headers=owner,
                                       files={"file": ("synthetic.png", b"\x89PNG\r\n\x1a\n")})
    assert response.status_code == status and "synthetic private input" not in response.text


@pytest.mark.asyncio
async def test_import_confirmation_authority_and_conflict(async_client, monkeypatch):
    owner = await _auth(async_client, "student")
    staff = await _auth(async_client, "hub_staff")
    user = (await async_client.get("/api/v1/auth/me", headers=owner)).json()
    route = "/api/v1/students/me/schedule/import"
    classes = [{"day_of_week": 1, "subject_name": "Synthetic", "start_time": "09:00", "end_time": "10:00"}]
    payload = {"mode": "merge", "revision": "a"*32, "classes": classes, "confirmed": True}
    outputs = iter([{"revision":"a"*32,"existing":1},{"added":1,"skipped":0,"replaced":0},{"error":"stale"}])

    async def rpc(method, url, *, json):
        assert json["p_actor"] == user["id"] and url.endswith("/import_student_timetable")
        assert not json["p_classes"] or "student_id" not in json["p_classes"][0]
        return next(outputs)

    monkeypatch.setattr(timetable.db, "_scheduling_request", rpc)
    assert (await async_client.post(route, headers=staff, json=payload)).status_code == 403
    assert (await async_client.post(route, headers=owner, json={**payload,"confirmed":False})).status_code == 422
    assert (await async_client.post(route, headers=owner, json={**payload,"student_id":str(uuid4())})).status_code == 422
    assert (await async_client.get(route, headers=owner)).json()["existing"] == 1
    assert (await async_client.post(route, headers=owner, json=payload)).json()["added"] == 1
    assert (await async_client.post(route, headers=owner, json=payload)).status_code == 409
