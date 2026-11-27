"""
Integration tests for the full OCR pipeline (Phase 3B).
These tests exercise ``process_image`` on deterministic synthetic label
images using the real local Tesseract binary.  They verify that the OCR
output contains the expected tokens and that confidence values are produced.

Canonical label: 1200×500 px, Arial 42pt (matches Phase 3A verification approach).
Degraded label:  800×400 px, default Pillow bitmap font (retained for regression).
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.ocr.pipeline import process_image
from app.ocr.exceptions import (
    OCRDisabledError,
    TesseractUnavailableError,
    OCRTimeoutError,
    EmptyImageError,
)

# ---------------------------------------------------------------------------
# Shared label text – do NOT change without updating the verification script.
# ---------------------------------------------------------------------------
_LABEL_LINES = [
    "UNIDROP TEST",
    "AARAV SHARMA",
    "ROLL NO: 211500101",
    "TRACKING: UD-DEMO-001",
]


def _make_canonical_label_image() -> tuple[bytes, list[str]]:
    """1200×500 px, Arial 42 pt – same approach used in verify_ocr_environment.py.

    Returns PNG bytes and the list of expected text lines.
    """
    img = Image.new("RGB", (1200, 500), "white")
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    if font_path.exists():
        font = ImageFont.truetype(str(font_path), 42)
    else:
        # Fallback for non-Windows CI: use DejaVu or default.
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 42)
        except OSError:
            font = ImageFont.load_default()
    draw = ImageDraw.Draw(img)
    draw.multiline_text((50, 40), "\n".join(_LABEL_LINES), font=font, fill="black", spacing=15)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), _LABEL_LINES


def _make_degraded_label_image() -> tuple[bytes, list[str]]:
    """800×400 px, Pillow default bitmap font – deliberately difficult for OCR.

    Retained as a regression fixture to document known OCR limitations on
    low-quality synthetic images.  The test only asserts that the pipeline
    runs without error (not that all tokens are found).
    """
    img = Image.new("RGB", (800, 400), "white")
    draw = ImageDraw.Draw(img)
    y = 10
    for line in _LABEL_LINES:
        draw.text((10, y), line, fill="black")
        y += 30
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), _LABEL_LINES


# ---------------------------------------------------------------------------
# Primary integration test – uses canonical high-quality image.
# ---------------------------------------------------------------------------

def test_full_ocr_pipeline():
    """All tokens from the canonical label must appear in the OCR output."""
    img_bytes, expected_lines = _make_canonical_label_image()
    result = process_image(img_bytes)
    # The raw text should contain all expected tokens (case-insensitive).
    raw = result.raw_text.lower()
    for line in expected_lines:
        for token in line.lower().split():
            assert token in raw, f"Token '{token}' missing from OCR output: {repr(result.raw_text)}"
    # Ensure at least one word has a confidence score.
    confidences = [w.confidence for w in result.words if w.confidence is not None]
    assert confidences, "No confidence scores were reported"
    # Overall confidence should be a float between 0 and 100.
    assert 0 <= (result.overall_confidence or 0) <= 100


def test_ocr_pipeline_confidence_range():
    """Overall confidence must be within the valid [0, 100] range."""
    img_bytes, _ = _make_canonical_label_image()
    result = process_image(img_bytes)
    if result.overall_confidence is not None:
        assert 0.0 <= result.overall_confidence <= 100.0, (
            f"Confidence {result.overall_confidence} out of range [0, 100]"
        )


def test_ocr_pipeline_bounding_boxes():
    """Every OCRWord with a reported confidence must have non-negative bbox dimensions."""
    img_bytes, _ = _make_canonical_label_image()
    result = process_image(img_bytes)
    assert result.words, "OCR produced no words at all"
    for word in result.words:
        assert word.width >= 0, f"Negative bbox width for word '{word.text}'"
        assert word.height >= 0, f"Negative bbox height for word '{word.text}'"
        assert word.bbox_x >= 0, f"Negative bbox_x for word '{word.text}'"
        assert word.bbox_y >= 0, f"Negative bbox_y for word '{word.text}'"


def test_ocr_result_has_preprocessing_steps():
    """The result must record which preprocessing steps were applied."""
    img_bytes, _ = _make_canonical_label_image()
    result = process_image(img_bytes)
    assert isinstance(result.preprocessing_steps, list)
    assert len(result.preprocessing_steps) > 0, "No preprocessing steps were recorded"


def test_ocr_result_processing_time_positive():
    """Processing time must be a positive number of milliseconds."""
    img_bytes, _ = _make_canonical_label_image()
    result = process_image(img_bytes)
    assert result.processing_time_ms > 0, "Processing time should be positive"


# ---------------------------------------------------------------------------
# Degraded image regression test – documents known OCR difficulty.
# ---------------------------------------------------------------------------

def test_degraded_label_pipeline_runs_without_error():
    """The pipeline must complete without raising for a low-quality image.

    Does NOT assert that all tokens are found – the small default-font image
    is intentionally difficult (confidence ~50), and 'ROLL NO' is known to be
    mis-recognized as 'FOLLNO' on the 800×400 default-font fixture.
    """
    img_bytes, _ = _make_degraded_label_image()
    result = process_image(img_bytes)
    # Should always produce at least raw text and a list (possibly empty) of words.
    assert isinstance(result.raw_text, str)
    assert isinstance(result.words, list)
    assert isinstance(result.processing_time_ms, float)


# ---------------------------------------------------------------------------
# Error-path / edge-case tests.
# ---------------------------------------------------------------------------

def test_empty_image_bytes_raises():
    """process_image must raise for empty byte input."""
    from app.ocr.exceptions import EmptyImageError
    with pytest.raises(EmptyImageError):
        process_image(b"")


def test_corrupted_image_bytes_raises():
    """process_image must raise for bytes that are not a valid image."""
    from app.ocr.exceptions import CorruptedImageError
    with pytest.raises(CorruptedImageError):
        process_image(b"not an image at all")


def test_ocr_disabled_raises(monkeypatch):
    """When OCR_ENABLED is False, OCRDisabledError must be raised."""
    img_bytes, _ = _make_canonical_label_image()
    # Monkeypatch settings and the check inside tesseract_runner
    import app.ocr.tesseract_runner as runner_mod
    import app.core.config as cfg_mod
    original = cfg_mod.settings.OCR_ENABLED
    try:
        cfg_mod.settings.OCR_ENABLED = False
        with pytest.raises(OCRDisabledError):
            process_image(img_bytes)
    finally:
        cfg_mod.settings.OCR_ENABLED = original


def test_missing_tesseract_raises(monkeypatch):
    """When Tesseract cannot be found, TesseractUnavailableError must be raised."""
    img_bytes, _ = _make_canonical_label_image()
    import app.ocr.tesseract_runner as runner_mod
    # Patch _resolve_tesseract_path to return empty string (not found)
    monkeypatch.setattr(runner_mod, "_resolve_tesseract_path", lambda: "")
    with pytest.raises(TesseractUnavailableError):
        process_image(img_bytes)


def test_ocr_timeout_raises(monkeypatch):
    """A timeout during Tesseract execution must raise OCRTimeoutError."""
    import subprocess
    import app.ocr.tesseract_runner as runner_mod
    img_bytes, _ = _make_canonical_label_image()

    def _raise_timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="tesseract", timeout=1)

    monkeypatch.setattr(runner_mod.pytesseract, "image_to_data", _raise_timeout)
    with pytest.raises(OCRTimeoutError):
        process_image(img_bytes)


def test_empty_ocr_output_produces_empty_text(monkeypatch):
    """When Tesseract returns no text, raw_text must be empty string, not an error."""
    import app.ocr.tesseract_runner as runner_mod
    img_bytes, _ = _make_canonical_label_image()

    def _empty_ocr(*args, **kwargs):
        return {"text": [], "conf": [], "left": [], "top": [], "width": [], "height": []}

    monkeypatch.setattr(runner_mod.pytesseract, "image_to_data", _empty_ocr)
    result = process_image(img_bytes)
    assert result.raw_text == ""
    assert result.words == []
    assert result.overall_confidence is None


def test_temp_file_cleanup(monkeypatch, tmp_path):
    """Temporary PNG written during OCR must be removed after processing."""
    import os
    import app.ocr.tesseract_runner as runner_mod
    created_tmp = []

    original_ntf = runner_mod.tempfile.NamedTemporaryFile

    class _CaptureTmpFile:
        def __init__(self, **kwargs):
            self._ntf = original_ntf(**kwargs)
            created_tmp.append(self._ntf.name)

        def __enter__(self):
            return self._ntf.__enter__()

        def __exit__(self, *a):
            return self._ntf.__exit__(*a)

    monkeypatch.setattr(runner_mod.tempfile, "NamedTemporaryFile", _CaptureTmpFile)
    img_bytes, _ = _make_canonical_label_image()
    process_image(img_bytes)
    for path in created_tmp:
        assert not os.path.exists(path), f"Temp file not cleaned up: {path}"
