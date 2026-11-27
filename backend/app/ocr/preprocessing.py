"""
Image preprocessing utilities for Phase 3B.
The pipeline is deliberately deterministic and operates on a Pillow.Image
instance produced by ``image_validator.validate_image``.  All operations
are safe for the configured pixel limits and do not rely on external
resources.
"""

from __future__ import annotations

import math
import warnings
from typing import List, Tuple

import cv2
import numpy as np
from PIL import Image, ExifTags, ImageOps

from app.core.config import settings
from .exceptions import OCRException

# Helper mapping for EXIF orientation tag (if present)
_EXIF_ORIENTATION_TAG = None
for tag, name in ExifTags.TAGS.items():
    if name == "Orientation":
        _EXIF_ORIENTATION_TAG = tag
        break


def _correct_exif_orientation(img: Image.Image) -> Tuple[Image.Image, List[str]]:
    steps: List[str] = []
    if not hasattr(img, "_getexif") or img._getexif() is None:
        return img, steps
    exif = img._getexif() or {}
    orientation = exif.get(_EXIF_ORIENTATION_TAG, 1)
    if orientation != 1:
        img = ImageOps.exif_transpose(img)
        steps.append("exif_orientation_correction")
    return img, steps


def _convert_to_rgb(img: Image.Image) -> Tuple[Image.Image, List[str]]:
    steps: List[str] = []
    if img.mode == "RGB":
        return img, steps
    # Convert RGBA -> RGB (discard alpha) or L -> RGB
    img = img.convert("RGB")
    steps.append("rgb_conversion")
    return img, steps


def _normalize_transparency(img: Image.Image) -> Tuple[Image.Image, List[str]]:
    """If the image has an alpha channel, paste it onto a white background.

    This prevents black corners when converting to OpenCV later.
    """
    steps: List[str] = []
    if img.mode in ("RGBA", "LA"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[-1])  # type: ignore[arg-type]
        img = background
        steps.append("alpha_to_white_background")
    return img, steps


def _to_grayscale(img: Image.Image) -> Tuple[np.ndarray, List[str]]:
    steps: List[str] = []
    # Convert to numpy array (OpenCV expects BGR); we will end up with a single‑channel gray.
    cv_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY)
    steps.append("grayscale")
    return cv_img, steps


def _reduce_noise(gray: np.ndarray) -> Tuple[np.ndarray, List[str]]:
    steps: List[str] = []
    # Median blur is effective for salt‑and‑pepper noise and safe for text.
    denoised = cv2.medianBlur(gray, ksize=3)
    steps.append("median_noise_reduction")
    return denoised, steps


def _apply_clahe(gray: np.ndarray) -> Tuple[np.ndarray, List[str]]:
    steps: List[str] = []
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)
    steps.append("clahe_contrast_enhancement")
    return enhanced, steps


def _adaptive_threshold(gray: np.ndarray) -> Tuple[np.ndarray, List[str]]:
    steps: List[str] = []
    # Gaussian adaptive threshold works well for varying illumination.
    thresh = cv2.adaptiveThreshold(
        gray,
        maxValue=255,
        adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        thresholdType=cv2.THRESH_BINARY,
        blockSize=31,
        C=10,
    )
    steps.append("adaptive_threshold")
    return thresh, steps


def _otsu_threshold(gray: np.ndarray) -> Tuple[np.ndarray, List[str]]:
    steps: List[str] = []
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    steps.append("otsu_threshold")
    return thresh, steps


def _estimate_skew_angle(gray: np.ndarray) -> Tuple[float, List[str]]:
    steps: List[str] = []
    # Invert colors: text becomes white on black for better contour detection.
    inv = cv2.bitwise_not(gray)
    coords = np.column_stack(np.where(inv > 0))
    if coords.shape[0] == 0:
        warnings.warn("No foreground pixels detected for deskew estimation")
        steps.append("deskew_warning_no_foreground")
        return 0.0, steps
    rect = cv2.minAreaRect(coords)
    angle = rect[-1]
    # Adjust angle to range [-45, 45]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    steps.append("deskew_angle_estimated")
    return angle, steps


def _rotate_image(img: Image.Image, angle: float) -> Tuple[Image.Image, List[str]]:
    steps: List[str] = []
    if abs(angle) < 0.1:
        return img, steps  # No perceptible rotation needed.
    img = img.rotate(angle, expand=True, fillcolor=(255, 255, 255))
    steps.append("deskew_rotation")
    return img, steps


def _resize_to_limits(img: Image.Image) -> Tuple[Image.Image, List[str]]:
    steps: List[str] = []
    max_pixels = settings.OCR_MAX_IMAGE_PIXELS
    width, height = img.size
    current_pixels = width * height
    if current_pixels <= max_pixels:
        return img, steps
    # Scale down while preserving aspect ratio.
    scale = math.sqrt(max_pixels / current_pixels)
    new_width = int(width * scale)
    new_height = int(height * scale)
    img = img.resize((new_width, new_height), Image.LANCZOS)
    steps.append("resize_to_pixel_limit")
    return img, steps


def preprocess_image(pil_img: Image.Image) -> Tuple[Image.Image, List[str], List[str]]:
    """Run the full preprocessing pipeline.

    Returns the processed ``PIL.Image`` (still in RGB mode), a list of the
    preprocessing step identifiers that were applied, and a list of warning
    strings for any non‑fatal issues encountered.
    """
    warnings_list: List[str] = []
    steps_applied: List[str] = []

    # 1. EXIF orientation
    pil_img, steps = _correct_exif_orientation(pil_img)
    steps_applied.extend(steps)

    # 2. Transparency handling (alpha -> white background)
    pil_img, steps = _normalize_transparency(pil_img)
    steps_applied.extend(steps)

    # 3. Ensure RGB (required for OpenCV conversion later)
    pil_img, steps = _convert_to_rgb(pil_img)
    steps_applied.extend(steps)

    # 4. Resize early if the raw pixel count exceeds limit (to keep later ops cheap)
    pil_img, steps = _resize_to_limits(pil_img)
    steps_applied.extend(steps)

    # 5. Convert to grayscale (numpy array) for CV ops
    gray, steps = _to_grayscale(pil_img)
    steps_applied.extend(steps)

    # 6. Noise reduction
    gray, steps = _reduce_noise(gray)
    steps_applied.extend(steps)

    # 7. Contrast enhancement
    gray, steps = _apply_clahe(gray)
    steps_applied.extend(steps)

    # 8. Thresholding – we default to adaptive, Otsu is optional via a flag.
    use_otsu = True  # deterministic; use Otsu for cleaner binary output.
    if use_otsu:
        gray, steps = _otsu_threshold(gray)
    else:
        gray, steps = _adaptive_threshold(gray)
    steps_applied.extend(steps)

    # 9. Deskew – estimate angle and rotate if reliable (< 10 degrees).
    angle, angle_steps = _estimate_skew_angle(gray)
    steps_applied.extend(angle_steps)
    if abs(angle) > 10:
        warnings_list.append(f"Detected skew angle {angle:.2f}° exceeds conservative threshold; skipping deskew")
        steps_applied.append("deskew_skipped")
    else:
        # Apply rotation on the original RGB image to preserve color (though we work in gray).
        pil_img, rot_steps = _rotate_image(pil_img, angle)
        steps_applied.extend(rot_steps)

    # 10. Final resize check (in case rotation increased size).
    pil_img, steps = _resize_to_limits(pil_img)
    steps_applied.extend(steps)

    return pil_img, steps_applied, warnings_list

__all__ = ["preprocess_image"]
