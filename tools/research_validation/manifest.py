"""Strict manifest loading and path-confined input integrity verification."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any


SCHEMA_VERSION = "1.0"
MAX_MANIFEST_BYTES = 1_000_000
CLAIM_STATES = {
    "PROVEN INTERNALLY", "IMPLEMENTED IN SOFTWARE", "SUPPORTED BY LITERATURE",
    "SIMULATED ONLY", "HYPOTHESIS", "SPECULATIVE EXTENSION",
    "REQUIRES LAB VALIDATION", "REQUIRES PARTNER VALIDATION",
    "REQUIRES LEGAL REVIEW", "NOT CURRENTLY CLAIMED",
}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
ROOT_FIELDS = {
    "schema_version", "project_id", "experiment_id", "hypothesis_id",
    "registration", "datasets", "analysis_modules", "planned_alternatives",
    "statistical_plan", "replication", "expected_outputs", "failure_criteria",
    "execution_environment", "disclosure_classification", "claim_state_ceiling",
    "execution_limits",
}


class ManifestError(ValueError):
    """Manifest is invalid, incomplete, or refers to untrusted input."""


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ManifestError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ManifestError(f"non-finite JSON number is not allowed: {value}")


def _object(value: Any, fields: set[str], where: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError(f"{where} must be an object")
    missing = fields - value.keys()
    unknown = value.keys() - fields
    if missing:
        raise ManifestError(f"{where} missing fields: {', '.join(sorted(missing))}")
    if unknown:
        raise ManifestError(f"{where} has unknown fields: {', '.join(sorted(map(str, unknown)))}")
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ManifestError(f"{where} must be a non-empty string")
    return value


def _identifier(value: Any, where: str) -> str:
    text = _text(value, where)
    if not ID_RE.fullmatch(text):
        raise ManifestError(f"{where} is not a valid identifier")
    return text


def _integer(value: Any, where: str, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ManifestError(f"{where} must be an integer >= {minimum}")
    if maximum is not None and value > maximum:
        raise ManifestError(f"{where} must be <= {maximum}")
    return value


def _finite_number(value: Any, where: str, minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ManifestError(f"{where} must be a finite number")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise ManifestError(f"{where} must be a finite number") from exc
    if not math.isfinite(number) or (minimum is not None and number < minimum):
        raise ManifestError(f"{where} must be finite and >= {minimum}")
    return number


def _finite_tree(value: Any, where: str = "manifest") -> None:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return
    if isinstance(value, (int, float)):
        _finite_number(value, where)
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _finite_tree(item, f"{where}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ManifestError(f"{where} contains a non-string key")
            _finite_tree(item, f"{where}.{key}")
    else:
        raise ManifestError(f"{where} contains an unsupported value")


def _timestamp(value: Any, where: str) -> datetime:
    text = _text(value, where)
    try:
        instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ManifestError(f"{where} must be a valid ISO 8601 timestamp") from exc
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ManifestError(f"{where} must include an explicit timezone")
    return instant.astimezone(timezone.utc)


def _unique_records(items: Any, where: str, id_key: str = "id") -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ManifestError(f"{where} must be an array")
    seen: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ManifestError(f"{where}[{index}] must be an object")
        identifier = _identifier(item.get(id_key), f"{where}[{index}].{id_key}")
        if identifier in seen:
            raise ManifestError(f"{where} contains duplicate identifier {identifier}")
        seen.add(identifier)
    return items


def validate_manifest(data: Any) -> dict[str, Any]:
    _finite_tree(data)
    manifest = _object(data, ROOT_FIELDS, "manifest")
    if manifest["schema_version"] != SCHEMA_VERSION:
        raise ManifestError(f"unsupported schema_version: {manifest['schema_version']!r}")
    for field in ("project_id", "experiment_id", "hypothesis_id"):
        _identifier(manifest[field], field)
    if manifest["disclosure_classification"] != "PUBLIC_SYNTHETIC":
        raise ManifestError("only PUBLIC_SYNTHETIC manifests are accepted by this public runner")
    if _text(manifest["claim_state_ceiling"], "claim_state_ceiling") not in CLAIM_STATES:
        raise ManifestError("claim_state_ceiling is not in the repository claim-state vocabulary")

    registration = _object(
        manifest["registration"], {"reference", "registered_at", "first_measurement_at"}, "registration"
    )
    _text(registration["reference"], "registration.reference")
    registered_at = _timestamp(registration["registered_at"], "registration.registered_at")
    first_measurement = registration["first_measurement_at"]
    if first_measurement is not None:
        _timestamp(first_measurement, "registration.first_measurement_at")

    datasets = _unique_records(manifest["datasets"], "datasets")
    if len(datasets) > 128:
        raise ManifestError("datasets exceeds maximum of 128")
    for index, dataset in enumerate(datasets):
        _object(
            dataset,
            {"id", "provenance", "files", "source_references", "witness_references"},
            f"datasets[{index}]",
        )
        provenance = _object(dataset["provenance"], {"status", "reference"}, f"datasets[{index}].provenance")
        if _text(provenance["status"], "provenance.status") not in {"KNOWN", "UNKNOWN", "FAILED", "NOT_APPLICABLE"}:
            raise ManifestError(f"datasets[{index}].provenance.status is invalid")
        if provenance["reference"] is not None and not isinstance(provenance["reference"], str):
            raise ManifestError(f"datasets[{index}].provenance.reference must be string or null")
        if provenance["status"] == "KNOWN" and not (provenance["reference"] or "").strip():
            raise ManifestError(f"datasets[{index}] with KNOWN provenance needs a reference")
        files = dataset["files"]
        if not isinstance(files, list):
            raise ManifestError(f"datasets[{index}].files must be an array")
        seen_paths: set[str] = set()
        for file_index, file_record in enumerate(files):
            file_record = _object(file_record, {"path", "sha256"}, f"datasets[{index}].files[{file_index}]")
            path = _text(file_record["path"], "file.path")
            if path in seen_paths:
                raise ManifestError(f"dataset {dataset['id']} contains duplicate file path {path}")
            seen_paths.add(path)
            digest = file_record["sha256"]
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ManifestError(f"file {path} has invalid SHA-256")
        sources = dataset["source_references"]
        if not isinstance(sources, list) or any(not isinstance(item, str) or not item.strip() for item in sources):
            raise ManifestError(f"datasets[{index}].source_references must contain non-empty strings")
        witnesses = dataset["witness_references"]
        if not isinstance(witnesses, list) or any(not isinstance(item, str) or not item.strip() for item in witnesses):
            raise ManifestError(f"datasets[{index}].witness_references must contain non-empty strings")

    modules = _unique_records(manifest["analysis_modules"], "analysis_modules")
    if not 1 <= len(modules) <= 64:
        raise ManifestError("analysis_modules must contain between 1 and 64 entries")
    dataset_ids = {dataset["id"] for dataset in datasets}
    for index, module in enumerate(modules):
        fields = {"id", "version", "source_ref", "input_dataset_ids", "parameters", "random_seed", "alternative_id"}
        _object(module, fields, f"analysis_modules[{index}]")
        for key in ("version", "source_ref"):
            _text(module[key], f"analysis_modules[{index}].{key}")
        refs = module["input_dataset_ids"]
        if not isinstance(refs, list):
            raise ManifestError(f"analysis_modules[{index}].input_dataset_ids must be an array")
        if len(refs) != 1:
            raise ManifestError(f"analysis_modules[{index}].input_dataset_ids must contain exactly one dataset")
        for ref in refs:
            _identifier(ref, f"analysis_modules[{index}].input_dataset_ids item")
        if len(set(refs)) != len(refs):
            raise ManifestError(f"analysis_modules[{index}].input_dataset_ids must be unique")
        if not set(refs).issubset(dataset_ids):
            raise ManifestError(f"analysis_modules[{index}] references a missing dataset")
        if not isinstance(module["parameters"], dict):
            raise ManifestError(f"analysis_modules[{index}].parameters must be an object")
        seed = module["random_seed"]
        if seed is not None:
            _integer(seed, f"analysis_modules[{index}].random_seed", -(2**63), 2**63 - 1)
        if module["alternative_id"] is not None:
            _identifier(module["alternative_id"], f"analysis_modules[{index}].alternative_id")

    alternatives = _unique_records(manifest["planned_alternatives"], "planned_alternatives")
    for index, alternative in enumerate(alternatives):
        _object(alternative, {"id", "description"}, f"planned_alternatives[{index}]")
        _text(alternative["description"], f"planned_alternatives[{index}].description")

    stats = _object(
        manifest["statistical_plan"],
        {"comparisons_planned", "tests", "numeric_tolerances"},
        "statistical_plan",
    )
    _integer(stats["comparisons_planned"], "comparisons_planned", 0)
    if not isinstance(stats["tests"], list):
        raise ManifestError("statistical_plan.tests must be an array")
    for test_id in stats["tests"]:
        _identifier(test_id, "statistical_plan.tests item")
    if len(set(stats["tests"])) != len(stats["tests"]):
        raise ManifestError("statistical_plan.tests must be unique")
    if stats["comparisons_planned"] != len(stats["tests"]):
        raise ManifestError("comparisons_planned must match the planned tests list")
    tolerances = stats["numeric_tolerances"]
    if not isinstance(tolerances, dict):
        raise ManifestError("statistical_plan.numeric_tolerances must be an object")
    for name, tolerance in tolerances.items():
        _text(name, "numeric tolerance name")
        _finite_number(tolerance, f"numeric tolerance {name}", minimum=0)

    replication = _object(
        manifest["replication"], {"minimum_independent_replicates", "independence_unit"}, "replication"
    )
    _integer(replication["minimum_independent_replicates"], "minimum_independent_replicates", 1)
    _text(replication["independence_unit"], "replication.independence_unit")

    outputs = _unique_records(manifest["expected_outputs"], "expected_outputs")
    if not 1 <= len(outputs) <= 512:
        raise ManifestError("expected_outputs must contain 1 to 512 entries")
    for index, output in enumerate(outputs):
        _object(output, {"id", "module_id", "description", "expected"}, f"expected_outputs[{index}]")
        _identifier(output["module_id"], f"expected_outputs[{index}].module_id")
        if output["module_id"] not in {module["id"] for module in modules}:
            raise ManifestError(f"expected_outputs[{index}] references a missing module")
        _text(output["description"], f"expected_outputs[{index}].description")
        if not isinstance(output["expected"], dict) or not output["expected"]:
            raise ManifestError(f"expected_outputs[{index}].expected must be a nonempty object")
    criteria = manifest["failure_criteria"]
    if not isinstance(criteria, list) or not criteria or any(not isinstance(x, str) or not x.strip() for x in criteria):
        raise ManifestError("failure_criteria must contain non-empty strings")

    environment = _object(manifest["execution_environment"], {"python", "platform"}, "execution_environment")
    _text(environment["python"], "execution_environment.python")
    _text(environment["platform"], "execution_environment.platform")
    limits = _object(
        manifest["execution_limits"],
        {"timeout_seconds", "max_input_bytes", "max_output_bytes"},
        "execution_limits",
    )
    _finite_number(limits["timeout_seconds"], "execution_limits.timeout_seconds", minimum=0)
    if not 0 < limits["timeout_seconds"] <= 300:
        raise ManifestError("execution timeout must be positive and at most 300 seconds")
    _integer(limits["max_input_bytes"], "execution_limits.max_input_bytes", 1, 10_000_000)

    _integer(limits["max_output_bytes"], "execution_limits.max_output_bytes", 1, 10_000_000)
    state = "REGISTERED_BEFORE_MEASUREMENT"
    if first_measurement is None:
        state = "REGISTRATION_STATUS_UNKNOWN"
    elif _timestamp(first_measurement, "registration.first_measurement_at") <= registered_at:
        state = "EXPLORATORY_POST_HOC"
    return {"manifest": manifest, "registration_status": state}


def verify_inputs(manifest: dict[str, Any], base_dir: Path) -> dict[str, str]:
    root = base_dir.resolve(strict=True)
    max_bytes = manifest["execution_limits"]["max_input_bytes"]
    hashes: dict[str, str] = {}
    total = 0
    for dataset in manifest["datasets"]:
        for record in dataset["files"]:
            relative = Path(record["path"])
            if relative.is_absolute():
                raise ManifestError("input paths must be relative to the manifest directory")
            path = (root / relative).resolve(strict=True)
            if not path.is_relative_to(root) or not path.is_file():
                raise ManifestError(f"input path escapes manifest directory or is not a file: {record['path']}")
            size = path.stat().st_size
            total += size
            if total > max_bytes:
                raise ManifestError("input files exceed execution_limits.max_input_bytes")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != record["sha256"]:
                raise ManifestError(f"input integrity check failed for {record['path']}")
            hashes[record["path"]] = digest
    return hashes


def load_manifest(path: Path, verify: bool = True) -> dict[str, Any]:
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise ManifestError(f"manifest exceeds {MAX_MANIFEST_BYTES}-byte limit")
        raw = path.read_bytes()
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_fields,
            parse_constant=_reject_constant,
        )
    except ManifestError:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise ManifestError("unable to load valid manifest JSON") from exc
    validated = validate_manifest(data)
    validated["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    if verify:
        validated["input_hashes"] = verify_inputs(validated["manifest"], path.parent)
    return validated
