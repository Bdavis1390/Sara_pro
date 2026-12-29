import copy
import unittest

from tools.research_validation.compare_results import compare_reports
from tools.research_validation.runner import run_manifest
from tools.research_validation.tests.helpers import EXAMPLE


class ComparisonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = run_manifest(EXAMPLE)

    def test_exact_match_and_numerical_agreement_are_not_confirmation(self):
        result = compare_reports(self.reference, copy.deepcopy(self.reference))
        self.assertEqual(result["outcome"], "EXACT_MATCH")
        self.assertFalse(result["scientific_confirmation"])

    def test_declared_tolerance_and_discrepancy(self):
        candidate = copy.deepcopy(self.reference)
        candidate["deterministic_result"]["modules"][0]["result"]["mean"] = 3.0001
        candidate["modules"][0]["result"]["mean"] = 3.0001
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "WITHIN_DECLARED_TOLERANCE")
        candidate["deterministic_result"]["modules"][0]["result"]["mean"] = 3.1
        candidate["modules"][0]["result"]["mean"] = 3.1
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "DISCREPANCY")

    def test_input_version_missing_and_environment_classifications(self):
        candidate = copy.deepcopy(self.reference)
        candidate["input_digests"] = {"synthetic_values.json": "changed"}
        candidate["deterministic_result"]["input_digests"] = candidate["input_digests"]
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "INPUT_MISMATCH")
        candidate = copy.deepcopy(self.reference)
        candidate["modules"][0]["source_ref"] = "other"
        candidate["deterministic_result"]["modules"][0]["source_ref"] = "other"
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "INCOMPATIBLE_VERSION")
        candidate = copy.deepcopy(self.reference)
        candidate["overall_status"] = "INCOMPLETE"
        candidate["deterministic_result"]["overall_status"] = "INCOMPLETE"
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "MISSING_RESULT")
        candidate = copy.deepcopy(self.reference)
        candidate["execution_metadata"]["platform"] = "different"
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "ENVIRONMENT_DIFFERENCE")

    def test_tolerance_policy_must_match_before_comparison(self):
        candidate = copy.deepcopy(self.reference)
        candidate["manifest"]["statistical_plan"]["numeric_tolerances"] = {}
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "INSUFFICIENT_EVIDENCE")
        candidate = copy.deepcopy(self.reference)
        candidate["manifest_sha256"] = "different-frozen-manifest"
        candidate["deterministic_result"]["manifest_sha256"] = "different-frozen-manifest"
        self.assertEqual(compare_reports(self.reference, candidate)["outcome"], "INSUFFICIENT_EVIDENCE")


if __name__ == "__main__":
    unittest.main()
