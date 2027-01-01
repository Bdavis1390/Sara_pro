import unittest

from tools.research_validation.evidence import build_evidence_report
from tools.research_validation.runner import run_manifest
from tools.research_validation.tests.helpers import EXAMPLE, example_manifest, write_manifest
from pathlib import Path
import tempfile


class EvidenceTests(unittest.TestCase):
    def permutation_run(self):
        data = example_manifest()
        data["analysis_modules"][0].update({
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "parameters": {"comparison_id": "comparison-1", "alternative": "two-sided", "permutations": 500},
            "random_seed": 11,
        })
        data["statistical_plan"] = {
            "comparisons_planned": 1, "tests": ["comparison-1"], "numeric_tolerances": {},
        }
        data["expected_outputs"][0]["module_id"] = "builtin.permutation_test"
        data["expected_outputs"][0]["expected"] = {"comparison_id": "comparison-1"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = write_manifest(root, data)
            import hashlib
            import json
            input_path = root / "synthetic_values.json"
            input_path.write_text(json.dumps({"group_a": [1, 2, 3], "group_b": [4, 5, 6]}), encoding="utf-8")
            data["datasets"][0]["files"][0]["sha256"] = hashlib.sha256(input_path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data), encoding="utf-8")
            return run_manifest(manifest)

    def test_passed_run_stays_hypothesis_and_requires_human_review(self):
        result = build_evidence_report(run_manifest(EXAMPLE))
        self.assertEqual(result["execution_status"], "COMPLETE")
        self.assertEqual(result["reproduction_status"], "NOT_ASSESSED")
        self.assertEqual(result["claim"]["current_claim_state"], "HYPOTHESIS")
        self.assertFalse(result["claim"]["claim_promotion_allowed"])
        self.assertTrue(result["claim"]["human_review_required"])
        self.assertEqual(result["supporting_evidence"]["status"], "UNKNOWN")
        self.assertEqual(result["contradictory_evidence"]["status"], "UNKNOWN")

    def test_failed_module_and_missing_provenance_remain_visible(self):
        data = example_manifest()
        data["datasets"][0]["provenance"] = {"status": "UNKNOWN", "reference": None}
        data["analysis_modules"][0]["source_ref"] = "wrong"
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["module_results"][0]["status"], "INCOMPATIBLE_VERSION")
        self.assertIn({"item": "dataset_provenance:synthetic-values", "status": "UNKNOWN"},
                      evidence["missing_evidence"])
        self.assertEqual(evidence["execution_status"], "INCOMPLETE")
        self.assertEqual(evidence["reproduction_status"], "NOT_ASSESSED")

    def test_unknown_provenance_does_not_hide_successful_execution(self):
        data = example_manifest()
        data["datasets"][0]["provenance"] = {"status": "UNKNOWN", "reference": None}
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["execution_status"], "COMPLETE")
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn({"item": "dataset_provenance:synthetic-values", "status": "UNKNOWN"},
                      evidence["missing_evidence"])
        self.assertEqual(evidence["claim"]["current_claim_state"], "HYPOTHESIS")
        self.assertFalse(evidence["claim"]["claim_promotion_allowed"])

    def test_failed_provenance_is_separately_visible(self):
        data = example_manifest()
        data["datasets"][0]["provenance"] = {"status": "FAILED", "reference": None}
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["execution_status"], "COMPLETE")
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn({"item": "dataset_provenance:synthetic-values", "status": "FAILED"},
                      evidence["missing_evidence"])

    def test_declared_but_unobserved_seed_is_not_inferred_as_unused(self):
        result = build_evidence_report(run_manifest(EXAMPLE))
        config = result["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["declared_random_seed"], 7)
        self.assertIsNone(config["effective_random_seed"])
        self.assertEqual(config["random_seed_status"], "UNKNOWN")
        self.assertEqual(config["effective_parameters"], {})
        self.assertEqual(result["evidence_status"], "INCOMPLETE")

    def test_no_declared_settings_keep_not_declared_without_consumption_credit(self):
        data = example_manifest()
        data["analysis_modules"][0]["random_seed"] = None
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        module_result = result["modules"][0]
        self.assertEqual(module_result["status"], "PASS")
        self.assertEqual(module_result["receipt"]["setting_observations"], {})
        self.assertEqual(module_result["receipt_status"], "VERIFIED_RECEIPT")

        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "NOT_DECLARED")
        self.assertEqual(config["random_seed_status"], "NOT_DECLARED")
        self.assertEqual(config["effective_parameters"], {})
        self.assertIsNone(config["effective_random_seed"])

    def test_supported_settings_are_applied_with_a_verified_run_receipt(self):
        data = example_manifest()
        data["analysis_modules"][0].update({
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "parameters": {"comparison_id": "comparison-1", "alternative": "two-sided", "permutations": 500},
            "random_seed": 11,
        })
        data["statistical_plan"] = {
            "comparisons_planned": 1, "tests": ["comparison-1"], "numeric_tolerances": {},
        }
        data["expected_outputs"][0]["module_id"] = "builtin.permutation_test"
        data["expected_outputs"][0]["expected"] = {"comparison_id": "comparison-1"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = write_manifest(root, data)
            import hashlib
            import json
            input_path = root / "synthetic_values.json"
            input_path.write_text(json.dumps({"group_a": [1, 2, 3], "group_b": [4, 5, 6]}), encoding="utf-8")
            data["datasets"][0]["files"][0]["sha256"] = hashlib.sha256(input_path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data), encoding="utf-8")
            evidence = build_evidence_report(run_manifest(manifest))
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertEqual(config["random_seed_status"], "APPLIED")
        self.assertEqual(
            config["effective_parameters"],
            {"alternative": "two-sided", "permutations": 500},
        )
        self.assertEqual(config["effective_random_seed"], 11)
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_all_applied_declared_parameters_aggregate_applied(self):
        result = self.permutation_run()
        observations = result["modules"][0]["receipt"]["setting_observations"]
        observations["comparison_id"] = {
            "status": "APPLIED",
            "effective_value": "comparison-1",
        }
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "APPLIED")

    def test_mixed_applied_and_descriptive_parameters_do_not_aggregate_applied(self):
        result = self.permutation_run()
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        observations = result["modules"][0]["receipt"]["setting_observations"]
        self.assertEqual(observations["comparison_id"]["status"], "DESCRIPTIVE")
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertEqual(
            config["effective_parameters"],
            {"alternative": "two-sided", "permutations": 500},
        )
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_persisted_unsupported_unused_claim_is_unknown(self):
        result = self.permutation_run()
        observations = result["modules"][0]["receipt"]["setting_observations"]
        observations["permutations"] = {"status": "UNUSED", "effective_value": None}
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertNotIn("permutations", config["effective_parameters"])
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_required_unknown_observation_keeps_evidence_incomplete(self):
        result = self.permutation_run()
        observations = result["modules"][0]["receipt"]["setting_observations"]
        observations["permutations"] = {"status": "UNKNOWN", "effective_value": None}
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertEqual(config["effective_parameters"], {"alternative": "two-sided"})
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn({"item": "module:builtin.permutation_test:parameters", "status": "UNKNOWN"},
                      evidence["missing_evidence"])

    def test_mixed_missing_observations_cannot_aggregate_applied(self):
        result = self.permutation_run()
        del result["modules"][0]["receipt"]["setting_observations"]["permutations"]
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertEqual(config["effective_parameters"], {"alternative": "two-sided"})
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_explicit_discard_is_distinct_from_unobserved_setting(self):
        result = self.permutation_run()
        observations = result["modules"][0]["receipt"]["setting_observations"]
        observations["permutations"] = {"status": "UNUSED", "effective_value": None}
        explicit = build_evidence_report(result)
        self.assertEqual(explicit["execution_configuration"]["analysis_modules"][0]["parameters_status"], "UNKNOWN")

        del result["modules"][0]["receipt"]
        result["modules"][0]["receipt_status"] = "MISSING_RECEIPT"
        unobserved = build_evidence_report(result)
        self.assertEqual(unobserved["execution_configuration"]["analysis_modules"][0]["parameters_status"], "UNKNOWN")

    def test_worker_failure_and_timeout_preserve_no_applied_credit(self):
        for outcome in ("FAIL", "INTERRUPTED"):
            result = self.permutation_run()
            result["modules"][0]["status"] = outcome
            result["modules"][0]["result"] = None
            receipt = result["modules"][0]["receipt"]
            for name in receipt["setting_observations"]:
                receipt["setting_observations"][name] = {"status": "NOT_EXECUTED", "effective_value": None}
            evidence = build_evidence_report(result)
            config = evidence["execution_configuration"]["analysis_modules"][0]
            self.assertEqual(config["parameters_status"], "NOT_EXECUTED")
            self.assertEqual(config["random_seed_status"], "NOT_EXECUTED")
            self.assertEqual(config["effective_parameters"], {})
            self.assertIsNone(config["effective_random_seed"])
            self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_missing_receipt_keeps_supported_settings_unknown(self):
        data = example_manifest()
        data["analysis_modules"][0].update({
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "parameters": {"comparison_id": "comparison-1", "alternative": "two-sided", "permutations": 500},
            "random_seed": 11,
        })
        data["statistical_plan"] = {
            "comparisons_planned": 1, "tests": ["comparison-1"], "numeric_tolerances": {},
        }
        data["expected_outputs"][0]["module_id"] = "builtin.permutation_test"
        data["expected_outputs"][0]["expected"] = {"comparison_id": "comparison-1"}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = write_manifest(root, data)
            import hashlib
            import json
            input_path = root / "synthetic_values.json"
            input_path.write_text(json.dumps({"group_a": [1, 2, 3], "group_b": [4, 5, 6]}), encoding="utf-8")
            data["datasets"][0]["files"][0]["sha256"] = hashlib.sha256(input_path.read_bytes()).hexdigest()
            manifest.write_text(json.dumps(data), encoding="utf-8")
            result = run_manifest(manifest)
        result["modules"][0]["receipt"] = None
        result["modules"][0]["receipt_status"] = "MISSING_RECEIPT"
        evidence = build_evidence_report(result)
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "UNKNOWN")
        self.assertEqual(config["random_seed_status"], "UNKNOWN")
        self.assertEqual(config["effective_parameters"], {})
        self.assertIsNone(config["effective_random_seed"])
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_dry_run_settings_are_not_reported_as_applied(self):
        data = example_manifest()
        data["analysis_modules"][0].update({
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "parameters": {"comparison_id": "comparison-1", "alternative": "two-sided", "permutations": 500},
            "random_seed": 11,
        })
        data["statistical_plan"] = {
            "comparisons_planned": 1, "tests": ["comparison-1"], "numeric_tolerances": {},
        }
        data["expected_outputs"][0]["module_id"] = "builtin.permutation_test"
        data["expected_outputs"][0]["expected"] = {"comparison_id": "comparison-1"}
        with tempfile.TemporaryDirectory() as temp:
            manifest = write_manifest(Path(temp), data)
            evidence = build_evidence_report(run_manifest(manifest, dry_run=True))
        config = evidence["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["parameters_status"], "NOT_EXECUTED")
        self.assertEqual(config["random_seed_status"], "NOT_EXECUTED")
        self.assertEqual(config["effective_parameters"], {})
        self.assertIsNone(config["effective_random_seed"])
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_expected_output_discrepancy_prevents_complete_evidence(self):
        data = example_manifest()
        data["expected_outputs"][0]["expected"]["mean"] = 4
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        evidence = build_evidence_report(result)
        self.assertEqual(result["overall_status"], "FAILED")
        self.assertEqual(evidence["expected_output_results"][0]["status"], "DISCREPANCY")
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn({"item": "expected_output:descriptive-summary", "status": "DISCREPANCY"},
                      evidence["missing_evidence"])

    def test_missing_expected_output_result_prevents_complete_evidence(self):
        result = run_manifest(EXAMPLE)
        result["expected_output_results"][0]["status"] = "MISSING_RESULT"
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn({"item": "expected_output:descriptive-summary", "status": "MISSING_RESULT"},
                      evidence["missing_evidence"])

    def test_omitted_expected_output_assessment_is_incomplete(self):
        result = run_manifest(EXAMPLE)
        result["expected_output_results"] = []
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn(
            {"item": "expected_output:descriptive-summary", "status": "MISSING_ASSESSMENT"},
            evidence["missing_evidence"],
        )

    def test_duplicate_expected_output_assessment_is_incomplete(self):
        result = run_manifest(EXAMPLE)
        result["expected_output_results"].append(dict(result["expected_output_results"][0]))
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn(
            {"item": "expected_output:descriptive-summary", "status": "DUPLICATE_ASSESSMENT"},
            evidence["missing_evidence"],
        )

    def test_wrong_module_expected_output_assessment_is_incomplete(self):
        result = run_manifest(EXAMPLE)
        result["expected_output_results"][0]["module_id"] = "builtin.permutation_test"
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn(
            {"item": "expected_output:descriptive-summary", "status": "MISSING_ASSESSMENT"},
            evidence["missing_evidence"],
        )
        self.assertIn(
            {"item": "expected_output:descriptive-summary", "status": "UNEXPECTED_ASSESSMENT"},
            evidence["missing_evidence"],
        )

    def test_unselected_planned_module_prevents_complete_evidence(self):
        data = example_manifest()
        second = dict(data["analysis_modules"][0])
        second.update(id="builtin.descriptive.second", alternative_id=None)
        data["analysis_modules"].append(second)
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(
                write_manifest(Path(temp), data),
                selected_modules=["builtin.descriptive"],
            )
        evidence = build_evidence_report(result)
        self.assertEqual(result["overall_status"], "INCOMPLETE")
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")
        self.assertIn(
            {"item": "module:builtin.descriptive.second", "status": "NOT_SELECTED"},
            evidence["missing_evidence"],
        )

    def test_explicit_contradictory_evidence_is_not_discarded(self):
        result = run_manifest(EXAMPLE)
        result["modules"][0]["result"]["contradictory_evidence"] = [{"observation": "synthetic negative control"}]
        evidence = build_evidence_report(result)
        self.assertEqual(evidence["contradictory_evidence"]["status"], "KNOWN")
        self.assertEqual(
            evidence["contradictory_evidence"]["items"][0]["observation"]["observation"],
            "synthetic negative control",
        )


if __name__ == "__main__":
    unittest.main()
