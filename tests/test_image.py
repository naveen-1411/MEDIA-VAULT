"""Regression tests for the existing image LSB implementation."""

import io

import numpy as np
import pytest
from PIL import Image

from backend.modules.crypto_utils import HEADER_SIZE
from backend.modules.image_stego import (
    decode_image,
    encode_image,
    image_capacity_bytes,
    image_psnr,
)


def png_bytes(size=(48, 48), seed=1234):
    rng = np.random.default_rng(seed)
    pixels = rng.integers(0, 256, (*size, 3), dtype=np.uint8)
    out = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(out, format="PNG")
    return out.getvalue()


def test_capacity_matches_existing_formula():
    image = Image.new("RGB", (32, 20), (10, 20, 30))

    assert image_capacity_bytes(image) == 32 * 20 * 3 // 8 - HEADER_SIZE - 44


@pytest.mark.parametrize("secret", [b"short text", b"\x00\xff\x10binary"])
def test_image_encode_extract_round_trip(secret):
    cover = png_bytes()

    stego = encode_image(cover, secret, "image password")

    assert stego[:8] == b"\x89PNG\r\n\x1a\n"
    assert decode_image(stego, "image_password" if False else "image password") == secret


def test_image_wrong_password_is_rejected():
    stego = encode_image(png_bytes(), b"secret", "right")

    with pytest.raises(ValueError, match="Decryption failed"):
        decode_image(stego, "wrong")


def test_image_oversized_payload_is_rejected():
    small = png_bytes((8, 8))
    capacity = image_capacity_bytes(Image.open(io.BytesIO(small)))

    with pytest.raises(ValueError, match="capacity exceeded"):
        encode_image(small, b"x" * (capacity + 100), "password")


def test_image_psnr_is_calculated_independently():
    original = np.full((16, 16, 3), 100, dtype=np.uint8)
    changed = original.copy()
    changed[0, 0, 0] = 101
    original_out = io.BytesIO()
    changed_out = io.BytesIO()
    Image.fromarray(original).save(original_out, format="PNG")
    Image.fromarray(changed).save(changed_out, format="PNG")

    mse = np.mean((original.astype(np.float64) - changed.astype(np.float64)) ** 2)
    expected = float("inf") if mse == 0 else 10 * np.log10((255.0 ** 2) / mse)

    assert abs(image_psnr(original_out.getvalue(), changed_out.getvalue()) - expected) < 1e-10


def test_image_invalid_input_is_rejected():
    with pytest.raises(Exception):
        encode_image(b"not an image", b"secret", "password")
