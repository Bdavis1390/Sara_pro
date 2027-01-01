"""Parent-owned validation for bounded worker execution receipts."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Iterable


RECEIPT_SCHEMA_VERSION = "1.0"


def declared_settings(module: dict[str, Any]) -> dict[str, Any]:
    return {
        "parameters": deepcopy(module.get("parameters", {})),
        "random_seed": module.get("random_seed"),
    }


def not_executed_observations(module: dict[str, Any]) -> dict[str, Any]:
    observations: dict[str, Any] = {}
    if module.get("parameters"):
        for name in module["parameters"]:
            observations[name] = {
                "status": "NOT_EXECUTED",
                "effective_value": None,
            }
    if module.get("random_seed") is not None:
        observations["seed"] = {
            "status": "NOT_EXECUTED",
            "effective_value": None,
        }
    return observations


def create_receipt(
    pending_dispatch: dict[str, Any],
    worker_outcome: dict[str, Any],
) -> dict[str, Any]:
    """Construct a parent-owned receipt; workers supply only observations."""
    module = pending_dispatch["module"]
    observations = deepcopy(worker_outcome.get("observations", {}))
    return {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "run_id": pending_dispatch["run_id"],
        "attempt_id": pending_dispatch["attempt_id"],
        "module_id": module["id"],
        "version": module["version"],
        "source_ref": module["source_ref"],
        "declared_settings": declared_settings(module),
        "setting_observations": observations,
        "worker_outcome": worker_outcome["status"],
    }


def validate_receipts(
    receipts: Iterable[dict[str, Any]] | None,
    pending_dispatch: dict[str, Any],
    actual_status: str,
) -> tuple[str, dict[str, Any] | None, str | None]:
    """Reject missing, duplicate, malformed, stale, foreign, or conflicting receipts."""
    rows = list(receipts or [])
    if not rows:
        return "MISSING_RECEIPT", None, "no worker receipt was returned"
    if len(rows) != 1:
        return "DUPLICATE_RECEIPT", None, "more than one worker receipt was returned"

    receipt = rows[0]
    if not isinstance(receipt, dict):
        return "MALFORMED_RECEIPT", None, "receipt is not an object"
    if receipt.get("schema_version") != RECEIPT_SCHEMA_VERSION:
        return "MALFORMED_RECEIPT", None, "unsupported receipt schema version"

    module = pending_dispatch["module"]
    exact_bindings = (
        ("run_id", pending_dispatch["run_id"]),
        ("attempt_id", pending_dispatch["attempt_id"]),
        ("module_id", module["id"]),
        ("version", module["version"]),
        ("source_ref", module["source_ref"]),
        ("declared_settings", declared_settings(module)),
    )
    mismatched = [field for field, expected in exact_bindings if receipt.get(field) != expected]
    if mismatched:
        if "attempt_id" in mismatched:
            return "STALE_OR_FOREIGN_RECEIPT", None, "receipt attempt identity does not match the pending dispatch"
        if "run_id" in mismatched:
            return "FOREIGN_RECEIPT", None, "receipt run identity does not match the pending dispatch"
        if "module_id" in mismatched:
            return "FOREIGN_RECEIPT", None, "receipt module identity does not match the pending dispatch"
        return "MISBOUND_RECEIPT", None, "receipt version, source, or declared settings do not match the pending dispatch"

    observations = receipt.get("setting_observations")
    if not isinstance(observations, dict):
        return "MALFORMED_RECEIPT", None, "setting_observations must be an object"
    for name, observation in observations.items():
        if not isinstance(name, str) or not isinstance(observation, dict):
            return "MALFORMED_RECEIPT", None, "malformed setting observation"
        if observation.get("status") not in {
            "APPLIED",
            "UNKNOWN",
            "NOT_DECLARED",
            "NOT_EXECUTED",
            "UNUSED",
            "DESCRIPTIVE",
        }:
            return "MALFORMED_RECEIPT", None, "unsupported setting observation status"
        if "effective_value" not in observation:
            return "MALFORMED_RECEIPT", None, "setting observation lacks effective_value"

    if receipt.get("worker_outcome") != actual_status:
        return "OUTCOME_CONFLICT", None, "receipt outcome conflicts with the worker execution outcome"
    return "VERIFIED_CONSUMPTION", receipt, None
