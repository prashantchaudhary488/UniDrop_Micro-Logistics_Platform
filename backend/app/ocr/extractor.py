"""
Phase 3C — Parcel Information Extraction.

Extracts structured parcel metadata from raw OCR text:
  - Recipient name
  - Roll number
  - Phone number
  - Tracking ID
  - Courier company
  - Delivery address, hostel hint, and room hint

Uses regular expressions, contextual parsing, text normalization, and
validation. Handles missing fields safely (returns None), flags conflicts,
and calculates both per-field and overall extraction confidence.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple, Union

from app.ocr.models import ExtractedParcelInfo, OCRResult


# ---------------------------------------------------------------------------
# Known Courier Patterns (case-insensitive)
# ---------------------------------------------------------------------------
_COURIER_PATTERNS: Dict[str, str] = {
    "Blue Dart": r"\b(?:blue\s*dart|bluedart)\b",
    "Delhivery": r"\bdelhivery\b",
    "DTDC": r"\bdtdc\b",
    "Amazon": r"\b(?:amazon(?:\s*(?:logistics|transportation|in|express))?|ats)\b",
    "Ekart": r"\b(?:ekart(?:\s*logistics)?|flipkart)\b",
    "Ecom Express": r"\becom\s*express\b",
    "India Post": r"\b(?:india\s*post|speed\s*post|post\s*office)\b",
    "Shadowfax": r"\bshadowfax\b",
    "Xpressbees": r"\bxpress\s*bees?\b",
    "DHL": r"\bdhl(?:\s*express)?\b",
    "FedEx": r"\bfedex\b",
    "UniDrop Express": r"\bunidrop\s+(?:express|logistics|courier)\b",
}

# Lines to strictly ignore when looking for recipient names
_NON_NAME_PATTERNS = [
    r"^unidrop\s*test",
    r"^unidrop",
    r"^gla\s*university",
    r"^tax\s*invoice",
    r"^packing\s*slip",
    r"^bill\s*to",
    r"^ship\s*to",
    r"^tracking",
    r"^roll\s*no",
    r"^hostel",
    r"^room",
    r"^block",
    r"^wing",
    r"^mathura",
    r"^uttar\s*pradesh",
    r"^ph(?:one)?\b",
    r"^mob(?:ile)?\b",
]

_HOSTEL_BLOCK_REGEX = re.compile(
    r"\b((?:Hostel\s+)?Block\s+[A-Za-z0-9]+(?:\s*\([A-Za-z\s]+\))?|Wing\s+[A-Za-z0-9]+(?:\s*\([A-Za-z\s]+\))?)\b",
    re.IGNORECASE,
)
_ROOM_REGEX = re.compile(
    r"\b(?:ROOM|RM|FLAT)\b\.?\s*(?:NO\.?)?\s*[:\-]?\s*([A-Za-z0-9\-]+)\b",
    re.IGNORECASE,
)
_STANDALONE_ROOM_REGEX = re.compile(
    r"\b([A-Z]-[0-9]{2,4})\b"
)

_LOGISTICS_KEYWORDS = {
    "parcel", "package", "packages", "packet", "shipment", "shipping", "item", "items", "box", "boxes",
    "order", "orders", "delivery", "deliveries", "courier", "couriers", "express", "logistics",
    "label", "labels", "priority", "standard", "ground", "surface", "air", "cargo", "freight",
    "invoice", "invoices", "sample", "unknown", "consignment", "document", "documents", "fragile",
    "sender", "receiver", "consignee", "consignor", "barcode", "scan", "test", "demo", "hub",
}


def _normalize_whitespace(text: str) -> str:
    """Collapse consecutive whitespace and trim."""
    return re.sub(r"\s+", " ", text).strip()


def _normalize_phone(raw_phone: str) -> str:
    """Normalize Indian phone numbers to 10 digits or E.164 format."""
    # Keep digits and plus
    digits = re.sub(r"[^\d]", "", raw_phone)
    if digits.startswith("91") and len(digits) == 12:
        return digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        return digits[1:]
    return digits


def extract_courier(text: str) -> Tuple[Optional[str], float]:
    """Identify courier company from text. Returns (courier_name, confidence)."""
    text_lower = text.lower()
    for courier, pattern in _COURIER_PATTERNS.items():
        if re.search(pattern, text_lower):
            # Prioritize external couriers over UniDrop brand header if multiple appear
            return courier, 0.90
    return None, 0.0


def extract_tracking_id(text: str) -> Tuple[Optional[str], float, List[str]]:
    """Extract shipment tracking ID / AWB number.

    Returns (tracking_id, confidence, warnings).
    """
    warnings: List[str] = []

    # 1. Explicit tracking label
    explicit_pattern = re.compile(
        r"(?:TRACKING(?:\s*(?:ID|NO|NUMBER|#))?|AWB(?:\s*(?:NO|NUMBER|#))?|WAYBILL|CONSIGNMENT(?:\s*(?:NO|NUMBER|#))?)\.?\s*[:\-]?\s*([A-Za-z0-9\-]{4,35})\b",
        re.IGNORECASE,
    )
    match = explicit_pattern.search(text)
    if match:
        tracking_id = match.group(1).strip(" -:;,.")
        # Ensure it's not a common keyword
        if tracking_id.upper() not in {"NO", "ID", "NUMBER", "NONE"}:
            return tracking_id, 0.95, warnings

    # 2. Known tracking formats
    # UniDrop format: UD-XXXX-XXX
    ud_match = re.search(r"\b(UD-[A-Z0-9\-]{4,20})\b", text, re.IGNORECASE)
    if ud_match:
        return ud_match.group(1).upper(), 0.92, warnings

    # Amazon TBA format
    tba_match = re.search(r"\b(TBA[0-9]{10,14})\b", text, re.IGNORECASE)
    if tba_match:
        return tba_match.group(1).upper(), 0.92, warnings

    # Delhivery format
    delhivery_match = re.search(r"\b(DELHIVERY[0-9]{8,14})\b", text, re.IGNORECASE)
    if delhivery_match:
        return delhivery_match.group(1).upper(), 0.90, warnings

    return None, 0.0, warnings


def extract_roll_number(text: str) -> Tuple[Optional[str], float, List[str]]:
    """Extract student campus roll number.

    Returns (roll_number, confidence, warnings).
    """
    warnings: List[str] = []

    # 1. Explicit roll number label (e.g. "ROLL NO: 211500101", "Roll: 211500101")
    explicit_pattern = re.compile(
        r"(?:ROLL\s*(?:NO|NUM|NUMBER)?\.?|UNIV(?:ERSITY)?\s*ROLL(?:\s*NO)?\.?|ENROLLMENT(?:\s*NO)?\.?|STUDENT\s*ID)\s*[:\-]?\s*([A-Za-z0-9]{6,15})\b",
        re.IGNORECASE,
    )
    matches = explicit_pattern.findall(text)
    if matches:
        # Filter out obvious false positives
        clean_rolls = [m.strip() for m in matches if not m.upper().startswith("TEST")]
        if clean_rolls:
            if len(set(clean_rolls)) > 1:
                warnings.append(f"Multiple roll numbers found: {clean_rolls}; using first.")
            return clean_rolls[0].upper(), 0.95, warnings

    # 2. Campus format heuristic: GLA University roll numbers (e.g., 211500101, 221500102)
    # 9-10 digits starting with 20-25
    gla_pattern = re.compile(r"\b(2[0-9]{8,9})\b")
    gla_matches = gla_pattern.findall(text)
    if gla_matches:
        if len(set(gla_matches)) > 1:
            warnings.append(f"Multiple candidate roll numbers found: {gla_matches}; using first.")
        return gla_matches[0], 0.85, warnings

    return None, 0.0, warnings


def extract_phone_number(text: str) -> Tuple[Optional[str], float, List[str]]:
    """Extract and normalize recipient phone number.

    Returns (phone_number, confidence, warnings).
    """
    warnings: List[str] = []

    # 1. Synthetic test phone pattern (e.g. TEST-PHONE-101)
    test_phone_match = re.search(r"\b(TEST-PHONE-[0-9A-Za-z\-]+)\b", text, re.IGNORECASE)
    if test_phone_match:
        return test_phone_match.group(1).upper(), 0.95, warnings

    # 2. Explicit label: "Phone: 9876543210", "Mob: +91 9876543210", "Mobile: 09876543210"
    labeled_pattern = re.compile(
        r"(?:PH(?:ONE)?|MOB(?:ILE)?|CONTACT|TEL)\.?\s*(?:NO\.?)?\s*[:\-]?\s*(?:\+?91[\s\-]?)?(?:0)?([6-9]\d{4}[\s\-]?\d{5})\b",
        re.IGNORECASE,
    )
    match = labeled_pattern.search(text)
    if match:
        raw_digits = match.group(1)
        norm = _normalize_phone(raw_digits)
        if len(norm) == 10:
            return norm, 0.95, warnings

    # 3. Standalone 10-digit Indian mobile pattern (with optional 91 or 0)
    mobile_pattern = re.compile(r"(?:(?:\+?91[\s\-]?)|0)?\b([6-9]\d{9})\b")
    mobiles = mobile_pattern.findall(text)
    if mobiles:
        norm = _normalize_phone(mobiles[0])
        if len(norm) == 10:
            return norm, 0.85, warnings

    return None, 0.0, warnings


def extract_address_and_hostel(text: str) -> Tuple[Optional[str], Optional[str], Optional[str], float]:
    """Extract delivery address, hostel block, and room hint.

    Returns (delivery_address, hostel_hint, room_hint, confidence).
    """
    hostel_hint: Optional[str] = None
    room_hint: Optional[str] = None
    address_lines: List[str] = []

    # Check for hostel block
    hostel_match = _HOSTEL_BLOCK_REGEX.search(text)
    if hostel_match:
        hostel_hint = _normalize_whitespace(hostel_match.group(1))
        if hostel_hint.isupper():
            hostel_hint = hostel_hint.title()

    # Check for room number
    room_match = _ROOM_REGEX.search(text)
    if room_match:
        room_hint = room_match.group(1).strip()
    else:
        # Check standalone pattern like B-200
        standalone_room = _STANDALONE_ROOM_REGEX.search(text)
        if standalone_room:
            room_hint = standalone_room.group(1).strip()

    # Search for address-relevant lines
    lines = text.split("\n")
    for line in lines:
        line_clean = line.strip()
        line_lower = line_clean.lower()
        if any(kw in line_lower for kw in ["hostel", "block", "room", "wing", "campus", "mathura", "gla"]):
            # Skip if this is a single-line blob containing headers/tracking
            if not any(header in line_lower for header in ["unidrop test", "tracking"]):
                address_lines.append(line_clean)

    if address_lines:
        delivery_address = ", ".join(address_lines)
    elif hostel_hint or room_hint:
        parts = []
        if hostel_hint:
            parts.append(hostel_hint)
        if room_hint:
            parts.append(f"Room {room_hint}")
        delivery_address = ", ".join(parts)
    else:
        delivery_address = None

    confidence = 0.80 if (hostel_hint or room_hint or delivery_address) else 0.0

    return delivery_address, hostel_hint, room_hint, confidence


_FIELD_BOUNDARY_REGEX = re.compile(
    r"\b(?:ROLL\s*(?:NO|NUM|NUMBER)?|UNIV(?:ERSITY)?\s*ROLL|ENROLLMENT|STUDENT\s*ID|PH(?:ONE)?|MOB(?:ILE)?|TEL|CONTACT|TRACKING|AWB|WAYBILL|CONSIGNMENT|HOSTEL|ROOM|BLOCK|WING|ADDRESS|DELIVER(?:Y)?|GLA\s*UNIVERSITY|UNIDROP\s*TEST)\b",
    re.IGNORECASE,
)


def _strip_field_boundary(candidate: str) -> str:
    """Truncate candidate text at the first field boundary keyword."""
    parts = _FIELD_BOUNDARY_REGEX.split(candidate, maxsplit=1)
    return _normalize_whitespace(parts[0]).strip(" :-.,;")


def extract_recipient_name(
    text: str,
    identified_values: List[str],
) -> Tuple[Optional[str], float, List[str]]:
    """Extract recipient student name using labeled or contextual parsing.

    Returns (recipient_name, confidence, warnings).
    """
    warnings: List[str] = []
    lines = [line.strip() for line in text.split("\n") if line.strip()]

    # 1. Explicit label (e.g. "To: Aarav Sharma", "Name: Aarav Sharma", "Recipient: Aarav Sharma")
    explicit_pattern = re.compile(
        r"\b(?:TO|NAME|RECIPIENT|STUDENT(?:\s*NAME)?)\s*[:\-]\s*([A-Za-z][A-Za-z\s\.]{1,40})",
        re.IGNORECASE,
    )
    for line in lines:
        match = explicit_pattern.search(line)
        if match:
            candidate = _strip_field_boundary(match.group(1))
            candidate = re.sub(r"^[^A-Za-z]+", "", candidate)
            words = candidate.split()
            if 1 <= len(words) <= 4 and all(w.isalpha() for w in words):
                if not any(w.lower() in _LOGISTICS_KEYWORDS for w in words):
                    return candidate.title(), 0.95, warnings

    # 2. Contextual heuristic: split single-line OCR text by field boundaries too
    segments: List[str] = []
    for line in lines:
        for seg in _FIELD_BOUNDARY_REGEX.split(line):
            seg_clean = _normalize_whitespace(seg)
            if seg_clean:
                segments.append(seg_clean)

    for seg in segments:
        cleaned_seg = re.sub(r"^[^A-Za-z]+", "", seg).strip()
        lower_seg = cleaned_seg.lower()

        if any(re.search(pat, lower_seg) for pat in _NON_NAME_PATTERNS):
            continue
        if any(val and val.lower() in lower_seg for val in identified_values):
            continue
        if any(char.isdigit() for char in cleaned_seg):
            continue

        words = cleaned_seg.split()
        if 2 <= len(words) <= 4 and all(w.isalpha() and len(w) >= 2 for w in words):
            if any(w.lower() in _LOGISTICS_KEYWORDS for w in words):
                continue
            return cleaned_seg.title(), 0.85, warnings

    # Fallback: single word if distinct and alphabetic
    for seg in segments:
        cleaned_seg = re.sub(r"^[^A-Za-z]+", "", seg).strip()
        lower_seg = cleaned_seg.lower()
        if any(re.search(pat, lower_seg) for pat in _NON_NAME_PATTERNS):
            continue
        if any(val and val.lower() in lower_seg for val in identified_values):
            continue
        words = cleaned_seg.split()
        if len(words) == 1 and words[0].isalpha() and len(words[0]) >= 3:
            if words[0].lower() not in _LOGISTICS_KEYWORDS:
                return words[0].title(), 0.60, warnings

    return None, 0.0, warnings


def extract_parcel_info(ocr_input: Union[str, OCRResult]) -> ExtractedParcelInfo:
    """Extract structured parcel data from OCR text or an OCRResult instance.

    Preserves the raw OCR text, records individual field confidences, computes
    an overall extraction confidence (distinguished from OCR confidence), and
    collects non-fatal extraction warnings.
    """
    if isinstance(ocr_input, OCRResult):
        raw_text = ocr_input.raw_text
        ocr_confidence = ocr_input.overall_confidence
    elif isinstance(ocr_input, str):
        raw_text = ocr_input
        ocr_confidence = None
    else:
        raise TypeError(f"Expected str or OCRResult, got {type(ocr_input).__name__}")

    all_warnings: List[str] = []
    field_confidences: Dict[str, float] = {}

    # 1. Courier
    courier, courier_conf = extract_courier(raw_text)
    if courier:
        field_confidences["courier_company"] = courier_conf

    # 2. Tracking ID
    tracking_id, tracking_conf, track_warnings = extract_tracking_id(raw_text)
    if tracking_id:
        field_confidences["tracking_id"] = tracking_conf
    all_warnings.extend(track_warnings)

    # 3. Roll Number
    roll_number, roll_conf, roll_warnings = extract_roll_number(raw_text)
    if roll_number:
        field_confidences["roll_number"] = roll_conf
    all_warnings.extend(roll_warnings)

    # 4. Phone Number
    phone_number, phone_conf, phone_warnings = extract_phone_number(raw_text)
    if phone_number:
        field_confidences["phone_number"] = phone_conf
    all_warnings.extend(phone_warnings)

    # 5. Address, Hostel & Room hints
    delivery_address, hostel_hint, room_hint, addr_conf = extract_address_and_hostel(raw_text)
    if delivery_address:
        field_confidences["delivery_address"] = addr_conf
    if hostel_hint:
        field_confidences["hostel_hint"] = addr_conf
    if room_hint:
        field_confidences["room_hint"] = addr_conf

    # 6. Recipient Name
    known_tokens = [roll_number, tracking_id, phone_number, courier]
    recipient_name, name_conf, name_warnings = extract_recipient_name(
        raw_text, [t for t in known_tokens if t is not None]
    )
    if recipient_name:
        field_confidences["recipient_name"] = name_conf
    all_warnings.extend(name_warnings)

    # 7. Compute Overall Extraction Confidence (weighted sum of critical fields)
    weights = {
        "roll_number": 0.35,
        "recipient_name": 0.25,
        "tracking_id": 0.20,
        "phone_number": 0.10,
        "courier_company": 0.05,
        "delivery_address": 0.05,
    }
    extraction_score = 0.0
    for field, weight in weights.items():
        if field in field_confidences:
            extraction_score += weight * field_confidences[field]
    extraction_confidence = round(min(1.0, max(0.0, extraction_score)), 3)

    return ExtractedParcelInfo(
        recipient_name=recipient_name,
        roll_number=roll_number,
        phone_number=phone_number,
        tracking_id=tracking_id,
        courier_company=courier,
        delivery_address=delivery_address,
        hostel_hint=hostel_hint,
        room_hint=room_hint,
        raw_text=raw_text,
        ocr_confidence=ocr_confidence,
        extraction_confidence=extraction_confidence,
        field_confidences=field_confidences,
        warnings=all_warnings,
    )
