"""Optional numerical cross-checks. Run as a module from the repository root."""
import json
import math
import random
from fractions import Fraction

from . import statistics as local


def qualify():
    import numpy as np
    import scipy
    from scipy import stats

    seed = 400571
    tolerance = 1e-12
    results = {}

    def check(name, actual, expected):
        actual, expected = float(actual), float(expected)
        if not (math.isfinite(expected) and math.isclose(
                actual, expected, abs_tol=tolerance, rel_tol=tolerance)):
            raise AssertionError(f"{name}: {actual} vs {expected}")
        row = results.setdefault(name, {"checks": 0, "max_absolute_error": 0.0})
        row["checks"] += 1
        row["max_absolute_error"] = max(row["max_absolute_error"], abs(actual - expected))

    rng = random.Random(seed)
    for size in (2, 4, 8, 16, 32):
        for scale in (0.001, 1, 1000):
            a = [scale * x for x in rng.sample(range(-50, 50), size)]
            b = [scale * x for x in rng.sample(range(-50, 50), size + 1)]
            summary = local.describe(a)
            check("mean", summary["mean"], np.mean(a))
            check("sample_variance", summary["variance"], np.var(a, ddof=1))
            t = stats.ttest_ind(a, b, equal_var=True).statistic
            check("cohen_d", local.cohen_d(a, b), t * np.sqrt(1/size + 1/len(b)))
            for q in (0, .025, .25, .5, .975, 1):
                check("percentile", local.percentile(a, q), np.quantile(a, q, method="linear"))
            p = [0, .02, .02, 1] + [rng.random() for _ in a]
            for method, reference in (
                ("benjamini-hochberg", stats.false_discovery_control(p, method="bh")),
                ("bonferroni", [min(1, Fraction(str(x)) * len(p)) for x in p]),
            ):
                values = local.adjust_p_values(p, method)
                if len(values) != len(p):
                    raise AssertionError(method)
                for actual, expected in zip(values, reference):
                    check(method, actual, expected)

    # Replay identical draws. Integer data and power-of-two group sizes
    # make permutation ties exact in both implementations.
    for data in ([1]*8, [-5, -3, 0, 0, 1, 3, 5, 9], [1, 2, 3, 4, 5, 6, 7, 8]):
        draws = 256
        stream = random.Random(seed)
        samples = np.array([stream.choices(data, k=8) for _ in range(draws)])
        interval = local.bootstrap_mean_interval(data, seed=seed, resamples=draws)
        bounds = np.quantile(samples.mean(axis=1), [.025, .975])
        for key, value in zip(("lower", "upper"), bounds):
            check("bootstrap", interval[key], value)
        stream = random.Random(seed)
        rows = []
        for _ in range(draws):
            row = data.copy()
            stream.shuffle(row)
            rows.append(row)
        weights = np.repeat([.25, -.25], 4)
        null = np.array(rows) @ weights
        observed = np.dot(data, weights)
        for side, mask in (("greater", null >= observed), ("less", null <= observed),
                           ("two-sided", abs(null) >= abs(observed))):
            expected = (1 + np.count_nonzero(mask)) / (1 + draws)
            result = local.permutation_test_mean_difference(data[:4], data[4:], draws, seed, side)
            check("permutation", result["p_value"], expected)
            check("empirical", local.empirical_p_value(observed, null.tolist(), side)["p_value"], expected)
    return {"seed": seed, "numpy": np.__version__, "scipy": scipy.__version__,
            "absolute_and_relative_tolerance": tolerance, "results": results,
            "checks": sum(r["checks"] for r in results.values())}


if __name__ == "__main__":
    print(json.dumps(qualify(), indent=2, allow_nan=False))
