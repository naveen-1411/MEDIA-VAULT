"""Image PSNR and a small dependency-free SSIM implementation."""

from __future__ import annotations

import io

import numpy as np
from PIL import Image


def image_array(image_bytes: bytes) -> np.ndarray:
    try:
        return np.asarray(Image.open(io.BytesIO(image_bytes)).convert("RGB"), dtype=np.float64)
    except Exception as exc:
        raise ValueError("Invalid image") from exc


def psnr(original: bytes, modified: bytes, data_range: float = 255.0) -> float:
    a, b = image_array(original), image_array(modified)
    if a.shape != b.shape:
        raise ValueError("Image dimensions must match")
    mse = np.mean((a - b) ** 2)
    if mse == 0:
        return float("inf")
    return float(10 * np.log10(data_range ** 2 / mse))


def ssim(original: bytes, modified: bytes, data_range: float = 255.0) -> float:
    a, b = image_array(original), image_array(modified)
    if a.shape != b.shape:
        raise ValueError("Image dimensions must match")
    if min(a.shape[:2]) < 7:
        raise ValueError("Images must be at least 7x7")
    c1 = (0.01 * data_range) ** 2
    c2 = (0.03 * data_range) ** 2
    window = 7
    pad = window // 2
    ap = np.pad(a, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")
    bp = np.pad(b, ((pad, pad), (pad, pad), (0, 0)), mode="reflect")
    values = []
    for y in range(a.shape[0]):
        for x in range(a.shape[1]):
            wa = ap[y:y + window, x:x + window]
            wb = bp[y:y + window, x:x + window]
            for channel in range(3):
                x1, x2 = wa[..., channel], wb[..., channel]
                mu1, mu2 = x1.mean(), x2.mean()
                var1, var2 = x1.var(), x2.var()
                cov = np.mean((x1 - mu1) * (x2 - mu2))
                values.append((2 * mu1 * mu2 + c1) * (2 * cov + c2) /
                              ((mu1 ** 2 + mu2 ** 2 + c1) * (var1 + var2 + c2)))
    return float(np.mean(values))
