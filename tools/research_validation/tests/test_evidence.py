import unittest

from tools.research_validation.evidence import build_evidence_report
from tools.research_validation.runner import run_manifest
from tools.research_validation.tests.helpers import EXAMPLE, example_manifest, write_manifest
from pathlib import Path
import tempfile


class EvidenceTests(unittest.TestCase):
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

    def test_declared_but_unconsumed_seed_is_not_reported_as_effective(self):
        result = build_evidence_report(run_manifest(EXAMPLE))
        config = result["execution_configuration"]["analysis_modules"][0]
        self.assertEqual(config["declared_random_seed"], 7)
        self.assertIsNone(config["effective_random_seed"])
        self.assertEqual(config["random_seed_status"], "UNUSED")
        self.assertEqual(config["effective_parameters"], {})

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
