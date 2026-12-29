import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .registry import RegistryError, SCHEMA, unique_fields, validate_registry
else:
    from registry import RegistryError, SCHEMA, unique_fields, validate_registry


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(Path(__file__).with_name("example.json").read_text())
        self.hypothesis = self.registry["hypotheses"][0]

    def reject(self):
        with self.assertRaises(RegistryError):
            validate_registry(self.registry)

    def check_status(self, expected):
        report = validate_registry(self.registry)
        self.assertEqual(report["hypothesis_count"], 1)
        record = report["records"][0]
        self.assertEqual(record["registration_status"], expected)
        self.assertEqual(record["claim_state"], "HYPOTHESIS")
        self.assertFalse(record["claim_upgrade_allowed"])

    def test_schema_is_versioned_and_closed(self):
        self.assertEqual(SCHEMA["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertFalse(SCHEMA["additionalProperties"])
        self.assertEqual(SCHEMA["properties"]["schema_version"]["const"], "1.0")
        required = set(SCHEMA["$defs"]["hypothesis"]["required"])
        self.assertIn("candidate_equation", required)
        self.assertIn("tested_alternatives", required)

    def test_example_stays_hypothesis_and_cannot_upgrade_claim(self):
        self.check_status("REGISTERED_PENDING_MEASUREMENT")

    def test_post_hoc_record_is_exploratory(self):
        self.hypothesis["first_measurement_at"] = "2025-12-31T23:59:59Z"
        self.check_status("EXPLORATORY_POST_HOC")

    def test_measurement_after_registration_is_preregistered(self):
        self.hypothesis["first_measurement_at"] = "2026-01-01T00:00:01Z"
        self.check_status("REGISTERED_BEFORE_MEASUREMENT")

    def test_equal_instant_across_timezones(self):
        self.hypothesis["first_measurement_at"] = "2025-12-31T19:00:00-05:00"
        self.check_status("EXPLORATORY_POST_HOC")

    def test_submicrosecond_order(self):
        self.hypothesis["registered_at"] = "2026-01-01T00:00:00.0000001Z"
        self.hypothesis["first_measurement_at"] = "2026-01-01T00:00:00.0000002Z"
        self.check_status("REGISTERED_BEFORE_MEASUREMENT")

    def test_missing_and_unknown_fields_rejected(self):
        del self.hypothesis["failure_criterion"]
        self.reject()
        self.hypothesis["failure_criterion"] = "Fail on mismatch"
        self.hypothesis["claim_upgrade_allowed"] = True
        self.reject()

    def test_tolerance_requires_value_units_and_prior_justification(self):
        for key, invalid in (("value", "-0.1"), ("value", "NaN"), ("units", " "),
                             ("justification", ""), ("value", 0.1)):
            with self.subTest(key=key, invalid=invalid):
                old = self.hypothesis["tolerance"][key]
                self.hypothesis["tolerance"][key] = invalid
                self.reject()
                self.hypothesis["tolerance"][key] = old

    def test_family_covers_plan_before_measurement(self):
        self.hypothesis["multiple_comparison_correction"]["family_size"] = 1
        self.reject()

    def test_tested_alternatives_must_match_count(self):
        self.hypothesis["first_measurement_at"] = "2026-01-01T00:00:01Z"
        self.hypothesis["tested_alternatives"] = ["uniform-spacing null"]
        self.hypothesis["number_of_alternatives_tested"] = 1
        self.check_status("REGISTERED_BEFORE_MEASUREMENT")
        for count in (0, 2, True):
            with self.subTest(count=count):
                self.hypothesis["number_of_alternatives_tested"] = count
                self.reject()

    def test_duplicate_tested_alternatives_after_normalization(self):
        self.hypothesis["first_measurement_at"] = "2026-01-01T00:00:01Z"
        self.hypothesis["tested_alternatives"] = ["uniform-spacing null", " UNIFORM-SPACING NULL "]
        self.hypothesis["number_of_alternatives_tested"] = 2
        self.reject()

    def test_exact_tolerance_boundaries(self):
        for value in ("1e512", "1e-512", "9" * 512):
            with self.subTest(value=value):
                self.hypothesis["tolerance"]["value"] = value
                self.check_status("REGISTERED_PENDING_MEASUREMENT")
        for value in ("1e513", "1e-513", "9" * 513):
            with self.subTest(value=value):
                self.hypothesis["tolerance"]["value"] = value
                self.reject()

    def test_unplanned_tested_alternative_is_exploratory(self):
        self.hypothesis["first_measurement_at"] = "2026-01-01T00:00:01Z"
        self.hypothesis["tested_alternatives"] = [
            "uniform-spacing null",
            "predeclared geometric progression",
            "post-hoc astronomical ratio",
        ]
        self.hypothesis["number_of_alternatives_tested"] = 3
        self.hypothesis["multiple_comparison_correction"]["family_size"] = 3
        self.check_status("EXPLORATORY_POST_HOC")

    def test_duplicate_planned_alternatives_rejected(self):
        self.hypothesis["planned_alternatives"].append("UNIFORM-SPACING NULL")
        self.reject()

    def test_tested_alternative_requires_measurement_timestamp(self):
        self.hypothesis["tested_alternatives"] = ["uniform-spacing null"]
        self.hypothesis["number_of_alternatives_tested"] = 1
        self.reject()

    def test_tolerance_exponent_limit(self):
        self.hypothesis["tolerance"]["value"] = "1e999"
        self.reject()

    def test_other_correction_requires_explanation(self):
        correction = self.hypothesis["multiple_comparison_correction"]
        correction["method"] = []
        self.reject()
        correction["method"] = "OTHER"
        self.reject()
        correction["other_method"] = "Synthetic method"
        self.check_status("REGISTERED_PENDING_MEASUREMENT")
        correction["method"] = "BONFERRONI"
        self.reject()

    def test_null_distribution_and_replication_rules_required(self):
        self.hypothesis["null_distribution"]["sample_count"] = 0
        self.reject()
        self.hypothesis["null_distribution"]["sample_count"] = 1000
        self.hypothesis["replication_rule"]["independence_unit"] = " "
        self.reject()

    def test_measurement_timestamp_requires_timezone_and_valid_order(self):
        for timestamp in ("2026-01-01T00:00:01", "not-a-time", "2026-01-01T00:00:01+01:60"):
            with self.subTest(timestamp=timestamp):
                self.hypothesis["first_measurement_at"] = timestamp
                self.reject()

    def test_duplicate_ids_and_duplicate_json_fields_rejected(self):
        self.registry["hypotheses"].append(dict(self.hypothesis))
        self.reject()
        with self.assertRaises(RegistryError):
            json.loads('{"schema_version":"1.0","schema_version":"2.0"}', object_pairs_hook=unique_fields)

    def test_cli_invalid_json_exits_without_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text('{"schema_version":', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("validate.py")), str(path)],
                capture_output=True, timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")
            self.assertIn(b"invalid registry", result.stderr)


if __name__ == "__main__":
    unittest.main()
