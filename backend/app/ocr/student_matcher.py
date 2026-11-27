"""
Phase 3D — Intelligent Student Matching.

Matches extracted parcel information against the campus student directory:
  - Exact roll number matching
  - Exact normalized phone matching
  - Fuzzy recipient name matching (RapidFuzz)
  - Hostel and room number supporting evidence
  - Ranked student candidates with explainable score breakdowns
  - Ambiguous-match detection
  - No-match handling
  - Mandatory manual staff confirmation (requires_confirmation=True)

Read-only access via backend database abstractions; no credentials exposed.
Parcels are NEVER automatically assigned based on fuzzy matching.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from rapidfuzz import fuzz

from app.db.supabase import db
from app.ocr.models import (
    CandidateScoreBreakdown,
    ExtractedParcelInfo,
    StudentMatchCandidate,
    StudentMatchResult,
)


def _normalize_phone_digits(phone: Optional[str]) -> str:
    """Extract standard digits from phone strings for reliable comparison."""
    if not phone:
        return ""
    digits = re.sub(r"[^\d]", "", str(phone))
    if digits.startswith("91") and len(digits) == 12:
        return digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        return digits[1:]
    return digits


def _normalize_token(val: Optional[str]) -> str:
    """Clean and lower-case text token."""
    return re.sub(r"\s+", " ", str(val or "")).strip().lower()


def compute_student_candidate_score(
    extracted: ExtractedParcelInfo,
    student: Dict[str, Any],
) -> tuple[float, CandidateScoreBreakdown]:
    """Compute explainable matching score between extracted parcel info and a student record."""
    reasons: List[str] = []

    # 1. Roll Number Match
    roll_score = 0.0
    roll_conflicted = False
    if extracted.roll_number:
        ext_roll = _normalize_token(extracted.roll_number)
        stu_roll = _normalize_token(student.get("roll_number"))
        if ext_roll and stu_roll and ext_roll == stu_roll:
            roll_score = 100.0
            reasons.append(f"Exact roll number match: {extracted.roll_number}")
        elif stu_roll:
            roll_conflicted = True
            reasons.append(f"Conflicting roll number (label: {extracted.roll_number}, student: {stu_roll})")

    # 2. Phone Match
    phone_score = 0.0
    if extracted.phone_number:
        ext_phone = _normalize_phone_digits(extracted.phone_number)
        stu_phone = _normalize_phone_digits(student.get("phone"))
        # Also check exact string for test formats like TEST-PHONE-101
        if ext_phone and stu_phone and ext_phone == stu_phone:
            phone_score = 100.0
            reasons.append(f"Exact phone match: {extracted.phone_number}")
        elif str(extracted.phone_number).upper() == str(student.get("phone") or "").upper():
            phone_score = 100.0
            reasons.append(f"Exact phone identifier match: {extracted.phone_number}")

    # 3. Fuzzy Name Match
    name_score = 0.0
    if extracted.recipient_name:
        name_ext = _normalize_token(extracted.recipient_name)
        name_stu = _normalize_token(student.get("full_name"))
        if name_ext and name_stu:
            ratio = fuzz.ratio(name_ext, name_stu)
            token_sort = fuzz.token_sort_ratio(name_ext, name_stu)
            name_score = round(max(ratio, token_sort), 1)
            if name_score >= 80.0:
                reasons.append(f"Name match: {name_score:.1f}% ('{extracted.recipient_name}' ~ '{student.get('full_name')}')")

    # 4. Hostel Supporting Evidence
    hostel_score = 0.0
    if extracted.hostel_hint:
        ext_hostel = _normalize_token(extracted.hostel_hint)
        stu_hostel = _normalize_token(student.get("hostel_name") or student.get("hostel_block"))
        if ext_hostel and stu_hostel:
            if ext_hostel in stu_hostel or stu_hostel in ext_hostel:
                hostel_score = 100.0
                reasons.append(f"Hostel evidence match: '{extracted.hostel_hint}'")
            elif fuzz.token_set_ratio(ext_hostel, stu_hostel) >= 80:
                hostel_score = 80.0
                reasons.append(f"Hostel evidence match: '{extracted.hostel_hint}'")

    # 5. Room Supporting Evidence
    room_score = 0.0
    if extracted.room_hint:
        ext_room = _normalize_token(extracted.room_hint)
        stu_room = _normalize_token(student.get("room_number"))
        if ext_room and stu_room and ext_room == stu_room:
            room_score = 100.0
            reasons.append(f"Room evidence match: '{extracted.room_hint}'")

    # 6. Composite Score Calculation
    composite = 0.0
    if roll_score == 100.0:
        # Highest confidence: exact roll number
        base = 85.0
        # Bonus for name matching
        if name_score >= 80.0:
            base += (name_score / 100.0) * 10.0
        if phone_score == 100.0:
            base += 3.0
        if hostel_score >= 80.0:
            base += 1.0
        if room_score == 100.0:
            base += 1.0
        composite = min(100.0, base)

    elif phone_score == 100.0:
        # High confidence: exact phone number
        if roll_conflicted:
            # Penalty for conflicting roll number
            composite = 35.0
        else:
            base = 80.0
            if name_score >= 80.0:
                base += (name_score / 100.0) * 15.0
            if hostel_score >= 80.0:
                base += 2.5
            if room_score == 100.0:
                base += 2.5
            composite = min(100.0, base)

    elif name_score >= 60.0:
        # Fuzzy name match without confirmed roll or phone
        if roll_conflicted:
            # Significant penalty for roll conflict: another student's roll was clearly present
            composite = max(0.0, name_score * 0.25)
        else:
            # Base from name score (up to 70 points)
            base = name_score * 0.70
            # Supporting evidence adds significant confidence
            if hostel_score >= 80.0:
                base += 15.0
            if room_score == 100.0:
                base += 15.0
            composite = min(100.0, base)
    else:
        composite = 0.0

    composite = round(min(100.0, max(0.0, composite)), 1)

    breakdown = CandidateScoreBreakdown(
        roll_score=roll_score,
        phone_score=phone_score,
        name_score=name_score,
        hostel_score=hostel_score,
        room_score=room_score,
        composite_score=composite,
        match_reasons=reasons,
    )

    return composite, breakdown


def match_student_with_directory(
    extracted: ExtractedParcelInfo,
    students: List[Dict[str, Any]],
    limit: int = 5,
    min_threshold: float = 40.0,
) -> StudentMatchResult:
    """Synchronous core matcher taking parcel info and a student list.

    Returns ranked StudentMatchResult with explainable scores and ambiguity flags.
    """
    candidates: List[StudentMatchCandidate] = []

    for s in students:
        score, breakdown = compute_student_candidate_score(extracted, s)
        if score >= min_threshold:
            candidate = StudentMatchCandidate(
                student_id=str(s.get("id") or s.get("student_id") or ""),
                full_name=str(s.get("full_name") or ""),
                roll_number=str(s.get("roll_number") or ""),
                email=s.get("email"),
                phone=s.get("phone"),
                department=s.get("department"),
                course=s.get("course"),
                hostel_name=s.get("hostel_name") or s.get("hostel_block"),
                room_number=s.get("room_number"),
                score=score,
                score_breakdown=breakdown,
            )
            candidates.append(candidate)

    # Sort descending by composite score
    candidates.sort(key=lambda c: c.score, reverse=True)
    candidates = candidates[:limit]

    # Ambiguity detection:
    is_ambiguous = False
    best_match: Optional[StudentMatchCandidate] = None
    status = "no_match"
    explanation = "No matching student candidate reached the required confidence threshold."

    if len(candidates) >= 2:
        top_diff = candidates[0].score - candidates[1].score
        # If top 2 are very close (difference < 5.0) and top score is competitive
        if top_diff < 5.0 and candidates[0].score >= 60.0:
            is_ambiguous = True
            status = "ambiguous"
            explanation = (
                f"Ambiguous match: '{candidates[0].full_name}' ({candidates[0].score:.1f}%) and "
                f"'{candidates[1].full_name}' ({candidates[1].score:.1f}%) have close scores. "
                "Manual staff confirmation required."
            )
        elif candidates[0].score >= 65.0:
            status = "matched"
            best_match = candidates[0]
            reasons_str = "; ".join(candidates[0].score_breakdown.match_reasons)
            explanation = (
                f"Top student match: '{candidates[0].full_name}' ({candidates[0].score:.1f}%) "
                f"[{reasons_str}]. Pending staff confirmation."
            )
    elif len(candidates) == 1:
        if candidates[0].score >= 65.0:
            status = "matched"
            best_match = candidates[0]
            reasons_str = "; ".join(candidates[0].score_breakdown.match_reasons)
            explanation = (
                f"Single strong student match: '{candidates[0].full_name}' ({candidates[0].score:.1f}%) "
                f"[{reasons_str}]. Pending staff confirmation."
            )
        else:
            status = "no_match"
            explanation = (
                f"Candidate '{candidates[0].full_name}' score ({candidates[0].score:.1f}%) "
                "below required single-match threshold (65.0%)."
            )

    return StudentMatchResult(
        status=status,
        requires_confirmation=True,  # Mandatory manual staff confirmation
        candidates=candidates,
        best_match=best_match,
        is_ambiguous=is_ambiguous,
        explanation=explanation,
        extracted_info=extracted,
    )


async def match_student(
    extracted: ExtractedParcelInfo,
    directory: Optional[List[Dict[str, Any]]] = None,
    limit: int = 5,
) -> StudentMatchResult:
    """Asynchronously match parcel against Supabase student directory or provided list."""
    if directory is None:
        students = await db.list_students(limit=100)
    else:
        students = directory
    return match_student_with_directory(extracted, students, limit=limit)
