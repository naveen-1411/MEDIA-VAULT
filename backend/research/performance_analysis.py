"""Monotonic performance trial summaries."""

from __future__ import annotations

import statistics
import time
from collections.abc import Callable


def timed_trials(operation: Callable, trials: int = 5) -> dict:
    if trials < 1:
        raise ValueError("Trials must be positive")
    durations = []
    for _ in range(trials):
        started = time.perf_counter()
        operation()
        durations.append(time.perf_counter() - started)
    return {
        "trials": trials,
        "mean_seconds": statistics.fmean(durations),
        "min_seconds": min(durations),
        "max_seconds": max(durations),
        "standard_deviation_seconds": statistics.pstdev(durations) if len(durations) > 1 else 0.0,
    }
