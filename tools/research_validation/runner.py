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
import uuid
import shutil
import tempfile
import os
from typing import Any

from .adapters.registry import ADAPTERS, AdapterInputError, AdapterUnavailable, decode_dataset, verify_snapshot
from .dashboard import render_dashboard
from .evidence import build_evidence_report
from .manifest import ManifestError, load_manifest
from .report import render_markdown
from .receipts import create_receipt, not_executed_observations, validate_receipts


class ArtifactPublishError(RuntimeError):
    """A persisted run projection failed an invariant before publication."""


def _typed_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_typed_equal(left[key], right[key]) for key in left)
    if isinstance(left, list):
        return len(left) == len(right) and all(_typed_equal(a, b) for a, b in zip(left, right))
    return left == right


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
        observations = {}
        if (
            isinstance(result, dict)
            and set(("result", "observations")).issubset(result)
            and isinstance(result["result"], dict)
            and isinstance(result["observations"], dict)
        ):
            observations = result["observations"]
            result = result["result"]
        canonical = json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False)
        result_queue.put({"status": "PASS", "result_json": canonical, "observations": observations})
    except AdapterUnavailable as exc:
        result_queue.put({"status": "UNAVAILABLE", "error": str(exc)})
    except Exception as exc:  # Adapter boundary: retain the failing module and structured error.
        result_queue.put({"status": "FAIL", "error": f"{type(exc).__name__}: {str(exc)[:500]}"})


def _execute_one(
    run_id: str,
    attempt_id: str,
    module: dict[str, Any],
    payloads: list[Any],
    timeout: float,
    max_output_bytes: int,
) -> dict[str, Any]:
    module_id = module["id"]
    base = {"module_id": module_id, "version": module["version"], "source_ref": module["source_ref"]}
    spec = ADAPTERS.get(module_id)
    if spec is None:
        return {**base, "run_id": run_id, "attempt_id": attempt_id,
                "attempt_state": "NOT_STARTED", "receipt_status": "NOT_DISPATCHED",
                "status": "UNAVAILABLE", "error": "no adapter is registered for this module"}
    if module["version"] != spec.source_ref or module["source_ref"] != spec.source_ref:
        return {**base, "run_id": run_id, "attempt_id": attempt_id,
                "attempt_state": "NOT_STARTED", "receipt_status": "NOT_DISPATCHED",
                "status": "INCOMPATIBLE_VERSION", "error": "module version/source_ref does not match the pinned adapter"}
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue(maxsize=1)
    process = context.Process(target=_worker, args=(result_queue, module_id, module, payloads))
    started = time.monotonic()
    process.start()
    worker_receipt_received = True
    try:
        worker_result = result_queue.get(timeout=max(0.0, timeout - (time.monotonic() - started)))
        process.join(max(0.0, timeout - (time.monotonic() - started)))
    except queue.Empty:
        worker_receipt_received = False
        worker_result = {"status": "FAIL", "error": "worker exited without a result"}
    except KeyboardInterrupt:
        if process.is_alive():
            process.terminate()
            process.join()
        result_queue.close()
        pending = {"run_id": run_id, "attempt_id": attempt_id, "module": module}
        worker_outcome = {"status": "INTERRUPTED", "observations": not_executed_observations(module)}
        receipt = create_receipt(pending, worker_outcome)
        receipt_status, accepted, receipt_error = validate_receipts([receipt], pending, "INTERRUPTED")
        return {**base, "status": "INTERRUPTED", "error": "runner interrupted by operator",
                "_elapsed_seconds": time.monotonic() - started,
                "run_id": run_id, "attempt_id": attempt_id,
                "receipt_status": receipt_status, "receipt": accepted,
                "receipt_error": receipt_error}
    elapsed = time.monotonic() - started
    if process.is_alive():
        process.terminate()
        process.join()
        result_queue.close()
        pending = {"run_id": run_id, "attempt_id": attempt_id, "module": module}
        worker_outcome = {"status": "INTERRUPTED", "observations": not_executed_observations(module)}
        receipt = create_receipt(pending, worker_outcome)
        receipt_status, accepted, receipt_error = validate_receipts([receipt], pending, "INTERRUPTED")
        record = {**base, "status": "INTERRUPTED", "error": "module exceeded its declared runtime limit",
                  "_elapsed_seconds": elapsed, "run_id": run_id, "attempt_id": attempt_id,
                  "receipt_status": receipt_status, "receipt": accepted,
                  "receipt_error": receipt_error}
        return record
    result_queue.close()
    record = {**base, "status": worker_result["status"], "_elapsed_seconds": elapsed}
    record.update(run_id=run_id)
    attempt_id_value = attempt_id
    record.update(attempt_id=attempt_id_value)
    if "error" in worker_result:
        record["error"] = worker_result["error"]
    if "result_json" in worker_result:
        try:
            result_bytes = worker_result["result_json"].encode("utf-8")
            if len(result_bytes) > max_output_bytes:
                record.update(status="FAIL", error="module output exceeds declared byte limit")
            else:
                parsed_result = json.loads(worker_result["result_json"])
                if not isinstance(parsed_result, dict):
                    record.update(status="FAIL", error="adapter returned malformed output instead of a result object")
                else:
                    record["result"] = parsed_result
        except (UnicodeEncodeError, json.JSONDecodeError) as exc:
            record.update(status="FAIL", error=f"invalid adapter output: {type(exc).__name__}")

    pending = {"run_id": run_id, "attempt_id": attempt_id, "module": module}
    if record["status"] == "PASS" and "observations" in worker_result:
        receipt_observations = worker_result["observations"]
    else:
        receipt_observations = not_executed_observations(module)
    if "status" not in worker_result or ("error" in worker_result and "result_json" not in worker_result):
        receipt_observations = not_executed_observations(module)
    if worker_receipt_received:
        receipt = create_receipt(
            pending,
            {"status": record["status"], "observations": receipt_observations},
        )
        receipt_rows = [receipt]
    else:
        receipt_rows = None
    receipt_status, accepted, receipt_error = validate_receipts(
        receipt_rows, pending, record["status"]
    )
    record.update(receipt_status=receipt_status, receipt=accepted, receipt_error=receipt_error)
    return record


def run_manifest(manifest_path: Path, selected_modules: list[str] | None = None, dry_run: bool = False) -> dict[str, Any]:
    validated = load_manifest(manifest_path, verify=True)
    manifest = validated["manifest"]
    run_id = str(uuid.uuid4())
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
            results.append({"run_id": run_id, "attempt_id": None, "module_id": module["id"], "version": module["version"],
                            "source_ref": module["source_ref"], "status": status,
                            "alternative_status": alternative_status})
            timings.append({"module_id": module["id"], "elapsed_seconds": 0.0})
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0 or interrupted:
            status = "NOT_RUN" if interrupted else "INTERRUPTED"
            results.append({"run_id": run_id, "attempt_id": None,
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
            results.append({"run_id": run_id, "attempt_id": None, "module_id": module["id"], "version": module["version"],
                            "source_ref": module["source_ref"], "status": "NOT_DISPATCHED",
                            "attempt_state": "NOT_STARTED",
                            "alternative_status": alternative_status, "error": contract_error})
            timings.append({"module_id": module["id"], "elapsed_seconds": 0.0})
        else:
            attempt_id = str(uuid.uuid4())
            record = _execute_one(
                run_id, attempt_id, module, payloads, remaining,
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
    assessment_reproducible = json.loads(
        json.dumps(reproducible, sort_keys=True, allow_nan=False)
    )
    for module_row in assessment_reproducible["modules"]:
        for field in ("run_id", "attempt_id", "receipt_status", "receipt", "receipt_error"):
            module_row.pop(field, None)
    assessment = assessment_reproducible
    return {
        **reproducible,
        "run_id": run_id,
        "assessment": assessment,
        "deterministic_result": json.loads(json.dumps(assessment, sort_keys=True, allow_nan=False)),
        "execution_metadata": {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "module_timings": timings,
        },
        "manifest": manifest,
    }


def validate_persisted_projections(
    run_directory: Path,
    expected_assessment: dict[str, Any],
    expected_run_id: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    try:
        result = json.loads((run_directory / "result.json").read_text(encoding="utf-8"))
        evidence = json.loads((run_directory / "evidence.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactPublishError(f"persisted projection is missing or malformed: {exc}") from exc

    for name, document in (("result.json", result), ("evidence.json", evidence)):
        if not isinstance(document, dict):
            raise ArtifactPublishError(f"{name} top level must be an object")

    required_result_fields = (
        "run_id",
        "assessment",
        "deterministic_result",
        "overall_status",
        "expected_output_results",
        "modules",
    )
    if any(field not in result for field in required_result_fields):
        raise ArtifactPublishError("result.json lacks one or more required assessment fields")

    required_evidence_fields = (
        "run_id",
        "assessment",
        "execution_status",
        "evidence_status",
        "expected_output_results",
        "module_results",
    )
    if any(field not in evidence for field in required_evidence_fields):
        raise ArtifactPublishError("evidence.json lacks one or more required assessment fields")

    if result["run_id"] != expected_run_id or evidence["run_id"] != expected_run_id:
        raise ArtifactPublishError("persisted projections have mismatched run identities")
    if not _typed_equal(result["assessment"], expected_assessment):
        raise ArtifactPublishError("result.json assessment differs from the parent snapshot")
    if not _typed_equal(result["deterministic_result"], expected_assessment):
        raise ArtifactPublishError("result.deterministic_result differs from the parent snapshot")
    if not _typed_equal(evidence["assessment"], expected_assessment):
        raise ArtifactPublishError("evidence.json assessment differs from the parent snapshot")
    if not (
        result["overall_status"]
        == result["deterministic_result"]["overall_status"]
        == evidence["execution_status"]
    ):
        raise ArtifactPublishError("overall execution status invariant mismatch")
    if not isinstance(result["expected_output_results"], list):
        raise ArtifactPublishError("result.json expected_output_results must be an array")
    if not isinstance(evidence["expected_output_results"], list):
        raise ArtifactPublishError("evidence.json expected_output_results must be an array")
    if not _typed_equal(result["expected_output_results"], evidence["expected_output_results"]):
        raise ArtifactPublishError("persisted expected-output projections disagree")
    assessment_output_rows = result["assessment"].get("expected_output_results")
    if not isinstance(assessment_output_rows, list):
        raise ArtifactPublishError("assessment expected-output projection is missing")
    if not _typed_equal(assessment_output_rows, result["expected_output_results"]):
        raise ArtifactPublishError("result assessment expected-output rows disagree")
    if not _typed_equal(assessment_output_rows, evidence["expected_output_results"]):
        raise ArtifactPublishError("evidence assessment expected-output rows disagree")
    declared_pairs = [
        (row.get("output_id"), row.get("module_id"))
        for row in assessment_output_rows
        if isinstance(row, dict)
    ]
    if len(declared_pairs) != len(assessment_output_rows) or len(set(declared_pairs)) != len(declared_pairs):
        raise ArtifactPublishError("assessment expected-output rows lack exact unique pairing")
    for rows_name, rows in (
        ("result.json", result["expected_output_results"]),
        ("evidence.json", evidence["expected_output_results"]),
    ):
        if len(rows) != len(declared_pairs):
            raise ArtifactPublishError(f"{rows_name} expected-output projection has wrong cardinality")
        projected_pairs = [
            (row.get("output_id"), row.get("module_id"))
            for row in rows
            if isinstance(row, dict)
        ]
        if len(projected_pairs) != len(rows) or set(projected_pairs) != set(declared_pairs):
            raise ArtifactPublishError(f"{rows_name} expected-output projection has wrong pairing")
    if not isinstance(result["modules"], list) or not isinstance(evidence["module_results"], list):
        raise ArtifactPublishError("persisted module projections have invalid cardinality")
    normalized_result_modules = json.loads(json.dumps(result["modules"], sort_keys=True, allow_nan=False))
    for module_row in normalized_result_modules:
        for field in ("run_id", "attempt_id", "receipt_status", "receipt", "receipt_error"):
            module_row.pop(field, None)
    if not _typed_equal(result["assessment"].get("modules"), normalized_result_modules):
        raise ArtifactPublishError("result assessment modules disagree with result module rows")
    assessment_modules = result["assessment"].get("modules")
    if not isinstance(assessment_modules, list):
        raise ArtifactPublishError("assessment module projection is missing")
    if len(evidence["module_results"]) != len(assessment_modules):
        raise ArtifactPublishError("evidence module projection has wrong cardinality")
    assessment_module_ids = [row.get("module_id") for row in assessment_modules if isinstance(row, dict)]
    evidence_module_ids = [row.get("module_id") for row in evidence["module_results"] if isinstance(row, dict)]
    if len(assessment_module_ids) != len(assessment_modules) or evidence_module_ids != assessment_module_ids:
        raise ArtifactPublishError("evidence module projection differs from the frozen assessment")
    if evidence["evidence_status"] not in {"COMPLETE", "INCOMPLETE"}:
        raise ArtifactPublishError("evidence_status is not typed")
    return result, evidence


def write_run(output_dir: Path, run_result: dict[str, Any]) -> None:
    """Publish staged projections; replacement is rollback-based, not crash-atomic.

    The existing-directory path uses two renames (directory to backup, staging to
    destination). A process crash between them can leave the old output only at
    the backup path, so this implementation does not claim crash-atomic replacement.
    """
    output_dir = output_dir.resolve()
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}.staging-", dir=output_dir.parent))
    try:
        evidence = build_evidence_report(run_result)
        snapshot = run_result.get("assessment")
        run_id = run_result.get("run_id")
        if not isinstance(snapshot, dict) or not isinstance(run_id, str) or not run_id:
            raise ArtifactPublishError("run result lacks a frozen assessment or run identity")

        (staging / "result.json").write_text(
            json.dumps(run_result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
        (staging / "evidence.json").write_text(
            json.dumps(evidence, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
        (staging / "report.md").write_text(render_markdown(run_result, evidence), encoding="utf-8")
        (staging / "dashboard.html").write_text(render_dashboard(run_result, evidence), encoding="utf-8")

        validate_persisted_projections(staging, snapshot, run_id)

        if output_dir.exists():
            backup = output_dir.parent / f".{output_dir.name}.backup-{uuid.uuid4()}"
            os.replace(output_dir, backup)
            try:
                os.replace(staging, output_dir)
            except Exception:
                try:
                    os.replace(backup, output_dir)
                except Exception as rollback_exc:
                    raise ArtifactPublishError(
                        f"replacement failed and rollback could not restore the previous output: {rollback_exc}"
                    ) from rollback_exc
                raise
            try:
                shutil.rmtree(backup)
            except Exception as exc:
                raise ArtifactPublishError(f"replacement succeeded but backup cleanup failed: {exc}") from exc
        else:
            os.replace(staging, output_dir)
    except Exception:
        if staging.exists():
            shutil.rmtree(staging)
        raise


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
    except ArtifactPublishError as exc:
        print(str(exc), file=sys.stderr)
        return 2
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
