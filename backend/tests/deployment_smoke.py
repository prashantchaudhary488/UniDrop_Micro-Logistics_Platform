"""Run inside the network-isolated deployment image with synthetic inputs only."""
from io import BytesIO
from time import perf_counter
from urllib.request import urlopen
import json
import os
import subprocess

import cv2
import numpy as np
from PIL import Image
import pypdfium2

from app.ocr.pipeline import process_image
from app.services.timetable_scan import document_entries


def image(lines):
    canvas = np.full((340, 1450), 255, dtype=np.uint8)
    for i, line in enumerate(lines):
        cv2.putText(canvas, line, (30, 75 + i * 100), cv2.FONT_HERSHEY_SIMPLEX, 2, 0, 4, cv2.LINE_AA)
    return Image.fromarray(canvas)


def encode(picture, kind):
    stream = BytesIO()
    picture.convert("RGB").save(stream, format=kind)
    return stream.getvalue()


def text_pdf():
    content = b"BT /F1 22 Tf 30 400 Td (Monday 09:00-10:00 Mathematics) Tj ET"
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 500] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream"]
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for idx, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % idx + obj + b"\nendobj\n"
    offset = len(data)
    data += b"xref\n0 6\n0000000000 65535 f \n"
    data += b"".join(b"%010d 00000 n \n" % n for n in offsets)
    data += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % offset
    return bytes(data)


def measure(label, operation):
    started = perf_counter()
    assert operation(), label
    print(f"{label}: {perf_counter()-started:.2f}s", flush=True)


if __name__ == "__main__":
    assert os.getuid() != 0
    with urlopen(f"http://127.0.0.1:{os.environ['PORT']}/api/health", timeout=5) as response:
        assert json.load(response)["status"] == "healthy"
    assert "eng" in subprocess.check_output(["tesseract", "--list-langs"], text=True).splitlines()
    parcel = image(["SYNTHETIC PARCEL", "TRACKING UD-TEST12345", "TEST RECIPIENT"])
    for kind in ("JPEG", "PNG"):
        measure("parcel " + kind, lambda: process_image(encode(parcel, kind)).image_width > 0)
    timetable = image(["Monday", "09:00-10:00 Mathematics", "10:00-11:00 Physics"])
    for label, data in (("timetable PNG", encode(timetable, "PNG")), ("selectable PDF", text_pdf()),
                        ("scanned PDF", encode(timetable, "PDF"))):
        measure(label, lambda: any(e["subject_name"] == "Mathematics" for e in document_entries(data)))
    for metric in ("memory.peak", "memory.max"):
        print(metric, open("/sys/fs/cgroup/" + metric).read().strip())
