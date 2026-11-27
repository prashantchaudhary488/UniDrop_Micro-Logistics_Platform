"""
Unit tests for Phase 3C — Parcel Information Extraction.

Verifies:
  - Extraction from canonical label OCR output.
  - Courier identification for major logistics services.
  - Roll number extraction (both labeled and heuristic formats).
  - Indian mobile phone number normalization and extraction.
  - Tracking ID extraction across diverse courier formats.
  - Delivery address, hostel block, and room hint extraction.
  - Safe null handling for missing fields.
  - Extraction confidence vs OCR confidence distinction.
  - Robustness to OCR noise and conflicting candidate values.
"""

from __future__ import annotations

import pytest

from app.ocr.extractor import extract_parcel_info
from app.ocr.models import OCRResult, ExtractedParcelInfo


def test_extract_canonical_label_text():
    """Verify clean extraction from canonical Phase 3 synthetic label text."""
    raw = (
        "UNIDROP TEST\n"
        "AARAV SHARMA\n"
        "ROLL NO: 211500101\n"
        "TRACKING: UD-DEMO-001\n"
    )
    info = extract_parcel_info(raw)

    assert info.recipient_name == "Aarav Sharma"
    assert info.roll_number == "211500101"
    assert info.tracking_id == "UD-DEMO-001"
    assert info.courier_company is None
    assert info.raw_text == raw
    assert info.ocr_confidence is None  # not passed with plain string
    assert info.extraction_confidence > 0.70
    assert "roll_number" in info.field_confidences
    assert "recipient_name" in info.field_confidences
    assert "tracking_id" in info.field_confidences


def test_extract_from_ocr_result_object():
    """Verify extraction accepts OCRResult and preserves OCR confidence."""
    ocr_res = OCRResult(
        raw_text="AARAV SHARMA\nROLL NO: 211500101\nTRACKING: UD-DEMO-001",
        overall_confidence=94.2,
        words=[],
        image_width=1200,
        image_height=500,
        processing_time_ms=310.5,
        preprocessing_steps=["grayscale"],
        warnings=[],
        ocr_language="eng",
    )
    info = extract_parcel_info(ocr_res)

    assert info.recipient_name == "Aarav Sharma"
    assert info.roll_number == "211500101"
    assert info.tracking_id == "UD-DEMO-001"
    assert info.ocr_confidence == 94.2
    assert 0.0 <= info.extraction_confidence <= 1.0


def test_courier_detection_variants():
    """Test identification of various Indian and international courier providers."""
    couriers_to_test = [
        ("Delivered by Blue Dart Express Limited", "Blue Dart"),
        ("Delhivery Surface AWB: 987654321012", "Delhivery"),
        ("DTDC Courier & Cargo Consignment", "DTDC"),
        ("Shipped via Amazon Logistics ATS", "Amazon"),
        ("Ekart Logistics Hub", "Ekart"),
        ("India Post Speed Post Article", "India Post"),
        ("Shadowfax Technologies Private Limited", "Shadowfax"),
        ("Xpressbees Logistics Parcel", "Xpressbees"),
        ("DHL Express Worldwide", "DHL"),
        ("FedEx Priority Overnight", "FedEx"),
        ("Shipped by UniDrop Express", "UniDrop Express"),
    ]
    for text, expected in couriers_to_test:
        info = extract_parcel_info(text)
        assert info.courier_company == expected, f"Failed courier match for: '{text}'"


def test_phone_number_extraction_and_normalization():
    """Verify phone numbers in different formats normalize to 10-digit standard."""
    test_cases = [
        ("Ph: +91 98765 43210", "9876543210"),
        ("Contact: 98765-43210", "9876543210"),
        ("Mobile: 09876543210", "9876543210"),
        ("Student Ph: 919876543210", "9876543210"),
        ("Phone: TEST-PHONE-101", "TEST-PHONE-101"),
    ]
    for text, expected in test_cases:
        info = extract_parcel_info(text)
        assert info.phone_number == expected, f"Expected {expected} from '{text}', got {info.phone_number}"


def test_tracking_id_formats():
    """Test tracking extraction across various common formats."""
    test_cases = [
        ("Consignment No: UD-DEMO-999", "UD-DEMO-999"),
        ("AWB: DELHIVERY12345678", "DELHIVERY12345678"),
        ("Tracking #: TBA987654321000", "TBA987654321000"),
        ("Waybill: 441299831", "441299831"),
    ]
    for text, expected in test_cases:
        info = extract_parcel_info(text)
        assert info.tracking_id == expected, f"Failed tracking match for: '{text}'"


def test_address_hostel_and_room_extraction():
    """Verify extraction of campus address, hostel name, and room number."""
    raw = (
        "TO: DIYA SINGH\n"
        "ROLL NO: 211500102\n"
        "Hostel Block C (Girls), Room 102\n"
        "GLA University, Mathura - 281406\n"
    )
    info = extract_parcel_info(raw)

    assert info.recipient_name == "Diya Singh"
    assert info.roll_number == "211500102"
    assert info.hostel_hint is not None
    assert "Block C" in info.hostel_hint
    assert info.room_hint == "102"
    assert "Hostel Block C" in str(info.delivery_address)


def test_missing_fields_return_none():
    """Verify that unavailable fields return None without inventing false values."""
    minimal_text = "UNKNOWN PARCEL PACKAGE"
    info = extract_parcel_info(minimal_text)

    assert info.recipient_name is None
    assert info.roll_number is None
    assert info.phone_number is None
    assert info.tracking_id is None
    assert info.courier_company is None
    assert info.delivery_address is None
    assert info.hostel_hint is None
    assert info.room_hint is None
    assert info.extraction_confidence == 0.0


def test_ocr_noise_and_conflicting_roll_numbers():
    """Verify handling of OCR noise and detection of conflicting roll numbers."""
    noisy_text = (
        "UNIDROP TEST\n"
        "-AARAV SHARMA\n"
        "ROLL NO: 211500101\n"
        "Roll No: 211500199\n"
        "TRACKING: UD-DEMO-001\n"
    )
    info = extract_parcel_info(noisy_text)

    assert info.recipient_name == "Aarav Sharma"
    assert info.roll_number in ["211500101", "211500199"]
    # Should flag a warning for multiple roll numbers
    assert len(info.warnings) > 0
    assert any("Multiple roll numbers" in w for w in info.warnings)


def test_single_line_ocr_field_boundaries_and_address_regression():
    """Regression test for Phase 3G observed extraction bugs on single-line OCR output."""
    single_line_ocr = (
        "UNIDROP TEST AARAV SHARMA ROLL NO: 211500101 "
        "HOSTEL BLOCK A ROOM B-200 TRACKING: UD-DEMO-001"
    )
    info = extract_parcel_info(single_line_ocr)

    assert info.recipient_name == "Aarav Sharma"
    assert info.courier_company is None
    assert info.roll_number == "211500101"
    assert info.tracking_id == "UD-DEMO-001"
    assert info.hostel_hint == "HOSTEL BLOCK A" or "Block A" in (info.hostel_hint or "")
    assert info.room_hint == "B-200"
    assert info.delivery_address is not None
    assert "Block A" in info.delivery_address
    assert "B-200" in info.delivery_address
