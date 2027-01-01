"""Regression cases discovered during reconstruction of the standalone pipeline."""

import copy
import unittest
from unittest.mock import patch

from tools.research_validation.adapters.registry import AdapterUnavailable, verify_snapshot

from tools.research_validation.compare_results import compare_reports
from tools.research_validation.manifest import ManifestError, validate_manifest
from tools.research_validation.runner import run_manifest
from tools.research_validation.statistics import StatisticsError, bootstrap_mean_interval
from tools.research_validation.tests.helpers import EXAMPLE, example_manifest


class EvidenceIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = run_manifest(EXAMPLE)

    def test_shared_missing_data_is_not_agreement(self):
        for key in ("modules", "input_digests", "expected_output_results"):
            with self.subTest(key=key):
                report = copy.deepcopy(self.reference)
                report[key].clear()
                result = compare_reports(report, copy.deepcopy(report))
                self.assertEqual(result["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_missing_result_on_both_sides(self):
        report = copy.deepcopy(self.reference)
        del report["modules"][0]["result"]
        self.assertEqual(compare_reports(report, report)["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_json_null_result_on_both_sides_is_not_complete_evidence(self):
        report = copy.deepcopy(self.reference)
        report["modules"][0]["result"] = None
        self.assertEqual(compare_reports(report, copy.deepcopy(report))["outcome"], "INSUFFICIENT_EVIDENCE")

    def test_missing_output_contract(self):
        data = example_manifest()
        data["expected_outputs"][0]["expected"] = {}
        with self.assertRaises(ManifestError):
            validate_manifest(data)

    def test_local_run_is_not_external_reproduction(self):
        from tools.research_validation.evidence import build_evidence_report
        evidence = build_evidence_report(self.reference)
        self.assertEqual(evidence["execution_status"], "COMPLETE")
        self.assertEqual(evidence["reproduction_status"], "NOT_ASSESSED")

    def test_zero_timeout_rejected_by_validator(self):
        data = example_manifest()
        data["execution_limits"]["timeout_seconds"] = 0
        with self.assertRaises(ManifestError):
            validate_manifest(data)

    def test_invalid_output_budget(self):
        for limit in (True, 0, 1.5, 10_000_001):
            data = example_manifest()
            data["execution_limits"]["max_output_bytes"] = limit
            with self.subTest(limit=limit), self.assertRaises(ManifestError):
                validate_manifest(data)

    def test_excessive_bootstrap_work(self):
        with self.assertRaises(StatisticsError):
            bootstrap_mean_interval([1, 2] * 51, resamples=10_000)

    def test_large_constant_bootstrap(self):
        interval = bootstrap_mean_interval([1e308, 1e308], resamples=100)
        self.assertEqual(interval["lower"], 1e308)
        self.assertEqual(interval["upper"], 1e308)

    def test_snapshot_mismatch_and_absence_are_explicit(self):
        with patch("pathlib.Path.read_bytes", return_value=b"wrong content"):
            with self.assertRaisesRegex(AdapterUnavailable, "mismatch"):
                verify_snapshot("symbolic_graph")
        with patch("pathlib.Path.read_bytes", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(AdapterUnavailable, "missing"):
                verify_snapshot("symbolic_graph")
