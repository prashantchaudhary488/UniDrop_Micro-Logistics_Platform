"""Local timetable extraction. Input and output stay on the host."""
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from collections import defaultdict

import cv2
import numpy as np
from PIL import Image

from app.ocr.exceptions import OCRTimeoutError
from app.ocr.tesseract_runner import _run_tesseract_image

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 4_000_000
DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
DAY = re.compile(r"\b(" + "|".join(f"{d}|{d[:3]}" for d in DAYS) + r")\b", re.I)
CLOCK = r"(?:[01]?\d|2[0-3])[:.][0-5]\d\s*(?:[ap]m)?"
SLOT = re.compile(rf"(?<!\d)({CLOCK})\s*(?:[-â€“â€”]|\bto\b)\s*({CLOCK})(?!\d)", re.I)
BREAK = re.compile(r"^(?:lunch(?: break)?|break|free(?: period)?|recess|no class|[-â€“â€”])$", re.I)


def weekday(value):
    match = DAY.fullmatch(value.strip().rstrip("."))
    return next((n for n, day in enumerate(DAYS, 1) if match and day.startswith(match[0][:3].lower())), None)


def clock(value):
    match = re.fullmatch(r"(\d+)[:.](\d+)(?:\s*([ap]m))?", value.strip().lower())
    hour, minute = map(int, match.group(1, 2))
    meridiem = match[3]
    if meridiem:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if meridiem == "pm" else 0)
    return f"{hour:02}:{minute:02}"


def entry(day, slot, label):
    label = label.strip(" |;:-")
    if not label or BREAK.fullmatch(label):
        return None
    parts = re.split(r"\s*;\s*", label, maxsplit=2)
    start, end = (map(clock, slot.groups()) if slot else (None, None))
    warnings = []
    if not day:
        warnings.append("Check the weekday.")
    if not start or not end or end <= start:
        warnings.append("Check the time range.")
    return dict(day_of_week=day, start_time=start, end_time=end, subject_name=parts[0][:120],
                room_or_lab=parts[1][:100] if len(parts)>1 else None,
                faculty_name=parts[2][:100] if len(parts)>2 else None,
                review_status="incomplete" if warnings else "review", warnings=warnings)


def extract_rows(rows):
    if not rows:
        return []
    header = rows[0]
    column_days = [weekday(cell) for cell in header]
    column_slots = [SLOT.search(cell) for cell in header]
    found = []
    if len(header)>1 and (any(column_days[1:]) or any(column_slots[1:])):
        for row in rows[1:]:
            for i, cell in enumerate(row[1:len(header)], 1):
                day = column_days[i] or weekday(row[0])
                slot = column_slots[i] or SLOT.search(row[0])
                if day or slot:
                    found.append(entry(day, slot, cell))
    else:
        day = None
        for row in rows:
            line = " ".join(row).strip()
            day_match = DAY.match(line)
            if day_match:
                day = weekday(day_match[0])
                line = line[day_match.end():].strip(" :.-")
            slot = SLOT.search(line)
            if slot:
                found.append(entry(day, slot, line[:slot.start()] + line[slot.end():]))
            elif day_match and line:
                found.append(entry(day, None, line))
    return [item for item in found if item][:100]


def text_rows(text):
    return [re.split(r"\s*\|\s*|\t+| {2,}", line.strip()) for line in text.splitlines() if line.strip()]


def image_rows(image):
    gray = np.asarray(image.convert("L"))
    gray = cv2.medianBlur(gray, 3)
    ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV | cv2.THRESH_OTSU)[1]
    h, w = ink.shape
    axes = []
    for kernel, axis, span in [((max(10,w//5),1),1,w), ((1,max(10,h//5)),0,h)]:
        lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT,kernel))
        hits = np.flatnonzero((lines > 0).sum(axis=axis) > span * 0.45)
        groups = np.split(hits, np.where(np.diff(hits)>1)[0]+1)
        axes.append([int(group.mean()) for group in groups if len(group)])
    try:
        _, words = _run_tesseract_image(Image.fromarray(255 - ink))
    except RuntimeError as exc:
        if str(exc) == "Tesseract process timeout":
            raise OCRTimeoutError("Timetable OCR timed out") from None
        raise
    ys, xs = axes
    if 3 <= len(xs) <= 20 and 3 <= len(ys) <= 40:
        cells = [[[] for _ in xs[1:]] for _ in ys[1:]]
        for word in words:
            i = np.searchsorted(ys, word.bbox_y + word.height/2)-1
            j = np.searchsorted(xs, word.bbox_x + word.width/2)-1
            if 0 <= i < len(cells) and 0 <= j < len(cells[i]):
                cells[i][j].append(word.text)
        grid = [[" ".join(cell) for cell in row] for row in cells]
        if extract_rows(grid):
            return grid
    lines = defaultdict(list)
    for word in sorted(words, key=lambda word: word.bbox_y + word.height/2):
        center = word.bbox_y + word.height/2
        key = next((key for key in lines if abs(center-key) <= max(3,word.height/2)), center)
        lines[key].append(word)
    return [[" ".join(word.text for word in sorted(row,key=lambda word:word.bbox_x))] for row in lines.values()]


def document_entries(data):
    if len(data)>MAX_BYTES:
        raise ValueError("File exceeds the upload limit")
    if data.startswith(b"%PDF-"):
        # Native PDF parsing runs in a disposable child. No forms or actions are initialized.
        worker = Path(__file__).with_name("timetable_pdf.py")
        environment = {key: os.environ[key] for key in ("SystemRoot", "WINDIR") if key in os.environ}
        result = subprocess.run([sys.executable, "-I", str(worker)], input=data, env=environment,
                                capture_output=True, timeout=15, check=True)
        import json
        import base64
        entries = []
        for page in json.loads(result.stdout):
            parsed = extract_rows(text_rows(page["text"]))
            if not parsed and page.get("image"):
                with Image.open(BytesIO(base64.b64decode(page["image"]))) as image:
                    parsed = extract_rows(image_rows(image))
            entries.extend(parsed)
        return entries[:100]
    with Image.open(BytesIO(data)) as image:
        if image.format not in ("JPEG","PNG") or image.width*image.height>MAX_PIXELS or getattr(image,"n_frames",1)!=1:
            raise ValueError("Unsupported image")
        from PIL import ImageOps
        return extract_rows(image_rows(ImageOps.exif_transpose(image)))
