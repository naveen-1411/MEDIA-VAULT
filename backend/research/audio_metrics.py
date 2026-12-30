"""Audio research metrics."""

from __future__ import annotations

import io

import numpy as np
import soundfile as sf


def audio_info(audio_bytes: bytes) -> tuple[np.ndarray, int]:
    data, rate = sf.read(io.BytesIO(audio_bytes), dtype="float64", always_2d=True)
    return data, rate


def snr_db(original: bytes, modified: bytes) -> float:
    a, rate1 = audio_info(original)
    b, rate2 = audio_info(modified)
    if rate1 != rate2 or a.shape != b.shape:
        raise ValueError("Audio arrays and sample rates must match")
    noise = a - b
    noise_power = float(np.mean(noise ** 2))
    if noise_power == 0:
        return float("inf")
    return float(10 * np.log10(float(np.mean(a ** 2)) / noise_power))


def audio_summary(audio_bytes: bytes) -> dict:
    data, rate = audio_info(audio_bytes)
    return {
        "sample_rate": rate,
        "frames": int(data.shape[0]),
        "channels": int(data.shape[1]),
        "samples": int(data.size),
        "duration_seconds": float(data.shape[0] / rate),
        "file_size": len(audio_bytes),
    }
