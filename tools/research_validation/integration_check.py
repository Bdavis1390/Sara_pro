"""Check adapters in a disposable checkout with all four reviewed public snapshots."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .adapters.registry import ADAPTERS
from .compare_results import compare_reports
from .runner import run_manifest


def main():
    root = Path(__file__).resolve().parents[1]
    base = json.loads((root / "research_validation/examples/manifest.json").read_text())
    contracts = {
        "symbolic_graph": {"resemblance_hypotheses": 1, "documented_transmissions": 0},
        "hypothesis_preregistry": {"hypothesis_count": 1},
        "semantic_role_alignment": {"claim_state": "HYPOTHESIS", "lexical_accuracy_score": None},
        "decipherment_harness": {"token_count": 8},
    }
    with TemporaryDirectory() as directory:
        work = Path(directory)
        data = deepcopy(base)
        data.update(experiment_id="four-public-fixtures", datasets=[], analysis_modules=[],
                    expected_outputs=[], planned_alternatives=[])
        data["statistical_plan"]["numeric_tolerances"] = {}
        for name, expected in contracts.items():
            content = (root / name / "example.json").read_bytes()
            if name == "decipherment_harness":
                # This adapter accepts only the token sequence. No blind-test claim.
                content = json.dumps({"tokens": json.loads(content)["tokens"]}).encode()
            filename = name + ".json"
            (work / filename).write_bytes(content)
            dataset = deepcopy(base["datasets"][0])
            dataset.update(id=name, files=[{"path": filename, "sha256": hashlib.sha256(content).hexdigest()}])
            data["datasets"].append(dataset)
            pin = ADAPTERS[name].source_ref
            data["analysis_modules"].append(dict(
                base["analysis_modules"][0], id=name, version=pin, source_ref=pin,
                input_dataset_ids=[name], alternative_id=None,
            ))
            data["expected_outputs"].append({
                "id": name, "module_id": name, "description": "Synthetic contract", "expected": expected,
            })
        path = work / "manifest.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        first = run_manifest(path)
        for module in first["modules"]:
            print(module["module_id"], module["status"], module.get("error", ""))
        if first["overall_status"] != "COMPLETE":
            raise SystemExit(first["overall_status"])
        repeat = run_manifest(path)
        comparison = compare_reports(first, repeat)
        print(comparison["outcome"])
        return int(comparison["outcome"] != "EXACT_MATCH")


if __name__ == "__main__":
    raise SystemExit(main())
