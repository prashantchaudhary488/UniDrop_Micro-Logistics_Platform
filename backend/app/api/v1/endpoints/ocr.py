"""
Phase 3E — FastAPI OCR & Parcel Scanning Endpoint.

Provides authenticated multipart upload for parcel label processing:
  - Role-gated: Admin and Hub Staff only (students/unauthenticated rejected).
  - Integrates validation, preprocessing, OCR execution, entity extraction,
    and intelligent student directory matching.
  - Non-blocking: CPU-bound image processing runs in thread pool.
  - Bounded concurrency: Asyncio semaphore limits parallel OCR jobs.
  - Comprehensive exception mapping to standard HTTP status codes.
  - Privacy-preserving: Logs omit raw OCR text, personal data, and internal secrets.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from app.api.deps import require_hub_staff
from app.core.config import settings
from app.models.user import UserProfile
from app.ocr.exceptions import (
    AnimatedImageError,
    CorruptedImageError,
    EmptyImageError,
    FileSizeLimitExceededError,
    InvalidImageError,
    OCRDisabledError,
    OCRExecutionError,
    OCRTimeoutError,
    PixelLimitExceededError,
    TesseractUnavailableError,
    UnsupportedFormatError,
)
from app.ocr.extractor import extract_parcel_info
from app.ocr.models import ExtractedParcelInfo, StudentMatchResult
from app.ocr.pipeline import process_image
from app.ocr.student_matcher import match_student

logger = logging.getLogger("unidrop.ocr.api")

router = APIRouter()

# Bounded concurrency semaphore to prevent CPU exhaustion from simultaneous OCR jobs
_ocr_semaphore = asyncio.Semaphore(4)


class ScanParcelResponse(BaseModel):
    """Response schema returned after successful parcel label scanning."""
    model_config = ConfigDict(from_attributes=True)

    success: bool = Field(True, description="Indicates successful scanning and parsing")
    extracted_info: ExtractedParcelInfo = Field(..., description="Structured parcel metadata")
    match_result: StudentMatchResult = Field(..., description="Ranked student matching candidates")
    image_metadata: Dict[str, Any] = Field(default_factory=dict, description="Processed image dimensions and steps")
    processing_time_ms: float = Field(..., description="Total pipeline execution time in milliseconds")


@router.post(
    "/scan",
    response_model=ScanParcelResponse,
    status_code=status.HTTP_200_OK,
    summary="Scan Parcel Label",
    description=(
        "Upload parcel shipping label image for OCR processing, entity extraction, "
        "and student directory candidate matching. Restricted to Hub Staff and Administrators."
    ),
)
async def scan_parcel(
    file: UploadFile = File(..., description="Parcel label image file (JPEG, PNG, WebP)"),
    current_user: UserProfile = Depends(require_hub_staff),
) -> ScanParcelResponse:
    """Process uploaded shipping label image and return extracted information with student matches."""
    start_time = time.perf_counter()

    # 1. Read and validate payload size
    try:
        contents = await file.read()
    except Exception as exc:
        logger.error("Failed to read uploaded file: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not read uploaded file content.",
        ) from exc

    if not contents:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty (0 bytes).",
        )

    max_bytes = settings.OCR_MAX_FILE_SIZE_MB * 1024 * 1024
    if len(contents) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image size {len(contents)} bytes exceeds configured maximum of {max_bytes} bytes.",
        )

    # 2. Bound concurrency and execute CPU-intensive OCR pipeline in worker thread
    try:
        async with _ocr_semaphore:
            ocr_result = await run_in_threadpool(process_image, contents)
            extracted_info = await run_in_threadpool(extract_parcel_info, ocr_result)

    except EmptyImageError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except UnsupportedFormatError as exc:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc)) from exc
    except FileSizeLimitExceededError as exc:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=str(exc)) from exc
    except (PixelLimitExceededError, CorruptedImageError, InvalidImageError, AnimatedImageError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except (OCRDisabledError, TesseractUnavailableError) as exc:
        logger.error("OCR service unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"OCR service is currently unavailable: {str(exc)}",
        ) from exc
    except OCRTimeoutError as exc:
        logger.warning("OCR processing timed out: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=f"OCR processing timed out: {str(exc)}",
        ) from exc
    except OCRExecutionError as exc:
        logger.error("OCR execution failure: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OCR engine execution failed: {str(exc)}",
        ) from exc

    # 3. Match against student directory (read-only)
    try:
        match_result = await match_student(extracted_info)
    except RuntimeError as exc:
        # Live mode database failure without mock fallback
        logger.error("Student directory query failed in live mode: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error during student matching: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Student directory lookup encountered an internal error.",
        ) from exc

    total_time_ms = round((time.perf_counter() - start_time) * 1000, 2)

    # Privacy-conscious logging (no PII, credentials, or raw OCR dumped)
    logger.info(
        "Parcel scanned by operator %s in %.1f ms | Status: %s | Candidates: %d",
        current_user.email,
        total_time_ms,
        match_result.status,
        len(match_result.candidates),
    )

    image_meta = {
        "width": ocr_result.image_width,
        "height": ocr_result.image_height,
        "preprocessing_steps": ocr_result.preprocessing_steps,
        "ocr_confidence": ocr_result.overall_confidence,
    }

    return ScanParcelResponse(
        success=True,
        extracted_info=extracted_info,
        match_result=match_result,
        image_metadata=image_meta,
        processing_time_ms=total_time_ms,
    )
