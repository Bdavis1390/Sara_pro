"""Small, dependency-free statistical utilities with explicit assumptions."""

from __future__ import annotations

import math
import random
import statistics
from typing import Iterable, Sequence


MAX_PERMUTATIONS = 100_000
MAX_PERMUTATION_WORK = 1_000_000


class StatisticsError(ValueError):
    """Invalid statistical input or an unsupported inference."""


def _numbers(values: Iterable[float], name: str, minimum_count: int = 0) -> list[float]:
    result = []
    for value in values:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise StatisticsError(f"{name} must contain only finite numbers")
        try:
            number = float(value)
        except (OverflowError, ValueError) as exc:
            raise StatisticsError(f"{name} must contain only finite numbers") from exc
        if not math.isfinite(number):
            raise StatisticsError(f"{name} must contain only finite numbers")
        result.append(number)
    if len(result) < minimum_count:
        raise StatisticsError(f"{name} requires at least {minimum_count} observations")
    return result


def describe(values: Iterable[float]) -> dict[str, float | int | None]:
    data = _numbers(values, "values")
    if not data:
        return {"n": 0, "mean": None, "variance": None, "minimum": None, "maximum": None}
    try:
        mean = statistics.mean(data)
        variance = statistics.variance(data) if len(data) > 1 else None
    except OverflowError as exc:
        raise StatisticsError("sample variance exceeds finite floating-point range") from exc
    return {
        "n": len(data),
        "mean": mean,
        "variance": variance,
        "minimum": min(data),
        "maximum": max(data),
    }


def empirical_p_value(observed: float, null_values: Sequence[float], alternative: str) -> dict[str, float | int | str]:
    """Use the finite-resampling +1 estimator; two-sided tests are centered at zero."""

    observed_values = _numbers([observed], "observed", 1)
    null = _numbers(null_values, "null_values", 1)
    if alternative not in {"greater", "less", "two-sided"}:
        raise StatisticsError("alternative must be greater, less, or two-sided")
    value = observed_values[0]
    if alternative == "greater":
        extreme = sum(item >= value for item in null)
    elif alternative == "less":
        extreme = sum(item <= value for item in null)
    else:
        extreme = sum(abs(item) >= abs(value) for item in null)


    return {
        "p_value": (extreme + 1) / (len(null) + 1),
        "extreme_count": extreme,
        "resamples": len(null),
        "alternative": alternative,
        "tie_rule": "inclusive",
        "degenerate_null": len(set(null)) == 1,
        "estimator": "(extreme_count + 1) / (resamples + 1)",
    }


def permutation_test_mean_difference(
    group_a: Sequence[float],
    group_b: Sequence[float],
    permutations: int,
    seed: int,
    alternative: str = "two-sided",
) -> dict[str, float | int | str | bool]:
    """Monte Carlo label-permutation test for independent groups.

    Permuting labels assumes exchangeability under the null. Ties are included
    in the tail count and the finite-resampling +1 estimator is used.
    """

    a = _numbers(group_a, "group_a", 1)
    b = _numbers(group_b, "group_b", 1)
    if isinstance(permutations, bool) or not isinstance(permutations, int) or not 1 <= permutations <= MAX_PERMUTATIONS:
        raise StatisticsError(f"permutations must be between 1 and {MAX_PERMUTATIONS}")
    if (len(a) + len(b)) * permutations > MAX_PERMUTATION_WORK:
        raise StatisticsError("permutation work exceeds resource limit")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise StatisticsError("seed must be an integer")
    if alternative not in {"greater", "less", "two-sided"}:
        raise StatisticsError("alternative must be greater, less, or two-sided")
    pooled = a + b
    observed = math.fsum(value / len(a) for value in a) - math.fsum(value / len(b) for value in b)
    if not math.isfinite(observed):
        raise StatisticsError("observed mean difference exceeds finite floating-point range")
    rng = random.Random(seed)
    null = []
    for _ in range(permutations):
        shuffled = list(pooled)
        rng.shuffle(shuffled)
        difference = (
            math.fsum(value / len(a) for value in shuffled[:len(a)])
            - math.fsum(value / len(b) for value in shuffled[len(a):])
        )
        if not math.isfinite(difference):
            raise StatisticsError("permuted mean difference exceeds finite floating-point range")
        null.append(difference)
    if alternative == "greater":
        extreme = sum(value >= observed for value in null)
    elif alternative == "less":
        extreme = sum(value <= observed for value in null)
    else:
        extreme = sum(abs(value) >= abs(observed) for value in null)
    return {
        "observed_mean_difference": observed,
        "p_value": (extreme + 1) / (permutations + 1),
        "extreme_count": extreme,
        "resamples": permutations,
        "seed": seed,
        "alternative": alternative,
        "tie_rule": "inclusive",
        "degenerate_null": len(set(null)) == 1,
        "exchangeability_assumption": True,
    }


def cohen_d(group_a: Sequence[float], group_b: Sequence[float]) -> float:
    """Pooled-standard-deviation Cohen's d for independent groups."""

    a = _numbers(group_a, "group_a", 2)
    b = _numbers(group_b, "group_b", 2)
    va = describe(a)["variance"]
    vb = describe(b)["variance"]
    assert isinstance(va, float) and isinstance(vb, float)
    pooled_variance = ((len(a) - 1) * va + (len(b) - 1) * vb) / (len(a) + len(b) - 2)
    if not math.isfinite(pooled_variance) or pooled_variance <= 0:
        raise StatisticsError("Cohen's d is undefined for a zero pooled variance")
    mean_difference = math.fsum(item / len(a) for item in a) - math.fsum(item / len(b) for item in b)
    if not math.isfinite(mean_difference):
        raise StatisticsError("mean difference exceeds finite floating-point range")
    return mean_difference / math.sqrt(pooled_variance)


def percentile(values: Sequence[float], probability: float) -> float:
    data = sorted(_numbers(values, "values", 1))
    p = _numbers([probability], "probability", 1)[0]
    if not 0 <= p <= 1:
        raise StatisticsError("probability must be in [0, 1]")
    position = (len(data) - 1) * p
    lower = math.floor(position)
    upper = math.ceil(position)
    fraction = position - lower
    return data[lower] * (1 - fraction) + data[upper] * fraction


def bootstrap_mean_interval(
    values: Sequence[float], confidence: float = 0.95, resamples: int = 2000, seed: int = 0
) -> dict[str, float | int | str]:
    """Percentile bootstrap interval for the mean; assumes iid observations."""

    data = _numbers(values, "values", 2)
    confidence_value = _numbers([confidence], "confidence", 1)[0]
    if not 0 < confidence_value < 1:
        raise StatisticsError("confidence must be in (0, 1)")
    if isinstance(resamples, bool) or not isinstance(resamples, int) or not 100 <= resamples <= 100_000:
        raise StatisticsError("resamples must be an integer from 100 to 100000")
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise StatisticsError("seed must be an integer")
    rng = random.Random(seed)
    if len(data) * resamples > MAX_PERMUTATION_WORK:
        raise StatisticsError("bootstrap work exceeds resource limit")
    means = [
        statistics.mean(rng.choices(data, k=len(data)))
        for _ in range(resamples)
    ]
    alpha = (1 - confidence_value) / 2
    return {
        "lower": percentile(means, alpha),
        "upper": percentile(means, 1 - alpha),
        "confidence": confidence_value,
        "resamples": resamples,
        "seed": seed,
        "method": "percentile bootstrap; iid assumption",
    }


def adjust_p_values(p_values: Sequence[float], method: str) -> list[float]:
    """Return multiplicity-adjusted p-values in original order."""

    values = _numbers(p_values, "p_values")
    if not values:
        return []
    if any(value < 0 or value > 1 for value in values):
        raise StatisticsError("p-values must be in [0, 1]")
    if method not in {"bonferroni", "benjamini-hochberg"}:
        raise StatisticsError("method must be bonferroni or benjamini-hochberg")
    count = len(values)
    if method == "bonferroni":
        return [min(1.0, value * count) for value in values]
    ordered = sorted(enumerate(values), key=lambda pair: (pair[1], pair[0]))
    adjusted = [0.0] * count
    running = 1.0
    for rank_index in range(count - 1, -1, -1):
        original_index, value = ordered[rank_index]
        rank = rank_index + 1
        running = min(running, value * count / rank)
        adjusted[original_index] = min(1.0, running)
    return adjusted


def sensitivity_range(results: Sequence[float]) -> dict[str, float | int]:
    values = _numbers(results, "results", 1)
    result_range = max(values) - min(values)
    if not math.isfinite(result_range):
        raise StatisticsError("sensitivity range exceeds finite floating-point range")
    return {"n": len(values), "minimum": min(values), "maximum": max(values), "range": result_range}


def comparison_tracking(planned_ids: Sequence[str], executed_ids: Sequence[str]) -> dict[str, object]:
    """Keep planned and executed comparisons distinct; unplanned tests are exploratory."""

    if any(not isinstance(value, str) or not value.strip() for value in (*planned_ids, *executed_ids)):
        raise StatisticsError("comparison identifiers must be non-empty strings")
    if len(set(planned_ids)) != len(planned_ids) or len(set(executed_ids)) != len(executed_ids):
        raise StatisticsError("comparison identifiers must be unique")
    planned = set(planned_ids)
    executed = set(executed_ids)
    return {
        "planned": list(planned_ids),
        "executed": list(executed_ids),
        "unexecuted_planned": sorted(planned - executed),
        "unplanned_exploratory": sorted(executed - planned),
        "claim_promotion_allowed": False,
    }
