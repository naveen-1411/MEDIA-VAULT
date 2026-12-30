"""Orchestrates reproducible, non-secret research experiments."""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from backend.research.dct_stego import dct_capacity, decode_dct, encode_dct


def run_dct_experiment(image_bytes: bytes, payload: bytes) -> dict:
    started = time.perf_counter()
    stego = encode_dct(image_bytes, payload)
    embed_seconds = time.perf_counter() - started
    started = time.perf_counter()
    extracted = decode_dct(stego)
    extract_seconds = time.perf_counter() - started
    capacity = dct_capacity(image_bytes)
    return {
        "experiment_id": str(uuid.uuid4()),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "carrier_type": "image",
        "algorithm": "experimental DCT/QIM",
        "payload_size": len(payload),
        "capacity": capacity,
        "capacity_utilization_percent": 100 * len(payload) / capacity if capacity else 0.0,
        "embedding_seconds": embed_seconds,
        "extraction_seconds": extract_seconds,
        "extraction_verified": extracted == payload,
    }
