"""Bounded local microbenchmarks for the standard-library statistical helpers."""

from __future__ import annotations

import json
import platform
import statistics
import sys
import time
import tracemalloc

from .statistics import describe, permutation_test_mean_difference


def _measure(callable_, repetitions: int) -> dict[str, object]:
    samples = []
    peaks = []
    outputs = []
    for _ in range(repetitions):
        tracemalloc.start()
        started = time.perf_counter()
        outputs.append(callable_())
        samples.append(time.perf_counter() - started)
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        peaks.append(peak)
    encoded = [json.dumps(output, sort_keys=True, allow_nan=False) for output in outputs]
    return {
        "repetitions": repetitions,
        "runtime_seconds": samples,
        "median_runtime_seconds": statistics.median(samples),
        "peak_traced_memory_bytes": max(peaks),
        "deterministic_outputs_agree": len(set(encoded)) == 1,
    }


def run_benchmarks(size: int = 10_000, repetitions: int = 3) -> dict[str, object]:
    if isinstance(size, bool) or not isinstance(size, int) or not 100 <= size <= 100_000:
        raise ValueError("size must be an integer from 100 to 100000")
    if isinstance(repetitions, bool) or not isinstance(repetitions, int) or not 2 <= repetitions <= 5:
        raise ValueError("repetitions must be an integer from 2 to 5")
    values = list(range(size))
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "input_sizes": {"descriptive_observations": size, "permutation_group_size_each": 40,
                        "permutation_resamples": 500},
        "descriptive": _measure(lambda: describe(values), repetitions),
        "permutation": _measure(
            lambda: permutation_test_mean_difference(
                list(range(40)), list(range(40, 80)), 500, seed=20261229
            ),
            repetitions,
        ),
        "scope": "local microbenchmark; not a cross-platform performance guarantee",
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2, sort_keys=True, allow_nan=False))
