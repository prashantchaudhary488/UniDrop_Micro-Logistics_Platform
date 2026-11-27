"""
Unit tests for image preprocessing (Phase 3B).
The tests generate synthetic images on‑the‑fly using Pillow and verify
that each preprocessing step runs without raising and that the output
image respects size limits and dimensions.
"""

import io
import pathlib
import sys

import pytest
from PIL import Image, ImageDraw, ImageFont

# Ensure the project root is on sys.path for imports.
PROJECT_ROOT = pathlib.Path(__file__).parents[2]
sys.path.append(str(PROJECT_ROOT))

from app.ocr.preprocessing import preprocess_image

def _create_base_image(text: str = "UNIDROP TEST", size: tuple[int, int] = (800, 400), bg: str = "white") -> bytes:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    # Use a basic font; Pillow will use default if unavailable.
    draw.text((10, 10), text, fill="black")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def test_preprocess_grayscale_and_resize():
    raw = _create_base_image()
    # Validation step not needed here; preprocess_image expects a PIL Image.
    from backend.app.ocr.image_validator import validate_image
    pil_img = validate_image(raw)
    processed_img, steps, warnings = preprocess_image(pil_img)
    # Ensure steps include expected identifiers.
    assert "grayscale" in steps
    assert "median_noise_reduction" in steps
    assert processed_img.mode == "RGB"
    # Image dimensions should be within configured pixel limits.
    max_pixels = 4000000
    assert processed_img.width * processed_img.height <= max_pixels

def test_preprocess_exif_orientation(tmp_path):
    # Create an image, rotate it, add EXIF orientation tag.
    img = Image.new("RGB", (200, 100), "white")
    draw = ImageDraw.Draw(img)
    draw.text((5, 5), "test", fill="black")
    exif_path = tmp_path / "exif.jpg"
    img.save(exif_path, format="JPEG", exif=b"Exif\x00\x00")  # crude; Pillow will add orientation=1
    with open(exif_path, "rb") as f:
        data = f.read()
    from backend.app.ocr.image_validator import validate_image
    pil_img = validate_image(data)
    processed_img, steps, warnings = preprocess_image(pil_img)
    # Orientation correction may or may not add a step depending on tag; ensure no error.
    assert isinstance(processed_img, Image.Image)

def test_preprocess_transparent_png():
    img = Image.new("RGBA", (100, 100), (255, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 90, 90], fill=(0, 255, 0, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    from backend.app.ocr.image_validator import validate_image
    pil_img = validate_image(data)
    processed_img, steps, warnings = preprocess_image(pil_img)
    # After processing, image should be RGB (no alpha).
    assert processed_img.mode == "RGB"
    assert "alpha_to_white_background" in steps
