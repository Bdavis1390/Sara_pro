"""Structured evidence records that preserve missing and contradictory results."""

from __future__ import annotations

from typing import Any

from .claim_gate import claim_gate
from .adapters.registry import ADAPTERS


def build_evidence_report(run_result: dict[str, Any]) -> dict[str, Any]:
    manifest = run_result["manifest"]
    modules = run_result["modules"]
    module_by_id = {item["module_id"]: item for item in modules}
    module_observations = [
        {
            "module_id": item["module_id"],
            "status": item["status"],
            "result": item.get("result"),
            "error": item.get("error"),
            "run_id": item.get("run_id"),
            "attempt_id": item.get("attempt_id"),
            "receipt_status": item.get("receipt_status"),
        }
        for item in modules
    ]
    missing = [
        {"item": f"module:{item['module_id']}", "status": item["status"]}
        for item in modules if item["status"] != "PASS"
    ]
    for item in modules:
        receipt_status = item.get("receipt_status")
        if receipt_status not in {None, "VERIFIED_RECEIPT", "VERIFIED_CONSUMPTION"}:
            missing.append({
                "item": f"module:{item['module_id']}:receipt",
                "status": receipt_status,
            })
    selected_ids = set(module_by_id)
    for planned_module in manifest["analysis_modules"]:
        if planned_module["id"] not in selected_ids:
            missing.append({
                "item": f"module:{planned_module['id']}",
                "status": "NOT_SELECTED",
            })
    declared_checks = {
        (output["id"], output["module_id"])
        for output in manifest["expected_outputs"]
    }
    observed_checks: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for check in run_result.get("expected_output_results", []):
        if not isinstance(check, dict):
            missing.append({"item": "expected_output:UNKNOWN", "status": "MALFORMED"})
            continue
        key = (check.get("output_id"), check.get("module_id"))
        if key not in declared_checks:
            missing.append({
                "item": f"expected_output:{check.get('output_id', 'UNKNOWN')}",
                "status": "UNEXPECTED_ASSESSMENT",
            })
            continue
        observed_checks.setdefault(key, []).append(check)
    for output in manifest["expected_outputs"]:
        key = (output["id"], output["module_id"])
        rows = observed_checks.get(key, [])
        if len(rows) != 1:
            missing.append({
                "item": f"expected_output:{output['id']}",
                "status": "MISSING_ASSESSMENT" if not rows else "DUPLICATE_ASSESSMENT",
            })
            continue
        check = rows[0]
        if check.get("status") not in {"EXACT_MATCH", "WITHIN_DECLARED_TOLERANCE"}:
            missing.append({
                "item": f"expected_output:{output['id']}",
                "status": check.get("status", "MALFORMED"),
            })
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

    configuration = []
    for module in manifest["analysis_modules"]:
        spec = ADAPTERS.get(module["id"])
        execution = module_by_id.get(module["id"], {})
        succeeded = execution.get("status") == "PASS" and execution.get("result") is not None
        receipt = execution.get("receipt")
        observations = receipt.get("setting_observations", {}) if isinstance(receipt, dict) else {}
        verified_receipt = execution.get("receipt_status") in {
            "VERIFIED_RECEIPT",
            "VERIFIED_CONSUMPTION",
        }
        if not module["parameters"]:
            parameters_status = "NOT_DECLARED"
        elif not succeeded:
            parameters_status = "NOT_EXECUTED"
        elif verified_receipt and isinstance(receipt, dict):
            parameter_observations = [
                observations[name]
                for name in module["parameters"]
                if name in observations
            ]
            if any(obs.get("status") == "UNKNOWN" for obs in parameter_observations):
                parameters_status = "UNKNOWN"
            elif any(obs.get("status") in {"NOT_EXECUTED", "NOT_DECLARED"} for obs in parameter_observations):
                parameters_status = "UNKNOWN"
            elif len(parameter_observations) != len(module["parameters"]):
                parameters_status = "UNKNOWN"
            elif all(obs.get("status") == "APPLIED" for obs in parameter_observations):
                parameters_status = "APPLIED"
            else:
                parameters_status = "UNKNOWN"
        else:
            parameters_status = "UNKNOWN"

        if module["random_seed"] is None:
            seed_status = "NOT_DECLARED"
        elif not succeeded:
            seed_status = "NOT_EXECUTED"
        elif verified_receipt and isinstance(receipt, dict) and "seed" in observations:
            seed_status = observations["seed"].get("status", "UNKNOWN")
            if seed_status not in {"APPLIED", "UNUSED", "UNKNOWN", "NOT_EXECUTED", "NOT_DECLARED"}:
                seed_status = "UNKNOWN"
            if seed_status == "UNUSED":
                seed_status = "UNKNOWN"
        else:
            seed_status = "UNKNOWN"

        if parameters_status == "UNKNOWN":
            missing.append({
                "item": f"module:{module['id']}:parameters",
                "status": "UNKNOWN",
            })
        if seed_status == "UNKNOWN":
            missing.append({
                "item": f"module:{module['id']}:random_seed",
                "status": "UNKNOWN",
            })

        effective_parameters = {
            name: observations[name]["effective_value"]
            for name in module["parameters"]
            if name in observations
            and observations[name].get("status") == "APPLIED"
        }
        effective_seed = (
            observations["seed"].get("effective_value")
            if "seed" in observations
            and observations["seed"].get("status") == "APPLIED"
            else None
        )

        configuration.append({
            "id": module["id"],
            "version": module["version"],
            "source_ref": module["source_ref"],
            "declared_parameters": module["parameters"],
            "declared_random_seed": module["random_seed"],
            "effective_parameters": effective_parameters,
            "effective_random_seed": effective_seed,
            "parameters_status": parameters_status,
            "random_seed_status": seed_status,
        })

    return {
        "run_id": run_result.get("run_id"),
        "assessment": run_result["assessment"],
        "experiment_id": manifest["experiment_id"],
        "input_references": run_result["input_digests"],
        "execution_configuration": {
            "analysis_modules": configuration,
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
