"""
Unit tests for image validation (Phase 3B).
These tests exercise the ``validate_image`` function with a variety of
inputs, checking that the correct domain exceptions are raised.
"""

import io
import pathlib
import pytest

from app.ocr.image_validator import validate_image
from app.ocr.exceptions import (
    EmptyImageError,
    FileSizeLimitExceededError,
    UnsupportedFormatError,
    AnimatedImageError,
    PixelLimitExceededError,
    CorruptedImageError,
)


def test_empty_image_bytes():
    with pytest.raises(EmptyImageError):
        validate_image(b"")


def test_unsupported_format(tmp_path):
    from PIL import Image
    img_path = tmp_path / "test.bmp"
    Image.new("RGB", (100, 100), (255, 0, 0)).save(img_path)
    with open(img_path, "rb") as f:
        data = f.read()
    with pytest.raises(UnsupportedFormatError):
        validate_image(data)


def test_file_size_limit_exceeded(tmp_path):
    from PIL import Image
    import numpy as np
    # Generate a large PNG with random pixel data to exceed the 10 MiB limit.
    large_dim = 5000
    arr = np.random.randint(0, 256, size=(large_dim, large_dim, 3), dtype=np.uint8)
    img = Image.fromarray(arr, "RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    # Ensure the generated image is larger than the size limit.
    assert len(data) > 10 * 1024 * 1024
    with pytest.raises(FileSizeLimitExceededError):
        validate_image(data)


def test_pixel_limit_exceeded(tmp_path):
    from PIL import Image
    img = Image.new("RGB", (5000, 5000), (0, 255, 0))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    with pytest.raises(PixelLimitExceededError):
        validate_image(data)


def test_corrupted_image():
    corrupted = b"not an image at all"
    with pytest.raises(CorruptedImageError):
        validate_image(corrupted)


def test_animated_image(tmp_path):
    from PIL import Image
    frames = [Image.new("RGB", (50, 50), (i, i, i)) for i in range(2)]
    gif_path = tmp_path / "anim.gif"
    frames[0].save(gif_path, save_all=True, append_images=frames[1:], format="GIF", loop=0)
    with open(gif_path, "rb") as f:
        data = f.read()
    with pytest.raises(AnimatedImageError):
        validate_image(data)


def test_valid_jpeg():
    from PIL import Image
    img = Image.new("RGB", (200, 200), (123, 222, 111))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    data = buf.getvalue()
    result = validate_image(data)
    assert result.format == "JPEG"
    assert result.size == (200, 200)


def test_valid_png():
    """PNG images must be accepted and format preserved."""
    from PIL import Image
    img = Image.new("RGB", (150, 100), (10, 20, 30))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    result = validate_image(data)
    assert result.format == "PNG"
    assert result.size == (150, 100)


def test_valid_webp():
    """WebP images must be accepted and format preserved."""
    from PIL import Image
    img = Image.new("RGB", (120, 80), (200, 100, 50))
    buf = io.BytesIO()
    img.save(buf, format="WEBP")
    data = buf.getvalue()
    result = validate_image(data)
    assert result.format == "WEBP"
    assert result.size == (120, 80)
