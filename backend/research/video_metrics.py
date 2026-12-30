"""Video frame quality measurements."""

from __future__ import annotations

import os
import tempfile

import cv2
import numpy as np


def read_frames(video_bytes: bytes) -> list[np.ndarray]:
    temp = tempfile.NamedTemporaryFile(suffix=".avi", delete=False)
    temp.write(video_bytes)
    temp.close()
    capture = cv2.VideoCapture(temp.name)
    frames = []
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            frames.append(frame)
    finally:
        capture.release()
        os.unlink(temp.name)
    if not capture.isOpened():
        raise ValueError("Unable to decode video")
    return frames


def frame_psnr(original: np.ndarray, modified: np.ndarray) -> float:
    if original.shape != modified.shape:
        raise ValueError("Frame dimensions must match")
    mse = float(np.mean((original.astype(np.float64) - modified.astype(np.float64)) ** 2))
    return float("inf") if mse == 0 else float(10 * np.log10(255 ** 2 / mse))


def video_quality(original_bytes: bytes, modified_bytes: bytes) -> dict:
    original = read_frames(original_bytes)
    modified = read_frames(modified_bytes)
    if not original or not modified:
        raise ValueError("Video contains no decodable frames")
    if len(original) != len(modified):
        raise ValueError("Frame counts differ")
    values = [frame_psnr(a, b) for a, b in zip(original, modified)]
    finite = [value for value in values if np.isfinite(value)]
    return {
        "frame_count": len(original),
        "dimensions": [int(original[0].shape[1]), int(original[0].shape[0])],
        "frame_psnr": values,
        "average_psnr": float(np.mean(finite)) if finite else float("inf"),
        "original_file_size": len(original_bytes),
        "modified_file_size": len(modified_bytes),
    }
