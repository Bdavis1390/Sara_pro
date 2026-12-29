"""Local validation for physical-ratio hypothesis preregistration records.

Validation checks record structure and declared ordering only. It cannot
authenticate timestamps, sources, measurements, or scientific conclusions.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
from typing import Any


SCHEMA_PATH = Path(__file__).with_name("registry.schema.json")
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
HYPOTHESIS = SCHEMA["$defs"]["hypothesis"]
FIELDS = HYPOTHESIS["properties"]
TIMESTAMP_PATTERN = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2})"
    r"(\.[0-9]+)?(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)
TOLERANCE_PATTERN = re.compile(FIELDS["tolerance"]["properties"]["value"]["pattern"])
HYPOTHESIS_ID_PATTERN = re.compile(FIELDS["hypothesis_id"]["pattern"])
CORRECTION_METHODS = FIELDS["multiple_comparison_correction"]["properties"]["method"]["enum"]
MAX_TOLERANCE_DIGITS = 512
MAX_TOLERANCE_EXPONENT = 512


class RegistryError(ValueError):
    """Invalid or incomplete preregistration record."""


def unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise RegistryError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def _object(value: Any, schema: dict) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise RegistryError("expected an object")
    missing = set(schema["required"]) - value.keys()
    extra = value.keys() - schema["properties"].keys()
    if missing:
        raise RegistryError(f"missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise RegistryError(f"unsupported fields: {', '.join(sorted(map(str, extra)))}")
    return value


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{field} must be a nonblank string")
    return value


def _positive_integer(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise RegistryError(f"{field} must be a positive integer")
    return value


def _timestamp(value: Any, field: str) -> tuple[datetime, Decimal]:
    match = TIMESTAMP_PATTERN.fullmatch(_text(value, field))
    if not match:
        raise RegistryError(f"{field} must include a date, time and explicit timezone")
    seconds, fraction, zone = match.groups()
    try:
        instant = datetime.fromisoformat(seconds + zone.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RegistryError(f"{field} must be a valid ISO 8601 timestamp") from exc
    # datetime truncates fractions beyond microseconds. Retain them for ordering.
    return instant, Decimal(fraction or "0")


def _validate_hypothesis(item: Any) -> str:
    hypothesis = _object(item, HYPOTHESIS)
    hypothesis_id = _text(hypothesis["hypothesis_id"], "hypothesis_id")
    if not HYPOTHESIS_ID_PATTERN.fullmatch(hypothesis_id):
        raise RegistryError("hypothesis_id has an invalid format")

    for field in ("target_feature", "candidate_equation", "physical_quantity", "units",
                  "transform_normalization", "failure_criterion"):
        _text(hypothesis[field], field)

    tolerance = _object(hypothesis["tolerance"], FIELDS["tolerance"])
    tolerance_value = _text(tolerance["value"], "tolerance.value")
    if not TOLERANCE_PATTERN.fullmatch(tolerance_value):
        raise RegistryError("tolerance.value must be a non-negative decimal string")
    try:
        tolerance_decimal = Decimal(tolerance_value)
        if not tolerance_decimal.is_finite():
            raise RegistryError("tolerance.value must be finite")
    except InvalidOperation as exc:
        raise RegistryError("tolerance.value must be a valid decimal") from exc
    if (
        len(tolerance_decimal.as_tuple().digits) > MAX_TOLERANCE_DIGITS
        or abs(tolerance_decimal.as_tuple().exponent) > MAX_TOLERANCE_EXPONENT
        or abs(tolerance_decimal.adjusted()) > MAX_TOLERANCE_EXPONENT
    ):
        raise RegistryError("tolerance.value exceeds supported decimal limits")
    _text(tolerance["units"], "tolerance.units")
    _text(tolerance["justification"], "tolerance.justification")

    alternatives = hypothesis["planned_alternatives"]
    if not isinstance(alternatives, list) or not alternatives:
        raise RegistryError("planned_alternatives must be a non-empty list")
    for alternative in alternatives:
        _text(alternative, "planned alternative")
    if len({alternative.casefold().strip() for alternative in alternatives}) != len(alternatives):
        raise RegistryError("planned alternatives must be unique")
    tested_alternatives = hypothesis["tested_alternatives"]
    if not isinstance(tested_alternatives, list):
        raise RegistryError("tested_alternatives must be an array")
    for alternative in tested_alternatives:
        _text(alternative, "tested alternative")
    normalized_planned = {alternative.casefold().strip() for alternative in alternatives}
    normalized_tested = [alternative.casefold().strip() for alternative in tested_alternatives]
    if len(set(normalized_tested)) != len(normalized_tested):
        raise RegistryError("tested alternatives must be unique")
    tested_count = hypothesis["number_of_alternatives_tested"]
    if (
        isinstance(tested_count, bool)
        or not isinstance(tested_count, int)
        or tested_count < 0
    ):
        raise RegistryError("number_of_alternatives_tested must be a non-negative integer")
    if tested_count != len(tested_alternatives):
        raise RegistryError("tested alternative count must match tested_alternatives")

    null_distribution = _object(hypothesis["null_distribution"], FIELDS["null_distribution"])
    for field in ("method", "description"):
        _text(null_distribution[field], f"null_distribution.{field}")
    _positive_integer(null_distribution["sample_count"], "null_distribution.sample_count")

    correction = _object(
        hypothesis["multiple_comparison_correction"], FIELDS["multiple_comparison_correction"]
    )
    method = correction["method"]
    if not isinstance(method, str) or method not in CORRECTION_METHODS:
        raise RegistryError("unsupported multiple-comparison correction method")
    family_size = _positive_integer(correction["family_size"], "correction.family_size")
    if family_size < max(tested_count, len(alternatives)):
        raise RegistryError("correction family_size cannot be below planned or tested alternatives")
    if method == "OTHER":
        _text(correction.get("other_method"), "correction.other_method")
    elif "other_method" in correction:
        raise RegistryError("other_method is only allowed for OTHER correction")

    replication = _object(hypothesis["replication_rule"], FIELDS["replication_rule"])
    _positive_integer(
        replication["minimum_independent_replicates"],
        "replication_rule.minimum_independent_replicates",
    )
    _text(replication["independence_unit"], "replication_rule.independence_unit")
    _text(replication["pass_rule"], "replication_rule.pass_rule")

    registered_at = _timestamp(hypothesis["registered_at"], "registered_at")
    first_measurement = hypothesis["first_measurement_at"]
    if first_measurement is None:
        if tested_count:
            raise RegistryError("tested alternatives require a first_measurement_at timestamp")
        return "REGISTERED_PENDING_MEASUREMENT"
    measured_at = _timestamp(first_measurement, "first_measurement_at")
    if measured_at <= registered_at or not set(normalized_tested).issubset(normalized_planned):
        return "EXPLORATORY_POST_HOC"
    return "REGISTERED_BEFORE_MEASUREMENT"


def validate_registry(data: Any) -> dict[str, Any]:
    registry = _object(data, SCHEMA)
    if registry["schema_version"] != SCHEMA["properties"]["schema_version"]["const"]:
        raise RegistryError("unsupported schema_version")
    hypotheses = registry["hypotheses"]
    if not isinstance(hypotheses, list):
        raise RegistryError("hypotheses must be an array")
    seen: set[str] = set()
    statuses: list[dict[str, Any]] = []
    for hypothesis in hypotheses:
        status = _validate_hypothesis(hypothesis)
        hypothesis_id = hypothesis["hypothesis_id"]
        if hypothesis_id in seen:
            raise RegistryError("hypothesis_id values must be unique")
        seen.add(hypothesis_id)
        statuses.append({
            "hypothesis_id": hypothesis_id,
            "registration_status": status,
            "claim_state": "HYPOTHESIS",
            "claim_upgrade_allowed": False,
        })
    return {"hypothesis_count": len(hypotheses), "records": statuses}


def load_registry(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    except RegistryError:
        raise
    except (OSError, ValueError, RecursionError) as exc:
        raise RegistryError("unable to read valid registry JSON") from exc
    return validate_registry(data)
