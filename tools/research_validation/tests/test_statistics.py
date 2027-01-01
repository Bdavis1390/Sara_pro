import unittest

from tools.research_validation.statistics import (
    StatisticsError,
    adjust_p_values,
    bootstrap_mean_interval,
    cohen_d,
    comparison_tracking,
    describe,
    empirical_p_value,
    permutation_test_mean_difference,
    sensitivity_range,
)


class StatisticsTests(unittest.TestCase):
    def test_descriptive_hand_calculation_and_empty_singleton_constant(self):
        self.assertEqual(describe([1, 2, 3]), {
            "n": 3, "mean": 2.0, "variance": 1.0, "minimum": 1.0, "maximum": 3.0,
        })
        self.assertIsNone(describe([])["mean"])
        self.assertIsNone(describe([7])["variance"])
        self.assertEqual(describe([7, 7, 7])["variance"], 0.0)

    def test_large_negative_and_invalid_numerical_values(self):
        self.assertEqual(describe([-3, -1])["mean"], -2.0)
        self.assertEqual(describe([1e308, 1e308])["mean"], 1e308)
        with self.assertRaises(StatisticsError):
            describe([-1.7e308, -1.7e308, 1.7e308])
        for values in ([float("nan")], [float("inf")], [True], [10**1000]):
            with self.subTest(values=values), self.assertRaises(StatisticsError):
                describe(values)

    def test_empirical_pvalue_inclusive_ties_and_plus_one_correction(self):
        greater = empirical_p_value(3, [1, 2, 3, 4], "greater")
        self.assertEqual(greater["extreme_count"], 2)
        self.assertEqual(greater["p_value"], 3 / 5)
        self.assertEqual(empirical_p_value(100, [1, 2], "greater")["p_value"], 1 / 3)
        self.assertEqual(empirical_p_value(-3, [-3, 0, 1], "two-sided")["extreme_count"], 1)
        self.assertEqual(empirical_p_value(2, [0, 1, 2], "less")["extreme_count"], 3)
        self.assertTrue(empirical_p_value(5, [1, 1], "greater")["degenerate_null"])
        with self.assertRaises(StatisticsError):
            empirical_p_value(1, [], "greater")
        with self.assertRaises(StatisticsError):
            empirical_p_value(1, [0], "causal")

    def test_effect_size_and_degenerate_sample(self):
        self.assertAlmostEqual(cohen_d([2, 4, 6], [0, 2, 4]), 1.0)
        with self.assertRaises(StatisticsError):
            cohen_d([1, 1], [2, 2])
        with self.assertRaises(StatisticsError):
            cohen_d([1], [2, 3])

    def test_bootstrap_seed_repeatability_and_confidence_bounds(self):
        first = bootstrap_mean_interval([1, 2, 3, 4], resamples=500, seed=42)
        self.assertEqual(first, bootstrap_mean_interval([1, 2, 3, 4], resamples=500, seed=42))
        self.assertLessEqual(first["lower"], 2.5)
        self.assertGreaterEqual(first["upper"], 2.5)
        with self.assertRaises(StatisticsError):
            bootstrap_mean_interval([1], resamples=500)

    def test_bonferroni_and_benjamini_hochberg(self):
        values = [0.01, 0.04, 0.03]
        self.assertEqual(adjust_p_values(values, "bonferroni"), [0.03, 0.12, 0.09])
        adjusted = adjust_p_values(values, "benjamini-hochberg")
        self.assertEqual(adjusted, [0.03, 0.04, 0.04])
        self.assertEqual(adjust_p_values([], "bonferroni"), [])
        with self.assertRaises(StatisticsError):
            adjust_p_values([1.1], "bonferroni")

    def test_seeded_permutation_test_is_repeatable_and_bounded(self):
        first = permutation_test_mean_difference([1, 2, 3], [4, 5, 6], 1000, 17)
        self.assertEqual(first, permutation_test_mean_difference([1, 2, 3], [4, 5, 6], 1000, 17))
        self.assertGreater(first["p_value"], 0)
        self.assertTrue(first["exchangeability_assumption"])
        with self.assertRaises(StatisticsError):
            permutation_test_mean_difference([], [1], 10, 1)
        with self.assertRaises(StatisticsError):
            permutation_test_mean_difference([1] * 6, [2] * 6, 100_000, 1)

    def test_sensitivity_and_planned_executed_comparison_tracking(self):
        self.assertEqual(sensitivity_range([-2, 0, 3]), {
            "n": 3, "minimum": -2.0, "maximum": 3.0, "range": 5.0,
        })
        tracking = comparison_tracking(["a", "b"], ["a", "explore"])
        self.assertEqual(tracking["unexecuted_planned"], ["b"])
        self.assertEqual(tracking["unplanned_exploratory"], ["explore"])
        self.assertFalse(tracking["claim_promotion_allowed"])
        with self.assertRaises(StatisticsError):
            comparison_tracking(["a", "a"], [])


if __name__ == "__main__":
    unittest.main()
