import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from tools.research_validation.manifest import ManifestError, load_manifest, validate_manifest
from tools.research_validation.tests.helpers import EXAMPLE, example_manifest, write_manifest


class ManifestTests(unittest.TestCase):
    def test_manifest_schema_is_valid_json_and_strict_at_top_level(self):
        schema = json.loads((EXAMPLE.parents[1] / "manifest.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertFalse(schema["additionalProperties"])
        self.assertIn("schema_version", schema["required"])

    def test_example_valid_and_input_integrity_verified(self):
        loaded = load_manifest(EXAMPLE)
        self.assertEqual(loaded["registration_status"], "REGISTERED_BEFORE_MEASUREMENT")
        self.assertEqual(
            loaded["input_hashes"]["synthetic_values.json"],
            "78de4436a364dd066115bd269f9acc6fdab09b213733c88d75fae092993145f1",
        )

    def test_unknown_and_missing_fields_rejected(self):
        for mutation in ("missing", "unknown"):
            data = example_manifest()
            if mutation == "missing":
                del data["hypothesis_id"]
            else:
                data["invented"] = True
            with self.subTest(mutation=mutation), self.assertRaises(ManifestError):
                validate_manifest(data)

    def test_unknown_fields_rejected_in_nested_records(self):
        data = example_manifest()
        data["analysis_modules"][0]["command"] = "echo unsafe"
        with self.assertRaises(ManifestError):
            validate_manifest(data)

    def test_duplicate_json_keys_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "bad.json"
            path.write_text('{"schema_version":"1.0","schema_version":"1.0"}', encoding="utf-8")
            with self.assertRaisesRegex(ManifestError, "duplicate JSON key"):
                load_manifest(path, verify=False)

    def test_duplicate_identifiers_and_duplicate_paths_rejected(self):
        data = example_manifest()
        data["datasets"].append(data["datasets"][0].copy())
        with self.assertRaises(ManifestError):
            validate_manifest(data)
        data = example_manifest()
        data["datasets"][0]["files"].append(data["datasets"][0]["files"][0].copy())
        with self.assertRaises(ManifestError):
            validate_manifest(data)

    def test_unsupported_version_and_nonfinite_number_rejected(self):
        data = example_manifest()
        data["schema_version"] = "9.0"
        with self.assertRaises(ManifestError):
            validate_manifest(data)
        data = example_manifest()
        data["analysis_modules"][0]["parameters"]["bad"] = float("nan")
        with self.assertRaises(ManifestError):
            validate_manifest(data)

    def test_unknown_dataset_reference_rejected(self):
        data = example_manifest()
        data["analysis_modules"][0]["input_dataset_ids"] = ["absent"]
        with self.assertRaisesRegex(ManifestError, "missing dataset"):
            validate_manifest(data)

    def test_adapter_requires_exactly_one_dataset_reference(self):
        for refs in ([], ["synthetic-values", "synthetic-values-2"]):
            data = example_manifest()
            data["analysis_modules"][0]["input_dataset_ids"] = refs
            with self.subTest(refs=refs), self.assertRaisesRegex(ManifestError, "exactly one dataset"):
                validate_manifest(data)

    def test_missing_registration_rejected_and_unknown_measurement_distinguished(self):
        data = example_manifest()
        del data["registration"]
        with self.assertRaises(ManifestError):
            validate_manifest(data)
        data = example_manifest()
        data["registration"]["first_measurement_at"] = None
        self.assertEqual(validate_manifest(data)["registration_status"], "REGISTRATION_STATUS_UNKNOWN")

    def test_invalid_timestamp_and_timezone_equivalence_are_handled(self):
        data = example_manifest()
        data["registration"]["registered_at"] = "2026-99-99T00:00:00Z"
        with self.assertRaises(ManifestError):
            validate_manifest(data)
        data = example_manifest()
        data["registration"]["registered_at"] = "2026-01-01T00:00:00+00:00"
        data["registration"]["first_measurement_at"] = "2026-01-01T01:00:00+01:00"
        self.assertEqual(validate_manifest(data)["registration_status"], "EXPLORATORY_POST_HOC")

    def test_posthoc_registration_and_unplanned_alternative_not_promoted(self):
        data = example_manifest()
        data["registration"]["first_measurement_at"] = "2025-12-31T23:00:00Z"
        data["analysis_modules"][0]["alternative_id"] = "not-planned"
        checked = validate_manifest(data)
        self.assertEqual(checked["registration_status"], "EXPLORATORY_POST_HOC")

    def test_tampered_input_and_path_traversal_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            data = example_manifest()
            path = write_manifest(Path(temp), data)
            (Path(temp) / "synthetic_values.json").write_text('{"values":[99]}', encoding="utf-8")
            with self.assertRaisesRegex(ManifestError, "integrity"):
                load_manifest(path)
            data = example_manifest()
            data["datasets"][0]["files"][0]["path"] = "../outside.json"
            path = write_manifest(Path(temp), data)
            with self.assertRaises((ManifestError, FileNotFoundError)):
                load_manifest(path)

    def test_input_limit_and_unknown_provenance_are_explicit(self):
        data = example_manifest()
        data["datasets"][0]["provenance"] = {"status": "UNKNOWN", "reference": None}
        self.assertEqual(validate_manifest(data)["manifest"]["datasets"][0]["provenance"]["status"], "UNKNOWN")
        data["execution_limits"]["max_input_bytes"] = 1
        with tempfile.TemporaryDirectory() as temp:
            path = write_manifest(Path(temp), data)
            with self.assertRaisesRegex(ManifestError, "exceed"):
                load_manifest(path)

    def test_rejects_private_disclosure_classification(self):
        data = example_manifest()
        data["disclosure_classification"] = "PRIVATE"
        with self.assertRaisesRegex(ManifestError, "PUBLIC_SYNTHETIC"):
            validate_manifest(data)


if __name__ == "__main__":
    unittest.main()
