"""
Unit and integration tests for Phase 3D — Intelligent Student Matching.

Verifies:
  - Exact roll number matching.
  - Exact normalized phone matching.
  - Fuzzy recipient name matching via RapidFuzz.
  - Supporting evidence from hostel block and room numbers.
  - Ambiguous-match detection for duplicate/close names.
  - No-match handling when threshold is not reached.
  - Conflict resolution when extracted roll number mismatches name.
  - Explainable candidate score breakdowns and human-readable reasons.
  - Mandatory manual confirmation enforcement (requires_confirmation=True).
  - Integration with the read-only student directory abstraction.
"""

from __future__ import annotations

import pytest

from app.ocr.models import ExtractedParcelInfo
from app.ocr.student_matcher import (
    compute_student_candidate_score,
    match_student_with_directory,
    match_student,
)

# ---------------------------------------------------------------------------
# Synthetic Student Directory for Isolated Testing
# ---------------------------------------------------------------------------
_MOCK_STUDENTS = [
    {
        "id": "stu-uuid-001",
        "roll_number": "211500101",
        "full_name": "Aarav Sharma",
        "email": "aarav.sharma@example.com",
        "phone": "+91 9876543210",
        "department": "Computer Science & Engineering",
        "course": "B.Tech CSE",
        "hostel_name": "Hostel Block A (Boys)",
        "room_number": "B-200",
    },
    {
        "id": "stu-uuid-002",
        "roll_number": "211500102",
        "full_name": "Diya Singh",
        "email": "diya.singh@example.com",
        "phone": "+91 9876543211",
        "department": "Electronics & Communication",
        "course": "B.Tech ECE",
        "hostel_name": "Hostel Block C (Girls)",
        "room_number": "102",
    },
    {
        "id": "stu-uuid-003",
        "roll_number": "211500103",
        "full_name": "Rohan Verma",
        "email": "rohan.v1@example.com",
        "phone": "+91 9876543212",
        "department": "Mechanical Engineering",
        "course": "B.Tech ME",
        "hostel_name": "Hostel Block B (Boys)",
        "room_number": "301",
    },
    {
        "id": "stu-uuid-004",
        "roll_number": "211500104",
        "full_name": "Rohan Verma",
        "email": "rohan.v2@example.com",
        "phone": "+91 9876543213",
        "department": "Civil Engineering",
        "course": "B.Tech CE",
        "hostel_name": "Hostel Block A (Boys)",
        "room_number": "105",
    },
]


def test_exact_roll_number_matching():
    """Verify that exact roll number match yields high composite score and correct student."""
    parcel = ExtractedParcelInfo(
        recipient_name="Aarav Sharma",
        roll_number="211500101",
        raw_text="AARAV SHARMA\nROLL: 211500101",
    )
    result = match_student_with_directory(parcel, _MOCK_STUDENTS)

    assert result.status == "matched"
    assert result.requires_confirmation is True
    assert result.best_match is not None
    assert result.best_match.roll_number == "211500101"
    assert result.best_match.student_id == "stu-uuid-001"
    assert result.best_match.score >= 90.0
    assert result.best_match.score_breakdown.roll_score == 100.0
    assert any("Exact roll number match" in r for r in result.best_match.score_breakdown.match_reasons)


def test_exact_phone_matching():
    """Verify phone match produces a confident candidate when roll number is missing."""
    parcel = ExtractedParcelInfo(
        phone_number="9876543211",
        raw_text="Ph: 9876543211",
    )
    result = match_student_with_directory(parcel, _MOCK_STUDENTS)

    assert result.status == "matched"
    assert result.requires_confirmation is True
    assert result.best_match is not None
    assert result.best_match.roll_number == "211500102"
    assert result.best_match.score_breakdown.phone_score == 100.0


def test_fuzzy_name_matching_with_typo():
    """Verify RapidFuzz correctly matches name with minor spelling mistake."""
    parcel = ExtractedParcelInfo(
        recipient_name="Arav Shrma",  # intentional typos: Arav instead of Aarav, Shrma instead of Sharma
        raw_text="TO: ARAV SHRMA",
    )
    result = match_student_with_directory(parcel, _MOCK_STUDENTS)

    assert len(result.candidates) > 0
    top = result.candidates[0]
    assert top.roll_number == "211500101"
    assert top.score_breakdown.name_score >= 80.0
    assert result.requires_confirmation is True


def test_supporting_evidence_boosts_score():
    """Verify hostel block and room number hints boost candidate confidence."""
    # Match with name only
    parcel_name_only = ExtractedParcelInfo(
        recipient_name="Diya Singh",
        raw_text="DIYA SINGH",
    )
    res1 = match_student_with_directory(parcel_name_only, _MOCK_STUDENTS)
    score_without_evidence = res1.candidates[0].score

    # Match with name + hostel + room
    parcel_with_evidence = ExtractedParcelInfo(
        recipient_name="Diya Singh",
        hostel_hint="Hostel Block C (Girls)",
        room_hint="102",
        raw_text="DIYA SINGH\nHostel Block C (Girls) Room 102",
    )
    res2 = match_student_with_directory(parcel_with_evidence, _MOCK_STUDENTS)
    score_with_evidence = res2.candidates[0].score

    assert score_with_evidence > score_without_evidence
    assert res2.best_match is not None
    assert res2.best_match.score_breakdown.hostel_score == 100.0
    assert res2.best_match.score_breakdown.room_score == 100.0


def test_ambiguous_match_detection_for_duplicate_names():
    """Verify duplicate names without distinguishing identifiers trigger ambiguous status."""
    # Two students named 'Rohan Verma' exist in the directory (stu-uuid-003 and stu-uuid-004)
    parcel = ExtractedParcelInfo(
        recipient_name="Rohan Verma",
        raw_text="ROHAN VERMA",
    )
    result = match_student_with_directory(parcel, _MOCK_STUDENTS)

    assert result.status == "ambiguous"
    assert result.is_ambiguous is True
    assert result.requires_confirmation is True
    assert len(result.candidates) >= 2
    # The two Rohan Vermas should have identical scores
    assert abs(result.candidates[0].score - result.candidates[1].score) < 1.0


def test_no_match_scenario():
    """Verify unmatchable parcel returns no_match status without false assignments."""
    parcel = ExtractedParcelInfo(
        recipient_name="Unknown Unregistered Person",
        roll_number="999999999",
        raw_text="UNKNOWN UNREGISTERED PERSON\nROLL: 999999999",
    )
    result = match_student_with_directory(parcel, _MOCK_STUDENTS)

    assert result.status == "no_match"
    assert result.best_match is None
    assert result.is_ambiguous is False
    assert result.requires_confirmation is True


def test_conflicting_identifiers_penalize_score():
    """Verify that a conflicting roll number prevents false matching even if name matches."""
    # Name is 'Aarav Sharma', but roll number belongs to Diya Singh ('211500102')
    parcel = ExtractedParcelInfo(
        recipient_name="Aarav Sharma",
        roll_number="211500102",
        raw_text="AARAV SHARMA\nROLL NO: 211500102",
    )
    score_aarav, breakdown_aarav = compute_student_candidate_score(parcel, _MOCK_STUDENTS[0])
    # For Aarav (roll number 211500101 != 211500102), score must be heavily penalized
    assert score_aarav <= 30.0
    assert any("Conflicting roll number" in r for r in breakdown_aarav.match_reasons)


def test_mandatory_manual_confirmation_flag():
    """Verify that requires_confirmation is strictly True on every possible result."""
    parcels = [
        ExtractedParcelInfo(recipient_name="Aarav Sharma", roll_number="211500101", raw_text="..."),
        ExtractedParcelInfo(recipient_name="Diya Singh", raw_text="..."),
        ExtractedParcelInfo(raw_text="UNKNOWN"),
    ]
    for p in parcels:
        res = match_student_with_directory(p, _MOCK_STUDENTS)
        assert res.requires_confirmation is True, "requires_confirmation must always be True"


@pytest.mark.asyncio
async def test_async_matching_with_mock_database():
    """Verify async matching against the application's Supabase database client abstraction."""
    parcel = ExtractedParcelInfo(
        recipient_name="Aarav Sharma",
        roll_number="211500101",
        raw_text="AARAV SHARMA\nROLL NO: 211500101",
    )
    result = await match_student(parcel)

    assert result.requires_confirmation is True
    assert result.status == "matched"
    assert result.best_match is not None
    assert result.best_match.roll_number == "211500101"
    assert result.best_match.full_name == "Aarav Sharma"


def test_noisy_recipient_name_does_not_get_100_percent_similarity():
    """Regression test: extra noisy tokens like 'Roll No' must not yield 100% name similarity."""
    parcel = ExtractedParcelInfo(
        recipient_name="Aarav Sharma Roll No",
        raw_text="Aarav Sharma Roll No",
    )
    _, breakdown = compute_student_candidate_score(parcel, _MOCK_STUDENTS[0])
    assert breakdown.name_score < 90.0
