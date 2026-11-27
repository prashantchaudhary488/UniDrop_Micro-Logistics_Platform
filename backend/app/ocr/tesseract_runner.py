"""
Tesseract OCR runner for Phase 3B.
Executes the local Tesseract binary (discovered via ``engine.is_tesseract_available``)
on a Pillow image, respecting configuration limits and timeout.
The runner returns a list of ``OCRWord`` objects and the raw concatenated text.
"""

from __future__ import annotations

import subprocess
import tempfile
import time
from typing import List, Tuple

import pytesseract
from PIL import Image

from app.core.config import settings
from .engine import get_timeout_seconds, _resolve_tesseract_path
from .exceptions import (
    OCRDisabledError,
    TesseractUnavailableError,
    OCRTimeoutError,
    OCRExecutionError,
)
from .models import OCRWord


def _run_tesseract_image(image: Image.Image) -> Tuple[str, List[OCRWord]]:
    """Run Tesseract on *image* and return raw text and per‑word metadata.

    The function writes the image to a temporary PNG file (lossless) and
    invokes ``tesseract`` with the ``tsv`` config to obtain word‑level data.
    ``pytesseract`` is used as a thin wrapper for parsing the TSV output.
    """
    if not settings.OCR_ENABLED:
        raise OCRDisabledError("OCR processing is disabled via configuration")

    resolved_cmd = _resolve_tesseract_path()
    if not resolved_cmd:
        raise TesseractUnavailableError("Tesseract executable could not be located")
    # Ensure pytesseract uses the fully-resolved path, not just 'tesseract' on PATH.
    pytesseract.pytesseract.tesseract_cmd = resolved_cmd

    timeout = get_timeout_seconds()
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp_img:
        image.save(tmp_img, format="PNG")
        tmp_path = tmp_img.name
    try:
        start = time.time()
        # ``pytesseract`` internally calls ``subprocess.run``; we enforce timeout.
        ocr_data = pytesseract.image_to_data(
            Image.open(tmp_path),
            lang=settings.OCR_LANGUAGE,
            config='--psm 6',
            output_type=pytesseract.Output.DICT,
            timeout=timeout,
        )
        elapsed = (time.time() - start) * 1000  # ms, for debugging (not returned)
    except subprocess.TimeoutExpired as exc:
        raise OCRTimeoutError(f"Tesseract OCR timed out after {timeout}s") from exc
    except pytesseract.TesseractError as exc:
        raise OCRExecutionError(f"Tesseract execution failed: {exc}") from exc
    finally:
        # Ensure the temporary file is removed.
        try:
            import os
            os.remove(tmp_path)
        except OSError:
            pass

    # Build OCRWord list from the dict output. ``text`` may contain empty strings.
    words: List[OCRWord] = []
    raw_text_parts: List[str] = []
    n = len(ocr_data.get("text", []))
    for i in range(n):
        txt = ocr_data["text"][i].strip()
        if not txt:
            continue  # Skip empty entries.
        conf = ocr_data.get("conf", [])[i]
        # Tesseract uses -1 for non‑text elements.
        confidence = float(conf) if conf != -1 else None
        bbox = (
            int(ocr_data["left"][i]),
            int(ocr_data["top"][i]),
            int(ocr_data["width"][i]),
            int(ocr_data["height"][i]),
        )
        word = OCRWord(
            text=txt,
            confidence=confidence,
            bbox_x=bbox[0],
            bbox_y=bbox[1],
            width=bbox[2],
            height=bbox[3],
        )
        words.append(word)
        raw_text_parts.append(txt)
    raw_text = " ".join(raw_text_parts)
    return raw_text, words

__all__ = ["_run_tesseract_image"]
