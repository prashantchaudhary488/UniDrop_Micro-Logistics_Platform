"""
Unit tests for the verify_ocr_pipeline verification logic (Phase 3B).

These tests confirm that:
  - _check_ocr_result correctly identifies missing required tokens.
  - _check_ocr_result correctly flags forbidden tokens (mis-recognitions).
  - Previously observed incorrect OCR output ('FOLLNO.211500101') is rejected.
  - Correct OCR output passes all checks.
"""

from __future__ import annotations

import sys
import os

# verify_ocr_pipeline is a top-level script; ensure the backend directory is on sys.path.
_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _backend_dir not in sys.path:
    sys.path.insert(0, _backend_dir)

from verify_ocr_pipeline import _check_ocr_result, _REQUIRED_TOKENS, _FORBIDDEN_TOKENS


class TestCheckOcrResult:
    """Unit tests for the _check_ocr_result helper."""

    def test_correct_output_passes(self):
        """Clean correct OCR text should produce no missing or forbidden tokens."""
        good = "UNIDROP TEST AARAV SHARMA ROLL NO: 211500101 TRACKING: UD-DEMO-001"
        missing, forbidden = _check_ocr_result(good)
        assert missing == [], f"Unexpected missing tokens: {missing}"
        assert forbidden == [], f"Unexpected forbidden tokens: {forbidden}"

    def test_follno_is_forbidden(self):
        """The previously observed mis-recognition 'FOLLNO' must be flagged as forbidden."""
        bad = "UNIDROP TesT -AARAV SHARMA FOLLNO.211500101 TRACKING: UD-DEMO-001"
        missing, forbidden = _check_ocr_result(bad)
        assert "FOLLNO" in forbidden, f"FOLLNO not flagged; forbidden={forbidden}"

    def test_missing_roll_detected(self):
        """'ROLL' missing from output must be reported in missing tokens."""
        bad = "UNIDROP TEST AARAV SHARMA FOLLNO.211500101 TRACKING: UD-DEMO-001"
        missing, forbidden = _check_ocr_result(bad)
        assert "ROLL" in missing, f"ROLL not flagged as missing; missing={missing}"

    def test_missing_no_colon_detected(self):
        """'NO:' missing from output must be reported in missing tokens."""
        bad = "UNIDROP TEST AARAV SHARMA ROLL 211500101 TRACKING: UD-DEMO-001"
        missing, forbidden = _check_ocr_result(bad)
        assert "NO:" in missing, f"NO: not flagged as missing; missing={missing}"

    def test_case_insensitive_matching(self):
        """Required tokens must be found regardless of case in the OCR text."""
        mixed_case = "unidrop test aarav sharma roll no: 211500101 tracking: ud-demo-001"
        missing, forbidden = _check_ocr_result(mixed_case)
        assert missing == [], f"Case-insensitive match failed; missing={missing}"
        assert forbidden == [], f"Unexpected forbidden tokens: {forbidden}"

    def test_phase3b_reported_bad_output_is_rejected(self):
        """The exact bad OCR string reported in the Phase 3B bug report must be REJECTED."""
        # This is the actual string that caused the false PASS in the old verification script.
        reported_bad = "UNIDROP TesT -AARAV SHARMA FOLLNO.211500101 TRACKING: UD-DEMO-001"
        missing, forbidden = _check_ocr_result(reported_bad)
        is_rejected = bool(missing or forbidden)
        assert is_rejected, (
            f"Phase 3B reported bad OCR was NOT rejected.\n"
            f"  Input   : {reported_bad!r}\n"
            f"  Missing : {missing}\n"
            f"  Forbidden: {forbidden}\n"
            "The verification logic must flag this as FAIL."
        )

    def test_all_required_tokens_present(self):
        """_REQUIRED_TOKENS list must be non-empty and include critical values."""
        assert "ROLL" in _REQUIRED_TOKENS, "ROLL must be a required token"
        assert "NO:" in _REQUIRED_TOKENS, "NO: must be a required token"
        assert "211500101" in _REQUIRED_TOKENS, "Roll number must be a required token"
        assert "UD-DEMO-001" in _REQUIRED_TOKENS, "Tracking code must be a required token"

    def test_follno_in_forbidden_list(self):
        """FOLLNO must be explicitly listed as a forbidden token."""
        assert "FOLLNO" in _FORBIDDEN_TOKENS, "FOLLNO must be in _FORBIDDEN_TOKENS"
