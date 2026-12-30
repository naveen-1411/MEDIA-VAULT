"""Regression tests for the existing video LSB implementation."""

import os
import tempfile

import cv2
import numpy as np
import pytest

from backend.modules.video_stego import (
    decode_video,
    encode_video,
    video_capacity_bytes,
)


def ffv1_avi_bytes(frames=2, size=(64, 64)):
    path = tempfile.mktemp(suffix=".avi")
    writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"FFV1"), 25, size)
    if not writer.isOpened():
        pytest.skip("FFV1 video writer is unavailable")
    rng = np.random.default_rng(1234)
    for _ in range(frames):
        writer.write(rng.integers(0, 256, (*size[::-1], 3), dtype=np.uint8))
    writer.release()
    try:
        with open(path, "rb") as handle:
            return handle.read()
    finally:
        os.unlink(path)


@pytest.fixture
def ffv1_avi():
    return ffv1_avi_bytes()


def test_ffv1_is_available(ffv1_avi):
    path = tempfile.mktemp(suffix=".avi")
    with open(path, "wb") as handle:
        handle.write(ffv1_avi)
    capture = cv2.VideoCapture(path)
    assert capture.isOpened()
    capture.release()
    os.unlink(path)


def test_video_capacity_and_round_trip(ffv1_avi):
    path = tempfile.mktemp(suffix=".avi")
    with open(path, "wb") as handle:
        handle.write(ffv1_avi)
    capture = cv2.VideoCapture(path)
    total = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        total += frame.size
    capture.release()
    os.unlink(path)

    assert video_capacity_bytes(ffv1_avi) == total // 8 - 12 - 44
    stego = encode_video(ffv1_avi, b"video secret", "password")
    assert decode_video(stego, "password") == b"video secret"


def test_video_wrong_password_is_rejected(ffv1_avi):
    stego = encode_video(ffv1_avi, b"secret", "right")

    with pytest.raises(ValueError, match="Decryption failed"):
        decode_video(stego, "wrong")


def test_video_oversized_payload_is_rejected(ffv1_avi):
    capacity = video_capacity_bytes(ffv1_avi)

    with pytest.raises(ValueError, match="capacity exceeded"):
        encode_video(ffv1_avi, b"x" * (capacity + 100), "password")


def test_video_invalid_input_is_rejected():
    with pytest.raises((ValueError, cv2.error)):
        encode_video(b"not a video", b"secret", "password")


def test_video_encode_temp_files_are_cleaned(ffv1_avi):
    temp_dir = tempfile.gettempdir()
    before = set(os.listdir(temp_dir))

    encode_video(ffv1_avi, b"secret", "password")

    added = set(os.listdir(temp_dir)) - before
    assert not [name for name in added if name.lower().endswith(".avi")]
