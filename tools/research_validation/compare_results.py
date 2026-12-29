"""Compare independent execution reports without widening declared tolerances."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from typing import Any


class ComparisonError(ValueError):
    """Comparison input is malformed or does not declare its policy."""


def _reject_constant(value: str) -> None:
    raise ComparisonError(f"non-finite number: {value}")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ComparisonError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(
            path.read_text(encoding="utf-8"),
            object_pairs_hook=_unique_fields,
            parse_constant=_reject_constant,
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise ComparisonError(f"unable to load comparison report: {path.name}") from exc
    if not isinstance(data, dict):
        raise ComparisonError("comparison reports must be JSON objects")
    if "deterministic_result" in data:
        deterministic = data["deterministic_result"]
        if not isinstance(deterministic, dict) or any(
            key in data and data[key] != value for key, value in deterministic.items()
        ):
            raise ComparisonError("conflicting or malformed deterministic result")
        data = deterministic | {
            "manifest": data.get("manifest"),
            "execution_metadata": data.get("execution_metadata"),
        }
    if not isinstance(data.get("manifest"), dict) or not isinstance(data.get("modules"), list):
        raise ComparisonError("report must contain manifest and module results")
    return data


def _numeric_equal(path: str, left: Any, right: Any, tolerances: dict[str, Any], differences: list[dict[str, Any]]) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        equal = type(left) is type(right) and left == right
    elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
        try:
            left_number, right_number = float(left), float(right)
        except (OverflowError, ValueError):
            differences.append({"path": path, "reason": "number exceeds finite comparison range"})
            return False
        if not math.isfinite(left_number) or not math.isfinite(right_number):
            differences.append({"path": path, "reason": "non-finite"})
            return False
        if left == right:
            return True
        tolerance = tolerances.get(path)
        delta = abs(left - right)
        equal = bool(delta) and tolerance is not None and delta <= tolerance
        differences.append({
            "path": path, "reference": left, "candidate": right, "absolute_difference": None if delta == math.inf else delta,
            "declared_tolerance": tolerance, "within_declared_tolerance": equal,
        })
    elif isinstance(left, dict) and isinstance(right, dict):
        equal = set(left) == set(right)
        if not equal:
            differences.append({"path": path, "reason": "object keys differ"})
        for key in sorted(set(left) & set(right)):
            equal = _numeric_equal(f"{path}.{key}" if path else key, left[key], right[key], tolerances, differences) and equal
    elif isinstance(left, list) and isinstance(right, list):
        equal = len(left) == len(right)
        if not equal:
            differences.append({"path": path, "reason": "array lengths differ"})
        for index, (left_item, right_item) in enumerate(zip(left, right)):
            equal = _numeric_equal(f"{path}[{index}]", left_item, right_item, tolerances, differences) and equal
    else:
        equal = type(left) is type(right) and left == right
        if not equal:
            differences.append({"path": path, "reference": left, "candidate": right})
    return equal


def _complete_evidence(report: dict[str, Any]) -> bool:
    """Require reported coverage of the actual manifest before comparing values."""
    manifest = report.get("manifest")
    if not isinstance(manifest, dict) or not report.get("manifest_sha256"):
        return False
    if report.get("schema_version") != "1.0" or report.get("experiment_id") != manifest.get("experiment_id"):
        return False
    if report.get("registration_status") != "REGISTERED_BEFORE_MEASUREMENT":
        return False
    try:
        expected = {(o["id"], o["module_id"]) for o in manifest["expected_outputs"]}
        checks = report["expected_output_results"]
        covered = {(o["output_id"], o["module_id"]) for o in checks
                   if o["status"] in {"EXACT_MATCH", "WITHIN_DECLARED_TOLERANCE"}}
        pins = {(m["id"], m["version"], m["source_ref"]) for m in manifest["analysis_modules"]}
        actual = {(m["module_id"], m["version"], m["source_ref"]) for m in report["modules"]
                  if m.get("result") is not None}
        digests = {f["path"]: f["sha256"] for d in manifest["datasets"] for f in d["files"]}
        stats = report["statistical_evaluation"]
        return bool(
            expected and expected == covered and len(checks) == len(expected)
            and pins and pins == actual and len(actual) == len(report["modules"])
            and digests and digests == report["input_digests"]
            and not stats["unexecuted_planned"] and not stats["unplanned_exploratory"]
        )
    except (KeyError, TypeError, AttributeError):
        return False


def compare_reports(reference: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    if reference.get("schema_version") != candidate.get("schema_version"):
        outcome = "INCOMPATIBLE_VERSION"
    else:
        outcome = ""
    ref_modules = {item.get("module_id"): item for item in reference["modules"] if isinstance(item, dict)}
    cand_modules = {item.get("module_id"): item for item in candidate["modules"] if isinstance(item, dict)}
    if len(ref_modules) != len(reference["modules"]) or len(cand_modules) != len(candidate["modules"]):
        return {
            "outcome": "INSUFFICIENT_EVIDENCE",
            "numerical_outcome": "INSUFFICIENT_EVIDENCE",
            "scientific_confirmation": False,
            "differences": [{"reason": "module results are malformed or contain duplicate identifiers"}],
            "environment_differences": [],
            "tolerance_policy": "Only exact, predeclared path-specific absolute tolerances are applied.",
        }
    if not outcome and (
        set(ref_modules) != set(cand_modules)
        or any(
            ref_modules[key].get("version") != cand_modules[key].get("version")
            or ref_modules[key].get("source_ref") != cand_modules[key].get("source_ref")
            for key in set(ref_modules) & set(cand_modules)
        )
    ):
        outcome = "INCOMPATIBLE_VERSION"
    if not outcome and reference.get("input_digests") != candidate.get("input_digests"):
        outcome = "INPUT_MISMATCH"
    if not outcome and reference.get("manifest_sha256") != candidate.get("manifest_sha256"):
        outcome = "INSUFFICIENT_EVIDENCE"
    output_checks = reference.get("expected_output_results", []) + candidate.get("expected_output_results", [])
    if not outcome and any(item.get("status") == "DISCREPANCY" for item in output_checks):
        outcome = "DISCREPANCY"
    if not outcome and any(item.get("status") == "MISSING_RESULT" for item in output_checks):
        outcome = "MISSING_RESULT"
    if not outcome and (
        reference.get("overall_status") == "EXPLORATORY"
        or candidate.get("overall_status") == "EXPLORATORY"
    ):
        outcome = "INSUFFICIENT_EVIDENCE"
    if not outcome and (
        reference.get("overall_status") == "FAILED"
        or candidate.get("overall_status") == "FAILED"
    ):
        outcome = "DISCREPANCY"
    if not outcome and (
        reference.get("overall_status") != "COMPLETE"
        or candidate.get("overall_status") != "COMPLETE"
        or any(item.get("status") != "PASS" for item in reference["modules"] + candidate["modules"])
    ):
        outcome = "MISSING_RESULT"

    if not outcome and (not _complete_evidence(reference) or not _complete_evidence(candidate)
                        or reference["manifest"] != candidate["manifest"]):
        outcome = "INSUFFICIENT_EVIDENCE"

    ref_plan = reference["manifest"].get("statistical_plan")
    cand_plan = candidate["manifest"].get("statistical_plan")
    if not outcome and (not isinstance(ref_plan, dict) or not isinstance(cand_plan, dict)):
        outcome = "INSUFFICIENT_EVIDENCE"
    tolerances = ref_plan.get("numeric_tolerances", {}) if isinstance(ref_plan, dict) else {}
    if not outcome and (tolerances != (cand_plan or {}).get("numeric_tolerances", {}) or not isinstance(tolerances, dict)):
        outcome = "INSUFFICIENT_EVIDENCE"
    if not outcome:
        for value in tolerances.values():
            try:
                valid = (
                    not isinstance(value, bool) and isinstance(value, (int, float))
                    and math.isfinite(float(value)) and value >= 0
                )
            except (OverflowError, ValueError):
                valid = False
            if not valid:
                outcome = "INSUFFICIENT_EVIDENCE"
                break

    differences: list[dict[str, Any]] = []
    if not outcome:
        ref_outputs = {key: item.get("result") for key, item in ref_modules.items()}
        cand_outputs = {key: item.get("result") for key, item in cand_modules.items()}
        matched = _numeric_equal("modules", ref_outputs, cand_outputs, tolerances, differences)
        outcome = "EXACT_MATCH" if matched and not differences else (
            "WITHIN_DECLARED_TOLERANCE"
            if differences and all(item.get("within_declared_tolerance") is True for item in differences)
            else "DISCREPANCY"
        )

    ref_env = (reference.get("execution_metadata") or {})
    cand_env = (candidate.get("execution_metadata") or {})
    environment_fields = ("python", "platform")
    environment_differences = [
        {"field": key, "reference": ref_env.get(key), "candidate": cand_env.get(key)}
        for key in environment_fields if ref_env.get(key) != cand_env.get(key)
    ]
    numerical_outcome = outcome
    if outcome in {"EXACT_MATCH", "WITHIN_DECLARED_TOLERANCE"} and environment_differences:
        outcome = "ENVIRONMENT_DIFFERENCE"
    return {
        "outcome": outcome,
        "numerical_outcome": numerical_outcome,
        "scientific_confirmation": False,
        "differences": differences,
        "environment_differences": environment_differences,
        "tolerance_policy": "Only exact, predeclared path-specific absolute tolerances are applied.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = compare_reports(_load(args.reference), _load(args.candidate))
    except ComparisonError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    return 0 if result["outcome"] in {"EXACT_MATCH", "WITHIN_DECLARED_TOLERANCE"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
