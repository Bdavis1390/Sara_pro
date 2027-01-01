"""Bounded offline runner using only statically allowlisted adapters."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import math
import multiprocessing
from pathlib import Path
import platform
import queue
import sys
import time
from typing import Any

from .adapters.registry import ADAPTERS, AdapterInputError, AdapterUnavailable, decode_dataset, verify_snapshot
from .dashboard import render_dashboard
from .evidence import build_evidence_report
from .manifest import ManifestError, load_manifest
from .report import render_markdown


def _compare_expected(expected: Any, observed: Any, path: str, tolerances: dict[str, float],
                      differences: list[dict[str, Any]]) -> tuple[bool, bool]:
    """Compare declared output fields; return (matches, used_tolerance)."""

    if isinstance(expected, bool) or isinstance(observed, bool):
        matches = type(expected) is type(observed) and expected == observed
        if not matches:
            differences.append({"path": path, "expected": expected, "observed": observed})
        return matches, False
    if isinstance(expected, (int, float)) and isinstance(observed, (int, float)):
        if not math.isfinite(float(expected)) or not math.isfinite(float(observed)):
            differences.append({"path": path, "reason": "non-finite output"})
            return False, False
        if expected == observed:
            return True, False
        tolerance = tolerances.get(path)
        delta = abs(expected - observed)
        if delta and tolerance is not None and delta <= tolerance:
            return True, True
        differences.append({
            "path": path, "expected": expected, "observed": observed,
            "absolute_difference": None if delta == math.inf else delta, "declared_tolerance": tolerance,
        })
        return False, False
    if isinstance(expected, dict) and isinstance(observed, dict):
        matches = True
        used_tolerance = False
        for key, expected_value in expected.items():
            if key not in observed:
                differences.append({"path": f"{path}.{key}", "reason": "expected output missing"})
                matches = False
                continue
            field_matches, field_tolerance = _compare_expected(
                expected_value, observed[key], f"{path}.{key}", tolerances, differences
            )
            matches = field_matches and matches
            used_tolerance = field_tolerance or used_tolerance
        return matches, used_tolerance
    if isinstance(expected, list) and isinstance(observed, list):
        if len(expected) != len(observed):
            differences.append({"path": path, "reason": "array lengths differ"})
            return False, False
        match = True
        used_tolerance = False
        for index, (expected_value, observed_value) in enumerate(zip(expected, observed)):
            field_matches, field_tolerance = _compare_expected(
                expected_value, observed_value, f"{path}[{index}]", tolerances, differences
            )
            match = field_matches and match
            used_tolerance = field_tolerance or used_tolerance
        return match, used_tolerance
    matches = type(expected) is type(observed) and expected == observed
    if not matches:
        differences.append({"path": path, "expected": expected, "observed": observed})
    return matches, False


def _worker(result_queue: Any, module_id: str, module: dict[str, Any], payloads: list[Any]) -> None:
    spec = ADAPTERS[module_id]
    if module["version"] != spec.source_ref or module["source_ref"] != spec.source_ref:
        result_queue.put({"status": "INCOMPATIBLE_VERSION", "error": "module version/source_ref does not match the pinned adapter"})
        return
    try:
        verify_snapshot(module_id)
        result = spec.execute(payloads, module["parameters"], module["random_seed"])
        canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
        result_queue.put({"status": "PASS", "result_json": canonical})
    except AdapterUnavailable as exc:
        result_queue.put({"status": "UNAVAILABLE", "error": str(exc)})
    except Exception as exc:  # Adapter boundary: retain the failing module and structured error.
        result_queue.put({"status": "FAIL", "error": f"{type(exc).__name__}: {str(exc)[:500]}"})


def _execute_one(
    module: dict[str, Any], payloads: list[Any], timeout: float, max_output_bytes: int
) -> dict[str, Any]:
    module_id = module["id"]
    base = {"module_id": module_id, "version": module["version"], "source_ref": module["source_ref"]}
    spec = ADAPTERS.get(module_id)
    if spec is None:
        return {**base, "status": "UNAVAILABLE", "error": "no adapter is registered for this module"}
    if module["version"] != spec.source_ref or module["source_ref"] != spec.source_ref:
        return {**base, "status": "INCOMPATIBLE_VERSION", "error": "module version/source_ref does not match the pinned adapter"}
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue(maxsize=1)
    process = context.Process(target=_worker, args=(result_queue, module_id, module, payloads))
    started = time.monotonic()
    process.start()
    try:
        worker_result = result_queue.get(timeout=max(0.0, timeout - (time.monotonic() - started)))
        process.join(max(0.0, timeout - (time.monotonic() - started)))
    except queue.Empty:
        worker_result = {"status": "FAIL", "error": "worker exited without a result"}
    except KeyboardInterrupt:
        if process.is_alive():
            process.terminate()
            process.join()
        result_queue.close()
        return {**base, "status": "INTERRUPTED", "error": "runner interrupted by operator",
                "_elapsed_seconds": time.monotonic() - started}
    elapsed = time.monotonic() - started
    if process.is_alive():
        process.terminate()
        process.join()
        result_queue.close()
        return {**base, "status": "INTERRUPTED", "error": "module exceeded its declared runtime limit",
                "_elapsed_seconds": elapsed}
    result_queue.close()
    record = {**base, "status": worker_result["status"], "_elapsed_seconds": elapsed}
    if "error" in worker_result:
        record["error"] = worker_result["error"]
    if "result_json" in worker_result:
        try:
            result_bytes = worker_result["result_json"].encode("utf-8")
            if len(result_bytes) > max_output_bytes:
                record.update(status="FAIL", error="module output exceeds declared byte limit")
            else:
                parsed_result = json.loads(worker_result["result_json"])
                if parsed_result is None:
                    record.update(status="FAIL", error="adapter returned JSON null instead of a result object")
                else:
                    record["result"] = parsed_result
        except (UnicodeEncodeError, json.JSONDecodeError) as exc:
            record.update(status="FAIL", error=f"invalid adapter output: {type(exc).__name__}")
    return record


def run_manifest(manifest_path: Path, selected_modules: list[str] | None = None, dry_run: bool = False) -> dict[str, Any]:
    validated = load_manifest(manifest_path, verify=True)
    manifest = validated["manifest"]
    modules = manifest["analysis_modules"]
    if selected_modules:
        if len(set(selected_modules)) != len(selected_modules):
            raise ManifestError("module selection contains duplicate identifiers")
        unknown = set(selected_modules) - {module["id"] for module in modules}
        if unknown:
            raise ManifestError(f"selected module is not in manifest: {', '.join(sorted(unknown))}")
        modules = [module for module in modules if module["id"] in selected_modules]
        if not modules:
            raise ManifestError("module selection is empty")

    datasets: dict[str, Any] = {}
    for dataset in manifest["datasets"]:
        if len(dataset["files"]) != 1:
            if dataset["files"]:
                datasets[dataset["id"]] = {"_adapter_error": "dataset must contain exactly one JSON file"}
            continue
        path = manifest_path.parent / dataset["files"][0]["path"]
        try:
            content = path.read_bytes()
            expected_digest = dataset["files"][0]["sha256"]
            if hashlib.sha256(content).hexdigest() != expected_digest:
                raise ManifestError(f"input integrity changed during read: {dataset['files'][0]['path']}")
            datasets[dataset["id"]] = decode_dataset(content)
        except ManifestError:
            raise
        except (OSError, AdapterInputError) as exc:
            datasets[dataset["id"]] = {"_adapter_error": f"{type(exc).__name__}: {str(exc)[:300]}"}

    results = []
    timings = []
    planned_alternative_ids = {item["id"] for item in manifest["planned_alternatives"]}
    deadline = time.monotonic() + manifest["execution_limits"]["timeout_seconds"]
    interrupted = False
    for module in modules:
        alternative_status = (
            "UNPLANNED_EXPLORATORY"
            if module["alternative_id"] is not None and module["alternative_id"] not in planned_alternative_ids
            else "PLANNED" if module["alternative_id"] is not None else "NOT_APPLICABLE"
        )
        if dry_run:
            spec = ADAPTERS.get(module["id"])
            status = "PINNED_NOT_EXECUTED" if spec and module["source_ref"] == spec.source_ref and module["version"] == spec.source_ref else (
                "UNAVAILABLE" if spec is None else "INCOMPATIBLE_VERSION"
            )
            results.append({"module_id": module["id"], "version": module["version"],
                            "source_ref": module["source_ref"], "status": status,
                            "alternative_status": alternative_status})
            timings.append({"module_id": module["id"], "elapsed_seconds": 0.0})
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0 or interrupted:
            status = "NOT_RUN" if interrupted else "INTERRUPTED"
            results.append({
                "module_id": module["id"], "version": module["version"], "source_ref": module["source_ref"],
                "status": status, "alternative_status": alternative_status,
                "error": "execution stopped before this module began",
            })
            timings.append({"module_id": module["id"], "elapsed_seconds": 0.0})
            continue
        payloads = []
        contract_error = None
        for dataset_id in module["input_dataset_ids"]:
            payload = datasets.get(dataset_id)
            if payload is None:
                contract_error = f"input dataset unavailable: {dataset_id}"
                break
            if isinstance(payload, dict) and "_adapter_error" in payload:
                contract_error = payload["_adapter_error"]
                break
            payloads.append(payload)
        if contract_error:
            results.append({"module_id": module["id"], "version": module["version"],
                            "source_ref": module["source_ref"], "status": "NOT_DISPATCHED",
                            "attempt_state": "NOT_STARTED",
                            "alternative_status": alternative_status, "error": contract_error})
            timings.append({"module_id": module["id"], "elapsed_seconds": 0.0})
        else:
            record = _execute_one(
                module, payloads, remaining,
                manifest["execution_limits"]["max_output_bytes"],
            )
            timings.append({"module_id": module["id"], "elapsed_seconds": record.pop("_elapsed_seconds", 0.0)})
            record["alternative_status"] = alternative_status
            results.append(record)
            interrupted = record["status"] == "INTERRUPTED"

    statuses = {item["status"] for item in results}
    preregistration_valid = validated["registration_status"] == "REGISTERED_BEFORE_MEASUREMENT"
    planned_execution = all(item.get("alternative_status") != "UNPLANNED_EXPLORATORY" for item in results)
    complete_selection = len(results) == len(manifest["analysis_modules"])
    planned_comparisons = manifest["statistical_plan"]["tests"]
    executed_comparisons = [
        item["result"]["comparison_id"]
        for item in results
        if isinstance(item.get("result"), dict)
        and isinstance(item["result"].get("comparison_id"), str)
    ]
    from .statistics import comparison_tracking

    statistical_evaluation = comparison_tracking(planned_comparisons, executed_comparisons)
    planned_comparisons_complete = not statistical_evaluation["unexecuted_planned"]
    planned_execution = planned_execution and not statistical_evaluation["unplanned_exploratory"]
    module_results = {item["module_id"]: item for item in results}
    expected_output_results = []
    for output in manifest["expected_outputs"]:
        module_result = module_results.get(output["module_id"])
        if module_result is None or module_result.get("status") != "PASS" or "result" not in module_result:
            expected_output_results.append({
                "output_id": output["id"], "module_id": output["module_id"], "status": "MISSING_RESULT",
            })
            continue
        differences = []
        matches, used_tolerance = _compare_expected(
            output["expected"], module_result["result"],
            f"modules.{output['module_id']}", manifest["statistical_plan"]["numeric_tolerances"],
            differences,
        )
        expected_output_results.append({
            "output_id": output["id"], "module_id": output["module_id"],
            "status": (
                "WITHIN_DECLARED_TOLERANCE" if matches and used_tolerance
                else "EXACT_MATCH" if matches else "DISCREPANCY"
            ),
            "differences": differences,
        })
    output_statuses = {item["status"] for item in expected_output_results}
    if dry_run:
        overall = "VALIDATED_ONLY" if statuses == {"PINNED_NOT_EXECUTED"} else "VALIDATION_BLOCKED"
    elif "DISCREPANCY" in output_statuses or "FAIL" in statuses:
        overall = "FAILED"
    elif statuses == {"PASS"}:
        qualified = (
            preregistration_valid and planned_execution and complete_selection
            and planned_comparisons_complete
            and bool(output_statuses)
            and output_statuses.issubset({"EXACT_MATCH", "WITHIN_DECLARED_TOLERANCE"})
        )
        exploratory = complete_selection and (not preregistration_valid or not planned_execution)
        overall = "COMPLETE" if qualified else "EXPLORATORY" if exploratory else "INCOMPLETE"
    else:
        overall = "INCOMPLETE"
    reproducible = {
        "schema_version": "1.0",
        "experiment_id": manifest["experiment_id"],
        "manifest_sha256": validated["manifest_sha256"],
        "input_digests": validated["input_hashes"],
        "registration_status": validated["registration_status"],
        "statistical_evaluation": statistical_evaluation,
        "expected_output_results": expected_output_results,
        "overall_status": overall,
        "modules": results,
    }
    return {
        **reproducible,
        "deterministic_result": reproducible,
        "execution_metadata": {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "module_timings": timings,
        },
        "manifest": manifest,
    }


def write_run(output_dir: Path, run_result: dict[str, Any]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence = build_evidence_report(run_result)
    (output_dir / "result.json").write_text(
        json.dumps(run_result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    (output_dir / "evidence.json").write_text(
        json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
    )
    (output_dir / "report.md").write_text(render_markdown(run_result, evidence), encoding="utf-8")
    (output_dir / "dashboard.html").write_text(render_dashboard(run_result, evidence), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--module", action="append", dest="modules")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_manifest(args.manifest, args.modules, args.dry_run)
        write_run(args.output, result)
    except (ManifestError, OSError) as exc:
        args.output.mkdir(parents=True, exist_ok=True)
        error = {"overall_status": "INVALID", "error": str(exc)}
        (args.output / "error.json").write_text(json.dumps(error, indent=2) + "\n", encoding="utf-8")
        print(str(exc), file=sys.stderr)
        return 2
    print(f"{result['overall_status']}: {args.output / 'report.md'}")
    return 0 if result["overall_status"] in {"COMPLETE", "VALIDATED_ONLY"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
