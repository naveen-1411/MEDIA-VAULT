"""Educational statistical observations for images.

These results are anomalies, not proofs of hidden data or reliable detection.
"""

from __future__ import annotations

import io

import numpy as np
from PIL import Image
from scipy.stats import chisquare


def analyze_image(image_bytes: bytes) -> dict:
    try:
        image = np.asarray(Image.open(io.BytesIO(image_bytes)).convert("RGB"))
    except Exception as exc:
        raise ValueError("Invalid image") from exc
    gray = (0.299 * image[..., 0] + 0.587 * image[..., 1] + 0.114 * image[..., 2]).astype(np.uint8)
    lsb = (gray & 1).reshape(-1)
    histogram = np.bincount(gray.reshape(-1), minlength=256)
    even = histogram[0::2]
    odd = histogram[1::2]
    pairs = even + odd
    observed = np.concatenate((even, odd))
    expected = np.concatenate((pairs / 2, pairs / 2))
    if np.all(observed == 0):
        chi_statistic, chi_p_value = 0.0, 1.0
    else:
        chi = chisquare(observed, f_exp=np.maximum(expected, 1e-12))
        chi_statistic, chi_p_value = float(chi.statistic), float(chi.pvalue)
    adjacent = np.abs(gray[:, :-1].astype(np.int16) - gray[:, 1:].astype(np.int16))
    pairs = np.diff(gray.astype(np.int16), axis=1).reshape(-1)
    return {
        "lsb_zero_proportion": float(np.mean(lsb == 0)),
        "lsb_one_proportion": float(np.mean(lsb == 1)),
        "chi_square_statistic": chi_statistic,
        "chi_square_p_value": chi_p_value,
        "adjacent_pixel_mean_absolute_difference": float(np.mean(adjacent)),
        "pixel_pair_difference_mean": float(np.mean(pairs)),
        "pixel_pair_difference_standard_deviation": float(np.std(pairs)),
        "histogram_peak_count": int(np.count_nonzero(histogram)),
        "interpretation": "Statistical anomaly only; not proof of steganography.",
        "limitations": "False positives and false negatives are possible; chi-square assumptions depend on the image.",
    }
