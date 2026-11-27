"""
OCR pipeline orchestrator for Phase 3B.
Provides a single callable ``process_image`` that validates, preprocesses,
executes Tesseract OCR and returns a fully populated ``OCRResult`` model.
No FastAPI endpoint is created – this function can be imported by later
services or by the verification script.
"""

from __future__ import annotations

import time
from typing import List

from app.ocr.image_validator import validate_image
from app.ocr.preprocessing import preprocess_image
from app.ocr.tesseract_runner import _run_tesseract_image
from app.ocr.models import OCRResult, OCRWord
from app.core.config import settings


def _calculate_overall_confidence(words: List[OCRWord]) -> float | None:
    confidences = [w.confidence for w in words if w.confidence is not None]
    if not confidences:
        return None
    return sum(confidences) / len(confidences)


def process_image(image_bytes: bytes) -> OCRResult:
    """Validate, preprocess and OCR an image.

    Returns a populated :class:`OCRResult`.  All non‑fatal problems are
    collected in the ``warnings`` list; fatal conditions raise an
    ``OCRException`` subclass defined in ``exceptions.py``.
    """
    start_ms = time.time() * 1000
    # 1️⃣ Validation – may raise one of the defined exceptions.
    pil_img = validate_image(image_bytes)

    # 2️⃣ Preprocessing – returns a possibly transformed PIL image, list of steps, and warnings.
    pre_img, steps, warnings = preprocess_image(pil_img)

    # 3️⃣ OCR execution – may raise OCRDisabledError, TesseractUnavailableError, OCRTimeoutError, OCRExecutionError.
    raw_text, words = _run_tesseract_image(pre_img)

    overall_conf = _calculate_overall_confidence(words)
    end_ms = time.time() * 1000

    result = OCRResult(
        raw_text=raw_text,
        overall_confidence=overall_conf,
        words=words,
        image_width=pre_img.width,
        image_height=pre_img.height,
        processing_time_ms=end_ms - start_ms,
        preprocessing_steps=steps,
        warnings=warnings,
        ocr_language=settings.OCR_LANGUAGE,
    )
    return result
