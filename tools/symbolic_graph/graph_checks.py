import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tools.symbolic_graph.validate import SCHEMA, Draft202012Validator, unique_fields, validate_graph


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.graph = json.loads(Path(__file__).with_name("example.json").read_text())
        self.edge = self.graph["edges"][0]

    def reject(self):
        with self.assertRaises(ValueError):
            validate_graph(self.graph)

    def test_schema(self):
        Draft202012Validator.check_schema(SCHEMA)

    def test_cited_resemblance_is_only_a_hypothesis(self):
        self.edge["source"] = "Synthetic comparison"
        self.assertEqual(validate_graph(self.graph), {
            "explicit_edges": {"RESEMBLES": 1},
            "resemblance_hypotheses": 1,
            "documented_transmissions": 0,
        })

    def test_transmission_is_separate(self):
        self.graph["edges"].append(dict(self.edge, type="COPIED_FROM", source="Synthetic record"))
        report = validate_graph(self.graph)
        self.assertEqual(report["documented_transmissions"], 1)
        self.assertEqual(report["resemblance_hypotheses"], 1)
        self.assertEqual(report["explicit_edges"], {"COPIED_FROM": 1, "RESEMBLES": 1})

    def test_missing_or_blank_source(self):
        for kind in ("COPIED_FROM", "SUPPORTED_BY", "ASSOCIATED_WITH", "DOCUMENTED_BY"):
            with self.subTest(kind=kind):
                self.edge.update(type=kind)
                self.edge.pop("source", None)
                self.reject()
                self.edge["source"] = "  "
                self.reject()

    def test_no_implicit_upgrade(self):
        for field in ("causation", "claim_state", "meaning", "provenance"):
            with self.subTest(field=field):
                self.edge[field] = "verified"
                self.reject()
                del self.edge[field]
        self.edge["type"] = "CAUSES"
        self.reject()

    def test_translation_attribution(self):
        self.edge.update(type="TRANSLATED_AS", to="t", witness="w")
        self.reject()
        self.edge["source"] = "Synthetic folio 1"
        validate_graph(self.graph)
        del self.edge["witness"]
        self.reject()
        for witness in ("a", "missing"):
            self.edge["witness"] = witness
            self.reject()
        self.edge.update(witness="w", to="a")
        self.reject()

    def test_measurement(self):
        self.edge.update(type="MEASURED_AS", to="m", unit="mm", value=-1.5, uncertainty=0)
        validate_graph(self.graph)
        for key in ("unit", "value", "uncertainty"):
            value = self.edge.pop(key)
            self.reject()
            self.edge[key] = value
        for key, value in (("unit", " "), ("value", True), ("value", float("nan")),
                           ("uncertainty", -1), ("uncertainty", float("inf")), ("to", "a")):
            with self.subTest(key=key, value=value):
                old = self.edge[key]
                self.edge[key] = value
                self.reject()
                self.edge[key] = old

    def test_references(self):
        for key in ("from", "to"):
            old = self.edge[key]
            self.edge[key] = "missing"
            self.reject()
            self.edge[key] = old
        self.graph["nodes"].append(self.graph["nodes"][0])
        self.reject()

    def test_duplicate_fields(self):
        with self.assertRaises(ValueError):
            json.loads('{"type":"RESEMBLES","type":"COPIED_FROM"}', object_pairs_hook=unique_fields)

    def test_cli_rejects_malformed_input_without_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.json"
            for data in ('{"version":', '{"version":"1","nodes":[],"edges":[],"edges":[]}'):
                path.write_text(data, encoding="utf-8")
                result = subprocess.run(
                    [sys.executable, str(Path(__file__).with_name("validate.py")), str(path)],
                    capture_output=True, timeout=5,
                )
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
