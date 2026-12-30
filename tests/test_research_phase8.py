"""Phase 8 research module tests."""

import io

import numpy as np
import pytest
from PIL import Image
import soundfile as sf

from backend.research.dct_stego import dct_capacity, decode_dct, encode_dct
from backend.research.image_metrics import psnr, ssim
from backend.research.audio_metrics import snr_db
from backend.research.capacity_analysis import capacity_utilization
from backend.research.performance_analysis import timed_trials
from backend.research.steganalysis import analyze_image
from backend.research.experiment_runner import run_dct_experiment
from backend.research.report_generator import experiment_csv, experiment_pdf


def png_bytes(size=(64, 64), seed=123):
    rng = np.random.default_rng(seed)
    pixels = rng.integers(0, 256, (*size, 3), dtype=np.uint8)
    out = io.BytesIO()
    Image.fromarray(pixels, "RGB").save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize("payload", [b"", b"a", b"short payload"])
def test_dct_round_trip(payload):
    cover = png_bytes()
    stego = encode_dct(cover, payload)
    assert decode_dct(stego) == payload


def test_dct_capacity_and_oversize():
    cover = png_bytes((32, 32))
    capacity = dct_capacity(cover)
    assert capacity >= 0
    with pytest.raises(ValueError, match="capacity"):
        encode_dct(cover, b"x" * (capacity + 1))


def test_dct_invalid_image():
    with pytest.raises(ValueError):
        encode_dct(b"bad", b"x")


def test_psnr_ssim_known_values():
    first = png_bytes((16, 16))
    assert psnr(first, first) == float("inf")
    assert 0.0 <= ssim(first, first) <= 1.0000001


def test_snr_known():
    original = np.full((100, 1), 0.5)
    modified = np.full((100, 1), 0.55)
    a, b = io.BytesIO(), io.BytesIO()
    sf.write(a, original, 8000, format="WAV")
    sf.write(b, modified, 8000, format="WAV")
    value = snr_db(a.getvalue(), b.getvalue())
    assert np.isfinite(value)


def test_capacity_utilization():
    result = capacity_utilization(25, 100, 1000)
    assert result["remaining_capacity"] == 75
    assert result["capacity_utilization_percent"] == 25


def test_timed_trials():
    result = timed_trials(lambda: sum(range(10)), trials=3)
    assert result["trials"] == 3
    assert result["mean_seconds"] >= 0


def test_steganalysis_output():
    result = analyze_image(png_bytes())
    assert 0 <= result["lsb_zero_proportion"] <= 1
    assert "limitations" in result


def test_experiment_runner_and_reports():
    result = run_dct_experiment(png_bytes(), b"test")
    assert result["extraction_verified"]
    assert b"experiment_id" in experiment_csv([result])
    assert experiment_pdf([result]).startswith(b"%PDF")
