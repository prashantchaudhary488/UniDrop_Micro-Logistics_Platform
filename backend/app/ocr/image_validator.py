"""
Image validation utilities for Phase 3B.
Ensures that uploaded image bytes meet size, format, pixel‑count and integrity
requirements before any further processing.
"""

from __future__ import annotations

import io
from typing import Tuple

from PIL import Image, UnidentifiedImageError
from PIL.Image import DecompressionBombError

from app.core.config import settings
from .exceptions import (
    InvalidImageError,
    UnsupportedFormatError,
    EmptyImageError,
    FileSizeLimitExceededError,
    PixelLimitExceededError,
    CorruptedImageError,
    AnimatedImageError,
)

# Allowed Pillow format names (case‑insensitive). Include GIF for animation detection.
_ALLOWED_FORMATS = {"JPEG", "JPG", "PNG", "WEBP", "GIF"}


def _check_file_size(image_bytes: bytes) -> None:
    max_bytes = settings.OCR_MAX_FILE_SIZE_MB * 1024 * 1024
    if len(image_bytes) > max_bytes:
        raise FileSizeLimitExceededError(
            f"Image size {len(image_bytes)} bytes exceeds configured maximum of {max_bytes} bytes"
        )


def _check_pixel_count(width: int, height: int) -> None:
    max_pixels = settings.OCR_MAX_IMAGE_PIXELS
    if width * height > max_pixels:
        raise PixelLimitExceededError(
            f"Image dimensions {width}×{height} ({width * height} pixels) exceed limit of {max_pixels}"
        )


def _check_animation(img: Image.Image) -> None:
    # Pillow exposes .n_frames for multi‑frame formats (GIF, WebP animation).
    if getattr(img, "is_animated", False) or getattr(img, "n_frames", 1) > 1:
        raise AnimatedImageError("Animated/multi‑frame images are not supported in Phase 3B")


def _check_format(img: Image.Image) -> None:
    fmt = (img.format or "").upper()
    if fmt not in _ALLOWED_FORMATS:
        raise UnsupportedFormatError(f"Unsupported image format: {fmt}")


def validate_image(image_bytes: bytes) -> Image.Image:
    """Validate raw image bytes and return a PIL.Image instance.

    The function performs the following checks in order:
    1. Non‑empty byte payload.
    2. File‑size limit (OCR_MAX_FILE_SIZE_MB).
    3. Pillow can open the image and verify its integrity.
    4. Not an animated/multi‑frame image.
    5. Supported format (JPEG, PNG, WebP, GIF).
    6. Pixel count does not exceed OCR_MAX_IMAGE_PIXELS.

    Raises one of the domain‑specific exceptions defined in
    ``backend/app/ocr/exceptions.py``.
    """
    if not image_bytes:
        raise EmptyImageError("Uploaded image contains no data")

    _check_file_size(image_bytes)

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            img.verify()
    except (UnidentifiedImageError, OSError) as exc:
        raise CorruptedImageError(f"Cannot open image: {exc}") from exc
    except DecompressionBombError as exc:
        raise PixelLimitExceededError(str(exc)) from exc

    # Re‑open the image for attribute access after ``verify``
    try:
        img = Image.open(io.BytesIO(image_bytes))
    except Exception as exc:
        raise CorruptedImageError(f"Failed to reopen image after verification: {exc}") from exc

    # Perform animation check before format to raise AnimatedImageError for GIFs.
    _check_animation(img)
    _check_format(img)
    _check_pixel_count(img.width, img.height)

    # Return a fresh copy (format retained) to avoid callers mutating the original buffer.
    result = img.copy()
    result.format = img.format
    return result

__all__ = ["validate_image"]
