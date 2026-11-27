"""UniDrop local OCR services and semantic processing (Phase 3)."""

from app.ocr.models import (
    OCRWord,
    OCRResult,
    ExtractedParcelInfo,
    CandidateScoreBreakdown,
    StudentMatchCandidate,
    StudentMatchResult,
)
from app.ocr.pipeline import process_image
from app.ocr.extractor import extract_parcel_info
from app.ocr.student_matcher import match_student, match_student_with_directory

__all__ = [
    "OCRWord",
    "OCRResult",
    "ExtractedParcelInfo",
    "CandidateScoreBreakdown",
    "StudentMatchCandidate",
    "StudentMatchResult",
    "process_image",
    "extract_parcel_info",
    "match_student",
    "match_student_with_directory",
]
