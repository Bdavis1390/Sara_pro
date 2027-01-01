import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.semantic_role_alignment.alignment import (
    AlignmentError,
    SCHEMA,
    unique_fields,
    validate_alignment,
)


class SemanticRoleAlignmentTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(Path(__file__).with_name("example.json").read_text())
        self.reconstructed, self.published = self.record["translations"]

    def test_schema_role_status_matrix(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("Optional jsonschema dependency unavailable")
        Draft202012Validator.check_schema(SCHEMA)
        Draft202012Validator(SCHEMA).validate(self.record)
        validator = Draft202012Validator({
            "$defs": SCHEMA["$defs"], "$ref": "#/$defs/roleAlignment"
        })
        role = self.reconstructed["role_alignments"][0].copy()
        for status in ("SUPPLIED", "OMITTED", "ADDED", "AMBIGUOUS"):
            for targets in ([], ["p1"], ["p1", "p1"]):
                for source in (None, "c1"):
                    for ambiguity in (None, "OTHER"):
                        role.update(status=status, target_phrase_ids=targets,
                                    source_concept_id=source, ambiguity_class=ambiguity)
                        expected = (
                            len(targets) == (0 if status == "OMITTED" else 1)
                            and (source is None) == (status == "ADDED")
                            and (ambiguity is not None) == (status == "AMBIGUOUS")
                        )
                        with self.subTest(role=dict(role)):
                            self.assertEqual(validator.is_valid(role), expected)

    def reject(self):
        with self.assertRaises(AlignmentError):
            validate_alignment(self.record)

    def test_schema_is_versioned_and_closed(self):
        self.assertEqual(SCHEMA["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertFalse(SCHEMA["additionalProperties"])
        self.assertEqual(SCHEMA["properties"]["schema_version"]["const"], "1.0")

    def test_synthetic_report_compares_roles_without_lexical_score(self):
        report = validate_alignment(self.record)
        self.assertIsNone(report["lexical_accuracy_score"])
        comparison = {
            entry["source_concept_id"]: entry["by_translation"]
            for entry in report["semantic_role_comparison"]
        }
        self.assertEqual(comparison["c-agent"]["reconstruction-a"], "SUPPLIED")
        self.assertEqual(comparison["c-agent"]["published-b"], "SUPPLIED")
        self.assertEqual(comparison["c-manner"]["reconstruction-a"], "AMBIGUOUS")
        self.assertEqual(comparison["c-manner"]["published-b"], "OMITTED")

    def test_paraphrastic_alignment_is_valid_despite_different_tokens(self):
        self.assertNotEqual(
            self.reconstructed["tokens"][0]["text"],
            self.published["tokens"][0]["text"],
        )
        report = validate_alignment(self.record)
        self.assertEqual(
            report["translations"][1]["token_alignments"][0]["alignment_type"],
            "PARAPHRASTIC",
        )
        self.assertEqual(report["translations"][0]["semantic_role_counts"]["SUPPLIED"], 3)

    def test_added_and_omitted_alignment_shapes(self):
        self.published["token_alignments"].append(
            {"source_token_ids": [], "target_token_ids": ["pb1"], "alignment_type": "ADDED"}
        )
        validate_alignment(self.record)
        self.published["token_alignments"][-1]["alignment_type"] = "DIRECT"
        self.reject()

    def test_unknown_token_and_phrase_references_rejected(self):
        self.reconstructed["token_alignments"][0]["target_token_ids"] = ["missing"]
        self.reject()
        self.setUp()
        self.published["role_alignments"][0]["target_phrase_ids"] = ["missing"]
        self.reject()

    def test_role_alignment_must_match_source_role(self):
        self.reconstructed["role_alignments"][0]["role"] = "PATIENT"
        self.reject()

    def test_malformed_role_types_raise_validation_error(self):
        self.record["source"]["semantic_roles"][0]["role"] = ["AGENT"]
        self.reject()

    def test_each_source_role_must_be_aligned_once_per_translation(self):
        self.published["role_alignments"].pop()
        self.reject()
        self.setUp()
        self.published["role_alignments"].append(copy.deepcopy(self.published["role_alignments"][0]))
        self.reject()

    def test_ambiguity_requires_class_and_target_phrase(self):
        alignment = self.reconstructed["role_alignments"][3]
        alignment["ambiguity_class"] = None
        self.reject()
        alignment["ambiguity_class"] = "LEXICAL_SENSE"
        alignment["target_phrase_ids"] = []
        self.reject()

    def test_variant_dependency_must_reference_declared_variant(self):
        dependency = self.published["role_alignments"][2]["manuscript_variant_dependency"]
        dependency["variant_ids"] = ["unknown"]
        self.reject()
        dependency["variant_ids"] = []
        self.reject()

    def test_published_and_reconstructed_records_both_required(self):
        self.published["kind"] = "RECONSTRUCTED"
        self.reject()

    def test_empty_translation_tokens_or_phrases_rejected(self):
        self.published["tokens"] = []
        self.reject()
        self.setUp()
        self.published["phrases"] = []
        self.reject()

    def test_duplicate_json_fields_rejected(self):
        with self.assertRaises(AlignmentError):
            json.loads('{"schema_version":"1.0","schema_version":"2.0"}', object_pairs_hook=unique_fields)

    def test_cli_invalid_input_fails_without_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            path.write_text('{"schema_version":', encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("validate.py")), str(path)],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")

    def test_cli_duplicate_fields_fails_without_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text(
                '{"schema_version":"1.0","schema_version":"2.0"}',
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("validate.py")), str(path)],
                capture_output=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
