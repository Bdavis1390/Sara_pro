import copy
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.decipherment_harness.harness import (
    HarnessError,
    analyze_tokens,
    comparator_difference_vector,
    conditional_entropy_bits,
    first_order_markov_surrogate,
    generate_null_models,
    load_manifest,
    ngram_counts,
    positional_profiles,
    repetition_statistics,
    shuffled_surrogate,
    tokenize,
    unigram_entropy_bits,
    validate_benchmark_manifest,
)


class DeciphermentHarnessTests(unittest.TestCase):
    def setUp(self):
        self.manifest = json.loads(Path(__file__).with_name("example.json").read_text())

    def test_tokenize_preserves_unicode_tokens_and_only_splits_whitespace(self):
        self.assertEqual(tokenize("𓀀\t𓀁\n𓀀"), ["𓀀", "𓀁", "𓀀"])
        with self.assertRaises(HarnessError):
            tokenize(None)
        with self.assertRaises(HarnessError):
            tokenize("a" * 1_000_001)

    def test_unigram_entropy_known_values(self):
        self.assertAlmostEqual(unigram_entropy_bits(["a", "b"]), 1.0)
        self.assertEqual(unigram_entropy_bits([]), 0.0)

    def test_conditional_entropy_known_values(self):
        self.assertEqual(conditional_entropy_bits(["a", "b", "a", "b"]), 0.0)
        self.assertEqual(conditional_entropy_bits(["a", "a", "b"]), 1.0)

    def test_conditional_entropy_matches_joint_minus_context(self):
        # Use a separate entropy identity on non-circular pairs, including ties.
        from collections import Counter
        from itertools import product

        def entropy(values):
            n = len(values)
            return math.log2(n) - sum(c * math.log2(c) for c in Counter(values).values()) / n

        for length in range(2, 8):
            for tokens in product(("a", "b"), repeat=length):
                pairs = list(zip(tokens, tokens[1:]))
                expected = entropy(pairs) - entropy(tokens[:-1])
                self.assertAlmostEqual(conditional_entropy_bits(tokens), expected, msg=str(tokens))

    def test_deterministic_cycle_preserves_wraparound_transition(self):
        tokens = ["a", "b", "c"] * 4
        successor = {"a": "b", "b": "c", "c": "a"}
        for seed in (0, 1, 42):
            sample = first_order_markov_surrogate(tokens, seed)
            self.assertEqual(len(sample), len(tokens))
            self.assertEqual(sample[1:], [successor[token] for token in sample[:-1]])

    def test_ngram_counts_and_repetitions(self):
        counts = ngram_counts(["a", "b", "a", "b"], 2)
        self.assertEqual(counts[("a", "b")], 2)
        self.assertEqual(counts[("b", "a")], 1)
        self.assertEqual(
            repetition_statistics(["a", "b", "a", "b"], 2)["2"],
            [{"tokens": ["a", "b"], "count": 2}],
        )

    def test_position_profiles_have_requested_bins(self):
        self.assertEqual(positional_profiles(["a", "b", "a", "c"], 2), {
            "a": [1, 1],
            "b": [1, 0],
            "c": [0, 1],
        })

    def test_analyze_reports_structure_without_translation_claim(self):
        report = validate_benchmark_manifest(self.manifest)
        self.assertEqual(report["diagnostics"]["inventory_size"], 3)
        self.assertFalse(report["semantic_decipherment_claim"])
        self.assertFalse(report["contamination"]["blind_decipherment_claim_allowed"])

    def test_shuffled_surrogate_is_deterministic_and_preserves_inventory(self):
        tokens = self.manifest["tokens"]
        first = shuffled_surrogate(tokens, 42)
        self.assertEqual(first, shuffled_surrogate(tokens, 42))
        self.assertCountEqual(first, tokens)
        self.assertNotEqual(first, shuffled_surrogate(tokens, 43))

    def test_circular_markov_surrogate_is_deterministic_and_length_preserving(self):
        tokens = ["a", "b", "c", "a"]
        first = first_order_markov_surrogate(tokens, 9)
        self.assertEqual(first, first_order_markov_surrogate(tokens, 9))
        self.assertEqual(len(first), len(tokens))
        self.assertTrue(set(first).issubset(set(tokens)))
        permitted = set(zip(tokens, tokens[1:]))
        permitted.add((tokens[-1], tokens[0]))
        self.assertTrue(all(pair in permitted for pair in zip(first, first[1:])))

    def test_null_model_batch_repeats_exactly_for_same_seed(self):
        tokens = ["a", "b", "a", "c", "b"]
        self.assertEqual(generate_null_models(tokens, 3, 7), generate_null_models(tokens, 3, 7))

    def test_surrogate_limits_fail_closed(self):
        with self.assertRaises(HarnessError):
            generate_null_models(["a"] * 501, 1000, 1)
        with self.assertRaises(HarnessError):
            shuffled_surrogate(["a"], True)

    def test_comparator_difference_vector_is_key_stable(self):
        self.assertEqual(
            comparator_difference_vector({"entropy": 1.5, "skew": 4}, {"skew": 1, "entropy": 0.5}),
            {"entropy": 1.0, "skew": 3.0},
        )

    def test_comparator_difference_rejects_mismatched_and_nonfinite_values(self):
        with self.assertRaises(HarnessError):
            comparator_difference_vector({"a": 1}, {"b": 1})
        with self.assertRaises(HarnessError):
            comparator_difference_vector({"a": math.nan}, {"a": 1})
        with self.assertRaises(HarnessError):
            comparator_difference_vector({"a": 10**10000}, {"a": 1})

    def test_contamination_classes_are_consistent_and_claim_bounded(self):
        record = copy.deepcopy(self.manifest)
        record["contamination"].update(
            contamination_class="C2_RETROSPECTIVE",
            target_translation_exposure="EXPOSED",
        )
        result = validate_benchmark_manifest(record)
        self.assertEqual(result["contamination"]["claim_ceiling"], "NOT_BLIND_DECIPHERMENT")
        self.assertFalse(result["contamination"]["blind_decipherment_claim_allowed"])
        record["contamination"]["target_translation_exposure"] = "WITHHELD"
        with self.assertRaises(HarnessError):
            validate_benchmark_manifest(record)

    def test_session_blind_rejects_material_use(self):
        for lexicon, editorial in ((True, False), (False, True), (True, True)):
            with self.subTest(lexicon=lexicon, editorial=editorial):
                record = copy.deepcopy(self.manifest)
                record["contamination"].update(
                    partial_lexicon_used=lexicon, editorial_material_used=editorial
                )
                with self.assertRaises(HarnessError):
                    validate_benchmark_manifest(record)

    def test_markov_batch_preserves_seeded_output(self):
        tokens = "a b a c a d a b".split()
        self.assertEqual(first_order_markov_surrogate(tokens, 9), "a b a d a c a b".split())
        batch = generate_null_models(tokens, 3, 8)
        for sample in batch[1::2]:
            self.assertEqual(sample["tokens"], first_order_markov_surrogate(tokens, sample["seed"]))

    def test_editorial_dependency_requires_declared_material_use(self):
        record = copy.deepcopy(self.manifest)
        record["contamination"].update(
            contamination_class="C3_EDITORIAL_DEPENDENT",
            target_translation_exposure="UNKNOWN",
            editorial_material_used=False,
        )
        with self.assertRaises(HarnessError):
            validate_benchmark_manifest(record)

    def test_partial_lexicon_and_unknown_contamination_are_bounded(self):
        record = copy.deepcopy(self.manifest)
        record["contamination"].update(
            contamination_class="C1_PARTIAL_LEXICON",
            partial_lexicon_used=True,
        )
        report = validate_benchmark_manifest(record)
        self.assertEqual(
            report["contamination"]["claim_ceiling"],
            "PARTIAL_LEXICON; NOT_FULLY_BLIND",
        )
        record["contamination"].update(
            contamination_class="C4_UNKNOWN",
            target_translation_exposure="UNKNOWN",
        )
        report = validate_benchmark_manifest(record)
        self.assertEqual(report["contamination"]["claim_ceiling"], "BLINDNESS_UNDETERMINED")

    def test_invalid_ngram_order_and_position_bins_rejected(self):
        with self.assertRaises(HarnessError):
            ngram_counts(["a"], True)
        with self.assertRaises(HarnessError):
            positional_profiles(["a"], 101)

    def test_manifest_rejects_unknown_fields_and_bad_tokens(self):
        record = copy.deepcopy(self.manifest)
        record["semantic_answer"] = "invented"
        with self.assertRaises(HarnessError):
            validate_benchmark_manifest(record)
        record = copy.deepcopy(self.manifest)
        record["tokens"] = ["has whitespace"]
        with self.assertRaises(HarnessError):
            validate_benchmark_manifest(record)

    def test_cli_duplicate_json_fields_fail_without_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text(
                '{"schema_version":"1.0","schema_version":"2.0"}',
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("run.py")), str(path)],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    def test_cli_invalid_input_fails_without_json_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text('{"schema_version":', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("run.py")), str(path)],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
