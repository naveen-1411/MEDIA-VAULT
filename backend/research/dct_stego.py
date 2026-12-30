"""Experimental 8x8 DCT/QIM image steganography.

This implementation operates on raw payload bytes and is intentionally separate
from the production AES-GCM LSB packet format.
"""

from __future__ import annotations

import io
import struct

import numpy as np
from PIL import Image
from scipy.fft import dct, idct


DCT_HEADER_SIZE = 4
QIM_STEP = 24.0
MID_FREQUENCY_POSITIONS = ((3, 4), (4, 3), (4, 4), (3, 5), (5, 3),
                            (5, 4), (4, 5), (2, 6), (6, 2), (6, 3))


def _luminance(image_bytes: bytes) -> np.ndarray:
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except Exception as exc:
        raise ValueError("Invalid image") from exc
    rgb = np.asarray(image, dtype=np.float64)
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def _blocks(luma: np.ndarray) -> int:
    h = luma.shape[0] - luma.shape[0] % 8
    w = luma.shape[1] - luma.shape[1] % 8
    return (h // 8) * (w // 8)


def dct_capacity(image_bytes: bytes) -> int:
    luma = _luminance(image_bytes)
    usable = _blocks(luma) * len(MID_FREQUENCY_POSITIONS)
    usable_bytes = max(0, (usable - DCT_HEADER_SIZE * 8) // 8)
    return usable_bytes


def _available_blocks(luma: np.ndarray) -> list[tuple[int, int]]:
    h = luma.shape[0] - luma.shape[0] % 8
    w = luma.shape[1] - luma.shape[1] % 8
    return [(y, x) for y in range(0, h, 8) for x in range(0, w, 8)]


def _qim(coefficient: float, bit: int) -> float:
    n = round(coefficient / QIM_STEP)
    if n % 2 != bit:
        candidates = (n - 1, n + 1)
        n = min(candidates, key=lambda value: abs(value * QIM_STEP - coefficient))
    return n * QIM_STEP


def _decode_bit(coefficient: float) -> int:
    return int(round(coefficient / QIM_STEP) % 2)


def encode_dct(image_bytes: bytes, payload: bytes) -> bytes:
    luma = _luminance(image_bytes)
    blocks = _available_blocks(luma)
    frame = len(payload).to_bytes(DCT_HEADER_SIZE, "big") + payload
    bit_count = len(frame) * 8
    positions = len(blocks) * len(MID_FREQUENCY_POSITIONS)
    if bit_count > positions:
        raise ValueError("DCT payload capacity exceeded")
    if len(blocks) == 0:
        raise ValueError("Image is too small for 8x8 DCT blocks")

    bits = np.unpackbits(np.frombuffer(frame, dtype=np.uint8))
    transformed = luma.copy()
    bit_index = 0
    h = luma.shape[0] - luma.shape[0] % 8
    w = luma.shape[1] - luma.shape[1] % 8
    reconstructed = np.zeros_like(luma)
    for y, x in blocks:
        block = luma[y:y + 8, x:x + 8] - 128.0
        coeff = dct(dct(block.T, norm="ortho").T, norm="ortho")
        for row, col in MID_FREQUENCY_POSITIONS:
            if bit_index < bit_count:
                coeff[row, col] = _qim(float(coeff[row, col]), int(bits[bit_index]))
                bit_index += 1
        reconstructed[y:y + 8, x:x + 8] = idct(idct(coeff.T, norm="ortho").T, norm="ortho") + 128.0

    if h < luma.shape[0] or w < luma.shape[1]:
        reconstructed[h:, :] = luma[h:, :]
        reconstructed[:, w:] = luma[:, w:]

    source = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    original = np.asarray(source, dtype=np.int16)
    luminance_delta = np.clip(reconstructed, 0, 255) - luma
    stego = np.clip(original.astype(np.float64) + luminance_delta[..., None], 0, 255).astype(np.uint8)
    # The delta is applied equally to channels, which preserves approximate luminance
    # and keeps the lossless PNG/cropped-image experiment deterministic.
    output = io.BytesIO()
    Image.fromarray(stego, "RGB").save(output, format="PNG")
    return output.getvalue()


def decode_dct(image_bytes: bytes) -> bytes:
    luma = _luminance(image_bytes)
    blocks = _available_blocks(luma)
    if not blocks:
        raise ValueError("No 8x8 DCT blocks available")
    positions = len(blocks) * len(MID_FREQUENCY_POSITIONS)
    all_bits: list[int] = []
    for y, x in blocks:
        block = luma[y:y + 8, x:x + 8] - 128.0
        coeff = dct(dct(block.T, norm="ortho").T, norm="ortho")
        for row, col in MID_FREQUENCY_POSITIONS:
            all_bits.append(_decode_bit(float(coeff[row, col])))
            if len(all_bits) >= positions:
                break
        if len(all_bits) >= positions:
            break
    if len(all_bits) < DCT_HEADER_SIZE * 8:
        raise ValueError("Truncated DCT payload")
    header_bits = np.asarray(all_bits[:DCT_HEADER_SIZE * 8], dtype=np.uint8)
    length = struct.unpack(">I", np.packbits(header_bits).tobytes())[0]
    total = (DCT_HEADER_SIZE + length) * 8
    if length > dct_capacity(image_bytes) or total > len(all_bits):
        raise ValueError("Invalid or truncated DCT payload")
    payload_bits = np.asarray(all_bits[DCT_HEADER_SIZE * 8:total], dtype=np.uint8)
    return np.packbits(payload_bits).tobytes()
