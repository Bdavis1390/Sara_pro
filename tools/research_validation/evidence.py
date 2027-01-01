"""Structured evidence records that preserve missing and contradictory results."""

from __future__ import annotations

from typing import Any

from .claim_gate import claim_gate
from .adapters.registry import ADAPTERS


def build_evidence_report(run_result: dict[str, Any]) -> dict[str, Any]:
    manifest = run_result["manifest"]
    modules = run_result["modules"]
    module_observations = [
        {
            "module_id": item["module_id"],
            "status": item["status"],
            "result": item.get("result"),
            "error": item.get("error"),
        }
        for item in modules
    ]
    missing = [
        {"item": f"module:{item['module_id']}", "status": item["status"]}
        for item in modules if item["status"] != "PASS"
    ]
    if manifest["registration"]["first_measurement_at"] is None:
        missing.append({"item": "first_measurement_at", "status": "UNKNOWN"})
    for dataset in manifest["datasets"]:
        if dataset["provenance"]["status"] != "KNOWN":
            missing.append({
                "item": f"dataset_provenance:{dataset['id']}",
                "status": dataset["provenance"]["status"],
            })
    supporting = []
    contradictory = []
    for item in modules:
        result = item.get("result")
        if isinstance(result, dict):
            support_items = result.get("supporting_evidence", [])
            contradiction_items = result.get("contradictory_evidence", [])
            supporting.extend(
                {"module_id": item["module_id"], "observation": evidence}
                for evidence in support_items if isinstance(support_items, list)
            )
            contradictory.extend(
                {"module_id": item["module_id"], "observation": evidence}
                for evidence in contradiction_items if isinstance(contradiction_items, list)
            )
    return {
        "experiment_id": manifest["experiment_id"],
        "input_references": run_result["input_digests"],
        "execution_configuration": {
            "analysis_modules": [
                {
                    "id": module["id"], "version": module["version"], "source_ref": module["source_ref"],
                    "declared_parameters": module["parameters"],
                    "declared_random_seed": module["random_seed"],
                    "effective_parameters": module["parameters"] if ADAPTERS.get(module["id"]) and ADAPTERS[module["id"]].consumes_parameters else {},
                    "effective_random_seed": module["random_seed"] if ADAPTERS.get(module["id"]) and ADAPTERS[module["id"]].consumes_random_seed else None,
                    "parameters_status": "APPLIED" if ADAPTERS.get(module["id"]) and ADAPTERS[module["id"]].consumes_parameters else ("UNUSED" if module["parameters"] else "NOT_DECLARED"),
                    "random_seed_status": "APPLIED" if ADAPTERS.get(module["id"]) and ADAPTERS[module["id"]].consumes_random_seed else ("UNUSED" if module["random_seed"] is not None else "NOT_DECLARED"),
                }
                for module in manifest["analysis_modules"]
            ],
            "execution_limits": manifest["execution_limits"],
        },
        "module_results": module_observations,
        "expected_output_results": run_result["expected_output_results"],
        "relevant_observations": module_observations,
        "supporting_evidence": {
            "status": "KNOWN" if supporting else "UNKNOWN", "items": supporting,
        },
        "contradictory_evidence": {
            "status": "KNOWN" if contradictory else "UNKNOWN", "items": contradictory,
        },
        "missing_evidence": missing,
        "statistical_outputs": [
            item["result"] for item in modules
            if item.get("result") is not None
        ],
        "statistical_evaluation": run_result["statistical_evaluation"],
        "negative_control_results": {"status": "NOT_RUN", "items": []},
        "reproduction_discrepancies": {"status": "NOT_APPLICABLE", "items": []},
        "execution_status": run_result["overall_status"],
        "evidence_status": "INCOMPLETE" if missing else "COMPLETE",
        "reproduction_status": "NOT_ASSESSED",
        "limitations": [
            "Automated validation establishes software behavior only for the recorded configuration.",
            "A mismatch or incomplete module run is not a successful reproduction.",
            "Support and contradiction are not inferred from numerical output.",
        ],
        "reviewer_requirements": ["Independent review of provenance, controls, and claim scope."],
        "claim": claim_gate(manifest["claim_state_ceiling"], run_result["registration_status"]),
    }
