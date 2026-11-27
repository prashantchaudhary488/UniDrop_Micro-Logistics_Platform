"""
Phase 3A OCR configuration helpers; no executable invoked at import.
"""

import os
import shutil
from app.core.config import settings


def _resolve_tesseract_path() -> str:
    """Resolve the path to the Tesseract executable.

    Resolution order:
    1. Explicit ``settings.TESSERACT_CMD`` if it points to an existing file.
    2. ``shutil.which`` lookup for ``tesseract`` or ``tesseract.exe``.
    3. Default Windows installation location ``C:\\Program Files\\Tesseract-OCR\\tesseract.exe``.
    Returns an empty string if not found.
    """
    configured = settings.TESSERACT_CMD.strip()
    # 1. Explicit config
    if configured and os.path.isfile(configured):
        return configured
    # 2. PATH lookup
    which_path = shutil.which(configured or "tesseract") or shutil.which("tesseract.exe")
    if which_path:
        return which_path
    # 3. Default Windows path
    default_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    return default_path if os.path.isfile(default_path) else ""


def is_tesseract_available() -> bool:
    """Check whether a Tesseract executable can be located."""
    return bool(_resolve_tesseract_path())


def get_ocr_language() -> str:
    return settings.OCR_LANGUAGE.strip() or "eng"


def is_ocr_enabled() -> bool:
    return settings.OCR_ENABLED and is_tesseract_available()


def get_max_image_pixels() -> int:
    return settings.OCR_MAX_IMAGE_PIXELS


def get_max_file_size_bytes() -> int:
    return settings.OCR_MAX_FILE_SIZE_MB * 1024 * 1024


def get_timeout_seconds() -> float:
    return float(settings.OCR_TIMEOUT_SECONDS)
