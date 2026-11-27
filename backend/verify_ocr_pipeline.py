"""
Verification script for the Phase 3B OCR pipeline.

Runs deterministic synthetic test images through the full validation,
pre-processing and Tesseract OCR pipeline and prints a concise report.

Exit code 0: all required checks passed.
Exit code 1: one or more required checks failed.

Required canonical values (whitespace/case-normalised for comparison):
  - UNIDROP TEST
  - AARAV SHARMA
  - ROLL NO: 211500101   <-- specifically checking 'ROLL' not 'FOLL'
  - TRACKING: UD-DEMO-001

Incorrect alternatives that must be REJECTED:
  - FOLLNO  (mis-recognition of 'ROLL NO:')
  - FOLL    (partial mis-recognition)
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from app.ocr.pipeline import process_image


# ---------------------------------------------------------------------------
# Canonical expected values – do not alter without updating tests.
# ---------------------------------------------------------------------------
_REQUIRED_TOKENS = [
    "UNIDROP",
    "TEST",
    "AARAV",
    "SHARMA",
    "ROLL",        # Must be 'ROLL', not 'FOLL'
    "NO:",
    "211500101",
    "TRACKING:",
    "UD-DEMO-001",
]

# Tokens whose presence indicates an incorrect OCR result that must FAIL.
_FORBIDDEN_TOKENS = [
    "FOLLNO",   # merged mis-recognition of 'ROLL NO:'
    "FOLL",     # partial mis-recognition
]

_LABEL_LINES = [
    "UNIDROP TEST",
    "AARAV SHARMA",
    "ROLL NO: 211500101",
    "TRACKING: UD-DEMO-001",
]


def _create_canonical_label() -> bytes:
    """1200×500 px, Arial 42 pt – same approach as verify_ocr_environment.py."""
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO

    img = Image.new("RGB", (1200, 500), "white")
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    if font_path.exists():
        font = ImageFont.truetype(str(font_path), 42)
    else:
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 42)
        except OSError:
            font = ImageFont.load_default()
    draw = ImageDraw.Draw(img)
    draw.multiline_text((50, 40), "\n".join(_LABEL_LINES), font=font, fill="black", spacing=15)
    bio = BytesIO()
    img.save(bio, format="PNG")
    return bio.getvalue()


def _create_rotated_label() -> bytes:
    """Same canonical content, slightly rotated to test deskew robustness."""
    from PIL import Image, ImageDraw, ImageFont
    from io import BytesIO

    img = Image.new("RGB", (1200, 500), "white")
    font_path = Path("C:/Windows/Fonts/arial.ttf")
    if font_path.exists():
        font = ImageFont.truetype(str(font_path), 42)
    else:
        try:
            font = ImageFont.truetype("DejaVuSans.ttf", 42)
        except OSError:
            font = ImageFont.load_default()
    draw = ImageDraw.Draw(img)
    draw.multiline_text((50, 40), "\n".join(_LABEL_LINES), font=font, fill="black", spacing=15)
    img = img.rotate(2, expand=False, fillcolor=(255, 255, 255))
    bio = BytesIO()
    img.save(bio, format="PNG")
    return bio.getvalue()


def _check_ocr_result(raw_text: str) -> tuple[list[str], list[str]]:
    """Return (missing_required, forbidden_found).

    Comparison is performed on the upper-cased, whitespace-normalised text.
    """
    normalised = " ".join(raw_text.upper().split())
    missing = [tok for tok in _REQUIRED_TOKENS if tok not in normalised]
    forbidden = [tok for tok in _FORBIDDEN_TOKENS if tok in normalised]
    return missing, forbidden


def _run_one_test(name: str, img_bytes: bytes) -> bool:
    """Run a single OCR test and print a detailed result line.

    Returns True iff all required tokens are present and no forbidden tokens
    appear in the recognised text.
    """
    try:
        t0 = time.time()
        result = process_image(img_bytes)
        elapsed = (time.time() - t0) * 1000

        conf_str = f"{result.overall_confidence:.1f}" if result.overall_confidence is not None else "N/A"
        missing, forbidden = _check_ocr_result(result.raw_text)

        if missing or forbidden:
            print(f"[FAIL] {name} – time {elapsed:.1f} ms, confidence {conf_str}")
            print(f"  Extracted : {result.raw_text!r}")
            if missing:
                print(f"  Missing   : {missing}")
            if forbidden:
                print(f"  Forbidden : {forbidden} (incorrect OCR substitution detected)")
            return False
        else:
            print(f"[PASS] {name} – time {elapsed:.1f} ms, confidence {conf_str}")
            print(f"  Extracted : {result.raw_text!r}")
            return True

    except Exception as exc:
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        return False


def verify_rejection_of_incorrect_output() -> bool:
    """Deterministic unit-style check: previously observed incorrect OCR output
    ('FOLLNO.211500101') must be rejected by _check_ocr_result.

    Returns True iff the verification correctly produces FAIL for bad input.
    """
    # Simulate the actual bad OCR output reported in the Phase 3B bug report.
    bad_text = "UNIDROP TesT -AARAV SHARMA FOLLNO.211500101 TRACKING: UD-DEMO-001"
    missing, forbidden = _check_ocr_result(bad_text)
    correctly_rejected = bool(missing or forbidden)
    if correctly_rejected:
        print("[PASS] rejection_of_incorrect_output – bad OCR correctly detected as FAIL")
        print(f"  Bad input : {bad_text!r}")
        print(f"  Missing   : {missing}")
        print(f"  Forbidden : {forbidden}")
    else:
        print("[FAIL] rejection_of_incorrect_output – bad OCR was NOT rejected (verification logic is broken)")
        print(f"  Bad input : {bad_text!r}")
    return correctly_rejected


def main() -> int:
    tests = [
        ("clean_canonical_label",   _create_canonical_label()),
        ("rotated_canonical_label", _create_rotated_label()),
    ]

    results: list[bool] = []

    # First: verify that our checking logic correctly rejects known-bad output.
    results.append(verify_rejection_of_incorrect_output())
    print()

    # Then run the actual OCR pipeline tests.
    for name, data in tests:
        passed = _run_one_test(name, data)
        results.append(passed)
        print()

    total = len(results)
    passed_count = sum(results)
    print(f"RESULT: {passed_count}/{total} checks passed")
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
