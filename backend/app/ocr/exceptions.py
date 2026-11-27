"""
Domain‑specific OCR exceptions for Phase 3B.
These exceptions are used internally by the OCR pipeline and can be
mapped to HTTP errors in later phases.
"""

from __future__ import annotations

class OCRException(Exception):
    """Base class for all OCR related errors."""
    pass

class InvalidImageError(OCRException):
    """Raised when the uploaded image is invalid or cannot be opened."""
    pass

class UnsupportedFormatError(OCRException):
    """Raised when the image format is not JPEG, PNG or WebP."""
    pass

class EmptyImageError(OCRException):
    """Raised when the uploaded image file is empty (0 bytes)."""
    pass

class FileSizeLimitExceededError(OCRException):
    """Raised when the file size exceeds OCR_MAX_FILE_SIZE_MB."""
    pass

class PixelLimitExceededError(OCRException):
    """Raised when the total pixel count exceeds OCR_MAX_IMAGE_PIXELS."""
    pass

class CorruptedImageError(OCRException):
    """Raised when Pillow cannot load the image or detects corruption."""
    pass

class AnimatedImageError(OCRException):
    """Raised when an animated/multi‑frame image is supplied."""
    pass

class OCRDisabledError(OCRException):
    """Raised when OCR is disabled via configuration."""
    pass

class TesseractUnavailableError(OCRException):
    """Raised when the Tesseract executable cannot be located."""
    pass

class OCRTimeoutError(OCRException):
    """Raised when Tesseract execution exceeds the configured timeout."""
    pass

class OCRExecutionError(OCRException):
    """Raised for any non‑zero exit code from Tesseract or unexpected failures."""
    pass
