"""
Pydantic models representing structured OCR results for Phase 3B.
These models are deliberately lightweight and contain only the data required
by the OCR pipeline; higher‑level semantic extraction will be added in later phases.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, ConfigDict


class OCRWord(BaseModel):
    """Single lexical token identified by Tesseract."""
    text: str = Field(..., description="Recognized word text")
    confidence: Optional[float] = Field(
        None, description="Confidence (0‑100) reported by Tesseract; None if unavailable"
    )
    bbox_x: int = Field(..., description="X coordinate of the top‑left corner of the bounding box")
    bbox_y: int = Field(..., description="Y coordinate of the top‑left corner of the bounding box")
    width: int = Field(..., description="Bounding box width in pixels")
    height: int = Field(..., description="Bounding box height in pixels")


class OCRResult(BaseModel):
    """Aggregated result of a full OCR pipeline run.
    """
    model_config = ConfigDict(from_attributes=True)

    raw_text: str = Field(..., description="Plain concatenated text extracted from the image")
    overall_confidence: Optional[float] = Field(
        None, description="Arithmetic mean of word confidences; None if no confidences available"
    )
    words: List[OCRWord] = Field(default_factory=list, description="List of recognized words with metadata")
    image_width: int = Field(..., description="Width of the processed image in pixels")
    image_height: int = Field(..., description="Height of the processed image in pixels")
    processing_time_ms: float = Field(..., description="Total pipeline duration in milliseconds")
    preprocessing_steps: List[str] = Field(default_factory=list, description="Ordered identifiers of applied preprocessing operations")
    warnings: List[str] = Field(default_factory=list, description="Non‑fatal issues encountered during processing")
    ocr_language: str = Field(..., description="Language code used for OCR (e.g., 'eng')")


class ExtractedParcelInfo(BaseModel):
    """Structured parcel label data extracted from OCR text in Phase 3C."""
    model_config = ConfigDict(from_attributes=True)

    recipient_name: Optional[str] = Field(None, description="Extracted student/recipient name")
    roll_number: Optional[str] = Field(None, description="Normalized student roll number")
    phone_number: Optional[str] = Field(None, description="Normalized phone or contact number")
    tracking_id: Optional[str] = Field(None, description="Extracted shipment or tracking ID")
    courier_company: Optional[str] = Field(None, description="Identified courier/logistics provider")
    delivery_address: Optional[str] = Field(None, description="Extracted delivery address text")
    hostel_hint: Optional[str] = Field(None, description="Extracted hostel block name if present")
    room_hint: Optional[str] = Field(None, description="Extracted room number if present")
    raw_text: str = Field(..., description="Preserved original OCR text")
    ocr_confidence: Optional[float] = Field(None, description="OCR engine confidence (0-100)")
    extraction_confidence: float = Field(0.0, description="Overall extraction confidence score (0.0 to 1.0)")
    field_confidences: dict[str, float] = Field(
        default_factory=dict, description="Confidence per extracted field (0.0 to 1.0)"
    )
    warnings: List[str] = Field(default_factory=list, description="Extraction warnings or ambiguities")


class CandidateScoreBreakdown(BaseModel):
    """Explainable scoring details for student candidate matching in Phase 3D."""
    model_config = ConfigDict(from_attributes=True)

    roll_score: float = Field(0.0, description="Roll number match score (0-100)")
    phone_score: float = Field(0.0, description="Phone number match score (0-100)")
    name_score: float = Field(0.0, description="Fuzzy name similarity score (0-100)")
    hostel_score: float = Field(0.0, description="Hostel block evidence score (0-100)")
    room_score: float = Field(0.0, description="Room number evidence score (0-100)")
    composite_score: float = Field(0.0, description="Weighted composite match score (0-100)")
    match_reasons: List[str] = Field(default_factory=list, description="Human-readable match justification")


class StudentMatchCandidate(BaseModel):
    """Ranked candidate student profile matched against parcel info."""
    model_config = ConfigDict(from_attributes=True)

    student_id: str = Field(..., description="Student record unique identifier")
    full_name: str = Field(..., description="Student full name")
    roll_number: str = Field(..., description="Student roll number")
    email: Optional[str] = Field(None, description="Student email address")
    phone: Optional[str] = Field(None, description="Student phone number")
    department: Optional[str] = Field(None, description="Academic department")
    course: Optional[str] = Field(None, description="Academic course/program")
    hostel_name: Optional[str] = Field(None, description="Assigned hostel name")
    room_number: Optional[str] = Field(None, description="Assigned room number")
    score: float = Field(..., description="Composite match score (0-100)")
    score_breakdown: CandidateScoreBreakdown = Field(..., description="Detailed score components")


class StudentMatchResult(BaseModel):
    """Result of Phase 3D intelligent student matching with explainable ranking."""
    model_config = ConfigDict(from_attributes=True)

    status: str = Field(..., description="'matched', 'ambiguous', or 'no_match'")
    requires_confirmation: bool = Field(
        True, description="Always True: mandatory manual staff confirmation before assignment"
    )
    candidates: List[StudentMatchCandidate] = Field(
        default_factory=list, description="Ranked student candidates sorted by score descending"
    )
    best_match: Optional[StudentMatchCandidate] = Field(
        None, description="Top student candidate if sufficiently confident"
    )
    is_ambiguous: bool = Field(False, description="True if top candidate scores are within ambiguity margin")
    explanation: str = Field("", description="Summary justification for the match outcome")
    extracted_info: ExtractedParcelInfo = Field(..., description="Underlying parcel information extracted")
