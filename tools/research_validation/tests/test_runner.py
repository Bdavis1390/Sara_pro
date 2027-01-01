import json
from pathlib import Path
import tempfile
import unittest

from tools.research_validation.runner import run_manifest, write_run
from tools.research_validation.tests.helpers import EXAMPLE, example_manifest, write_manifest


class RunnerTests(unittest.TestCase):
    def test_deterministic_repeated_execution_and_separate_metadata(self):
        first = run_manifest(EXAMPLE)
        second = run_manifest(EXAMPLE)
        self.assertEqual(first["overall_status"], "COMPLETE")
        self.assertEqual(first["deterministic_result"], second["deterministic_result"])
        self.assertNotIn("cwd", first["deterministic_result"])
        self.assertNotIn("cwd", first["execution_metadata"])
        self.assertEqual(first["modules"][0]["result"]["mean"], 3)

    def test_dry_run_does_not_execute(self):
        result = run_manifest(EXAMPLE, dry_run=True)
        self.assertEqual(result["overall_status"], "VALIDATED_ONLY")
        self.assertEqual(result["modules"][0]["status"], "PINNED_NOT_EXECUTED")
        self.assertNotIn("result", result["modules"][0])

    def test_permutation_adapter_tracks_executed_comparison(self):
        import hashlib
        import json

        data = example_manifest()
        data["analysis_modules"] = [{
            "id": "builtin.permutation_test",
            "version": "1.0.0",
            "source_ref": "1.0.0",
            "input_dataset_ids": ["synthetic-values"],
            "parameters": {"comparison_id": "comparison-1", "alternative": "two-sided", "permutations": 500},
            "random_seed": 11,
            "alternative_id": None,
        }]
        data["statistical_plan"] = {
            "comparisons_planned": 1,
            "tests": ["comparison-1"],
            "numeric_tolerances": {},
        }
        data["expected_outputs"] = [{
            "id": "permutation-result",
            "module_id": "builtin.permutation_test",
            "description": "The fixed-seed comparison identifies its planned comparison.",
            "expected": {"comparison_id": "comparison-1"},
        }]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            path = write_manifest(root, data)
            input_path = root / "synthetic_values.json"
            input_path.write_text(json.dumps({"group_a": [1, 2, 3], "group_b": [4, 5, 6]}), encoding="utf-8")
            data["datasets"][0]["files"][0]["sha256"] = hashlib.sha256(input_path.read_bytes()).hexdigest()
            path.write_text(json.dumps(data), encoding="utf-8")
            result = run_manifest(path)
        self.assertEqual(result["overall_status"], "COMPLETE")
        self.assertEqual(result["statistical_evaluation"]["executed"], ["comparison-1"])
        self.assertGreater(result["modules"][0]["result"]["p_value"], 0)

    def test_planned_but_unexecuted_comparison_is_incomplete(self):
        data = example_manifest()
        data["statistical_plan"] = {
            "comparisons_planned": 1,
            "tests": ["planned-comparison"],
            "numeric_tolerances": {},
        }
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["overall_status"], "INCOMPLETE")
        self.assertEqual(result["statistical_evaluation"]["unexecuted_planned"], ["planned-comparison"])

    def test_declared_expected_output_is_checked(self):
        data = example_manifest()
        data["expected_outputs"][0]["expected"]["mean"] = 4
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["expected_output_results"][0]["status"], "DISCREPANCY")
        self.assertEqual(result["overall_status"], "FAILED")

    def test_expected_output_tolerance_is_predeclared_and_reported(self):
        data = example_manifest()
        data["expected_outputs"][0]["expected"]["mean"] = 3.0005
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(
            result["expected_output_results"][0]["status"],
            "WITHIN_DECLARED_TOLERANCE",
        )

    def test_unknown_adapter_is_explicitly_unavailable(self):
        data = example_manifest()
        data["analysis_modules"] = [{
            "id": "unknown_adapter",
            "version": "51b523dffad39df8c55a7d81a5abae50f939c20a",
            "source_ref": "51b523dffad39df8c55a7d81a5abae50f939c20a",
            "input_dataset_ids": ["synthetic-values"],
            "parameters": {},
            "random_seed": None,
            "alternative_id": None,
        }]
        data["datasets"][0]["files"][0]["path"] = "graph.json"
        data["expected_outputs"][0]["module_id"] = "unknown_adapter"
        graph = {"version": "1", "nodes": [], "edges": []}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "graph.json").write_text(json.dumps(graph), encoding="utf-8")
            import hashlib
            data["datasets"][0]["files"][0]["sha256"] = hashlib.sha256((root / "graph.json").read_bytes()).hexdigest()
            path = root / "manifest.json"
            path.write_text(json.dumps(data), encoding="utf-8")
            result = run_manifest(path)
        self.assertEqual(result["modules"][0]["status"], "UNAVAILABLE")
        self.assertEqual(result["overall_status"], "INCOMPLETE")

    def test_version_mismatch_and_unplanned_alternative_are_not_confirmatory(self):
        data = example_manifest()
        data["analysis_modules"][0]["version"] = "different"
        with tempfile.TemporaryDirectory() as temp:
            path = write_manifest(Path(temp), data)
            result = run_manifest(path)
        self.assertEqual(result["modules"][0]["status"], "INCOMPATIBLE_VERSION")

        data = example_manifest()
        data["analysis_modules"][0]["alternative_id"] = "not-planned"
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["modules"][0]["status"], "PASS")
        self.assertEqual(result["modules"][0]["alternative_status"], "UNPLANNED_EXPLORATORY")
        self.assertEqual(result["overall_status"], "EXPLORATORY")

    def test_timeout_and_output_limit_are_reported(self):
        data = example_manifest()
        data["execution_limits"]["timeout_seconds"] = 0.001
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["modules"][0]["status"], "INTERRUPTED")
        self.assertEqual(result["modules"][0]["receipt_status"], "VERIFIED_CONSUMPTION")
        for observation in result["modules"][0]["receipt"]["setting_observations"].values():
            self.assertEqual(observation["status"], "NOT_EXECUTED")

        data = example_manifest()
        data["execution_limits"]["max_output_bytes"] = 1
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["modules"][0]["status"], "FAIL")
        self.assertIn("byte limit", result["modules"][0]["error"])
        self.assertEqual(result["modules"][0]["receipt_status"], "VERIFIED_CONSUMPTION")
        for observation in result["modules"][0]["receipt"]["setting_observations"].values():
            self.assertEqual(observation["status"], "NOT_EXECUTED")

    def test_pre_dispatch_rejection_is_not_recorded_as_worker_failure(self):
        data = example_manifest()
        data["datasets"][0]["files"] = []
        with tempfile.TemporaryDirectory() as temp:
            result = run_manifest(write_manifest(Path(temp), data))
        self.assertEqual(result["modules"][0]["status"], "NOT_DISPATCHED")
        self.assertEqual(result["modules"][0]["attempt_state"], "NOT_STARTED")
        self.assertEqual(result["overall_status"], "INCOMPLETE")

    def test_partial_selection_is_not_complete_and_writes_reports(self):
        data = example_manifest()
        second = dict(data["analysis_modules"][0])
        second.update(id="builtin.descriptive.second", alternative_id=None)
        data["analysis_modules"].append(second)
        with tempfile.TemporaryDirectory() as temp:
            manifest = write_manifest(Path(temp), data)
            result = run_manifest(manifest, selected_modules=["builtin.descriptive"])
            self.assertEqual(result["overall_status"], "INCOMPLETE")
            output = Path(temp) / "out"
            write_run(output, result)
            self.assertTrue((output / "result.json").is_file())
            self.assertTrue((output / "evidence.json").is_file())
            self.assertTrue((output / "report.md").is_file())


if __name__ == "__main__":
    unittest.main()
