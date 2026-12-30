"""Regression tests for the existing audio LSB implementation."""

import io

import numpy as np
import pytest
import soundfile as sf

from backend.modules.crypto_utils import HEADER_SIZE
from backend.modules.audio_stego import (
    audio_capacity_bytes,
    audio_snr_db,
    decode_audio,
    encode_audio,
)


def wav_bytes(channels=2, frames=4096, seed=1234):
    rng = np.random.default_rng(seed)
    data = rng.integers(-20000, 20000, (frames, channels), dtype=np.int16)
    out = io.BytesIO()
    sf.write(out, data, 8000, format="WAV", subtype="PCM_16")
    return out.getvalue()


def test_audio_capacity_matches_existing_formula():
    audio = wav_bytes(channels=2)
    data, _ = sf.read(io.BytesIO(audio), dtype="int16", always_2d=True)

    assert audio_capacity_bytes(audio) == data.size // 8 - HEADER_SIZE - 44


@pytest.mark.parametrize("secret", [b"audio text", b"\x00\x01\xfe\xff"])
def test_audio_encode_extract_round_trip(secret):
    cover = wav_bytes()

    stego = encode_audio(cover, secret, "audio password")
    data, _ = sf.read(io.BytesIO(stego), dtype="int16", always_2d=True)

    assert data.dtype in (np.dtype("int16"), np.dtype("float64"))
    assert decode_audio(stego, "audio password") == secret


def test_audio_wrong_password_is_rejected():
    stego = encode_audio(wav_bytes(), b"secret", "right")

    with pytest.raises(ValueError, match="Decryption failed"):
        decode_audio(stego, "wrong")


def test_audio_oversized_payload_is_rejected():
    small = wav_bytes(frames=128)
    capacity = audio_capacity_bytes(small)

    with pytest.raises(ValueError, match="capacity exceeded"):
        encode_audio(small, b"x" * (capacity + 100), "password")


def test_audio_snr_is_calculated_independently():
    original = np.linspace(-1000, 1000, 1000, dtype=np.float64)
    modified = original + 1
    original_out = io.BytesIO()
    modified_out = io.BytesIO()
    sf.write(original_out, original, 8000, format="WAV", subtype="PCM_16")
    sf.write(modified_out, modified, 8000, format="WAV", subtype="PCM_16")
    a, _ = sf.read(io.BytesIO(original_out.getvalue()), dtype="float64", always_2d=True)
    b, _ = sf.read(io.BytesIO(modified_out.getvalue()), dtype="float64", always_2d=True)
    noise = a.reshape(-1) - b.reshape(-1)
    signal = a.reshape(-1)
    expected = float("inf") if np.mean(noise ** 2) == 0 else 10 * np.log10(
        np.mean(signal ** 2) / np.mean(noise ** 2)
    )

    assert abs(audio_snr_db(original_out.getvalue(), modified_out.getvalue()) - expected) < 1e-10


def test_audio_invalid_input_is_rejected():
    with pytest.raises(Exception):
        encode_audio(b"not audio", b"secret", "password")
