import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.research_validation.evidence import build_evidence_report
from tools.research_validation.runner import (
    ArtifactPublishError,
    validate_persisted_projections,
    run_manifest,
    write_run,
)
from tools.research_validation.tests.helpers import EXAMPLE


class PublicationTests(unittest.TestCase):
    def run_and_write(self, root: Path, name: str = "run"):
        run = run_manifest(EXAMPLE)
        output = root / name
        write_run(output, run)
        return run, output

    def test_exact_match_persists_and_validates(self):
        with tempfile.TemporaryDirectory() as temp:
            run, output = self.run_and_write(Path(temp))
            result, evidence = validate_persisted_projections(
                output, run["assessment"], run["run_id"]
            )
            self.assertEqual(result["overall_status"], "COMPLETE")
            self.assertEqual(result["deterministic_result"], run["assessment"])
            self.assertEqual(evidence["assessment"], run["assessment"])
            self.assertEqual(evidence["execution_status"], "COMPLETE")
            self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_within_tolerance_persists_and_validates(self):
        with tempfile.TemporaryDirectory() as temp:
            data_root = Path(temp)
            import copy
            from tools.research_validation.tests.helpers import example_manifest, write_manifest

            data = example_manifest()
            data["expected_outputs"][0]["expected"]["mean"] = 3.0005
            manifest = write_manifest(data_root, data)
            run = run_manifest(manifest)
            output = data_root / "tolerance-run"
            write_run(output, run)
            result, evidence = validate_persisted_projections(
                output, run["assessment"], run["run_id"]
            )
            self.assertEqual(
                result["expected_output_results"][0]["status"],
                "WITHIN_DECLARED_TOLERANCE",
            )
            self.assertEqual(evidence["evidence_status"], "INCOMPLETE")

    def test_missing_duplicate_extra_and_wrong_pair_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run, output = self.run_and_write(root)

            mutations = ("missing", "duplicate", "extra", "wrong_pair")
            for mutation in mutations:
                with self.subTest(mutation=mutation):
                    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
                    evidence = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
                    rows = result["assessment"]["expected_output_results"]
                    if mutation == "missing":
                        result["assessment"]["expected_output_results"] = []
                        evidence["assessment"]["expected_output_results"] = []
                    elif mutation == "duplicate":
                        rows.append(dict(rows[0]))
                        evidence["assessment"]["expected_output_results"].append(
                            dict(evidence["assessment"]["expected_output_results"][0])
                        )
                    elif mutation == "extra":
                        extra = dict(rows[0])
                        extra["output_id"] = "extra"
                        rows.append(extra)
                        evidence_rows = evidence["assessment"]["expected_output_results"]
                        evidence_extra = dict(evidence_rows[0])
                        evidence_extra["output_id"] = "extra"
                        evidence_rows.append(evidence_extra)
                    else:
                        rows[0]["module_id"] = "wrong.module"
                        evidence["assessment"]["expected_output_results"][0]["module_id"] = "wrong.module"

                    (output / "result.json").write_text(
                        json.dumps(result, sort_keys=True) + "\n", encoding="utf-8"
                    )
                    (output / "evidence.json").write_text(
                        json.dumps(evidence, sort_keys=True) + "\n", encoding="utf-8"
                    )
                    with self.assertRaises(ArtifactPublishError):
                        validate_persisted_projections(output, run["assessment"], run["run_id"])

                    (output / "result.json").write_text(
                        json.dumps(run_result_original(run), sort_keys=True) + "\n", encoding="utf-8"
                    )
                    evidence_original = build_evidence_report(run)
                    (output / "evidence.json").write_text(
                        json.dumps(evidence_original, sort_keys=True) + "\n", encoding="utf-8"
                    )

    def test_verdict_and_detail_mismatches_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run, output = self.run_and_write(root)
            for mutation in ("verdict", "detail"):
                with self.subTest(mutation=mutation):
                    result = json.loads((output / "result.json").read_text(encoding="utf-8"))
                    if mutation == "verdict":
                        result["assessment"]["expected_output_results"][0]["status"] = "DISCREPANCY"
                    else:
                        result["assessment"]["expected_output_results"][0]["differences"] = [
                            {"path": "mutated", "reason": "detail mismatch"}
                        ]
                    (output / "result.json").write_text(
                        json.dumps(result, sort_keys=True) + "\n", encoding="utf-8"
                    )
                    with self.assertRaises(ArtifactPublishError):
                        validate_persisted_projections(output, run["assessment"], run["run_id"])
                    (output / "result.json").write_text(
                        json.dumps(run_result_original(run), sort_keys=True) + "\n", encoding="utf-8"
                    )

    def test_run_id_mismatch_and_swapped_same_content_runs_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run1, out1 = self.run_and_write(root, "run1")
            run2, out2 = self.run_and_write(root, "run2")

            result1 = json.loads((out1 / "result.json").read_text(encoding="utf-8"))
            result1["run_id"] = "wrong-run"
            (out1 / "result.json").write_text(json.dumps(result1) + "\n", encoding="utf-8")
            with self.assertRaises(ArtifactPublishError):
                validate_persisted_projections(out1, run1["assessment"], run1["run_id"])

            evidence2 = (out2 / "evidence.json").read_text(encoding="utf-8")
            (out1 / "evidence.json").write_text(evidence2, encoding="utf-8")
            with self.assertRaises(ArtifactPublishError):
                validate_persisted_projections(out1, run1["assessment"], run1["run_id"])

    def test_status_invariant_and_malformed_file_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run, output = self.run_and_write(root)
            evidence = json.loads((output / "evidence.json").read_text(encoding="utf-8"))
            evidence["execution_status"] = "INCOMPLETE"
            (output / "evidence.json").write_text(json.dumps(evidence) + "\n", encoding="utf-8")
            with self.assertRaises(ArtifactPublishError):
                validate_persisted_projections(output, run["assessment"], run["run_id"])

            (output / "evidence.json").write_text('{"truncated":', encoding="utf-8")
            with self.assertRaises(ArtifactPublishError):
                validate_persisted_projections(output, run["assessment"], run["run_id"])

    def test_interrupted_publication_leaves_no_completed_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = run_manifest(EXAMPLE)
            target = root / "interrupted"
            with patch(
                "tools.research_validation.runner.os.replace",
                side_effect=OSError("simulated interrupted publication"),
            ):
                with self.assertRaises(OSError):
                    write_run(target, run)
            self.assertFalse(target.exists())

    def test_existing_destination_first_rename_failure_preserves_destination(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = run_manifest(EXAMPLE)
            target = root / "existing"
            write_run(target, run)
            marker = target / "previous-marker"
            marker.write_text("previous completed output", encoding="utf-8")
            with patch(
                "tools.research_validation.runner.os.replace",
                side_effect=OSError("first rename failed"),
            ):
                with self.assertRaises(OSError):
                    write_run(target, run)
            self.assertTrue(marker.exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), "previous completed output")
            self.assertFalse(list(root.glob(".existing.staging-*")))
            self.assertFalse(list(root.glob(".existing.backup-*")))

    def test_existing_destination_second_rename_failure_rolls_back_and_cleans(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = run_manifest(EXAMPLE)
            target = root / "existing"
            write_run(target, run)
            marker = target / "previous-marker"
            marker.write_text("previous completed output", encoding="utf-8")
            real_replace = __import__("os").replace
            calls = 0

            def fail_second_replace(source, destination):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("second rename failed")
                return real_replace(source, destination)

            with patch(
                "tools.research_validation.runner.os.replace",
                side_effect=fail_second_replace,
            ):
                with self.assertRaises(OSError):
                    write_run(target, run)
            self.assertTrue(marker.exists())
            self.assertEqual(marker.read_text(encoding="utf-8"), "previous completed output")
            self.assertFalse(list(root.glob(".existing.staging-*")))
            self.assertFalse(list(root.glob(".existing.backup-*")))

    def test_incomplete_evidence_remains_incomplete_after_successful_execution(self):
        from tools.research_validation.tests.helpers import example_manifest, write_manifest

        data = example_manifest()
        data["datasets"][0]["provenance"] = {"status": "UNKNOWN", "reference": None}
        with tempfile.TemporaryDirectory() as temp:
            manifest = write_manifest(Path(temp), data)
            run = run_manifest(manifest)
        evidence = build_evidence_report(run)
        self.assertEqual(run["overall_status"], "COMPLETE")
        self.assertEqual(evidence["execution_status"], "COMPLETE")
        self.assertEqual(evidence["evidence_status"], "INCOMPLETE")


def run_result_original(run):
    return json.loads(json.dumps(run, sort_keys=True, allow_nan=False))
