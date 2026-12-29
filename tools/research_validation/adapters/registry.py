"""Allowlisted adapters for the public research tools and local statistics."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from typing import Any, Callable


class AdapterUnavailable(RuntimeError):
    """A pinned upstream implementation is not present in this checkout."""


class AdapterInputError(ValueError):
    """An adapter received an invalid input contract."""


@dataclass(frozen=True)
class AdapterSpec:
    module_id: str
    source_ref: str
    execute: Callable[[list[Any], dict[str, Any], int | None], Any]


GRAPH_COMMIT = "51b523dffad39df8c55a7d81a5abae50f939c20a"
REGISTRY_COMMIT = "d1c58a52e52a417eb3e6144768c703b825320b14"
ALIGNMENT_COMMIT = "c120d6e34251486a2113db275896159c57ac12dc"
DIAGNOSTICS_COMMIT = "df87041024fe8217c494d69b79cfb018bd7b603e"


# Compare local adapter inputs with the public snapshots listed above.
PINNED_FILES = {
    "decipherment_harness": {
        "harness.py": "a374afcf9bf33964ead401cbb1425362e62ed2b06b61b1a6ec042ab7efa5f167"
    },
    "hypothesis_preregistry": {
        "registry.py": "58154d7dc60f3903b64fe58d3091accba943be6163107d67d78e0efa76560730",
        "registry.schema.json": "05338da9ece55d1779f65bee0b3962554f1d289e4cf47338819aaf5fcc3273d1"
    },
    "semantic_role_alignment": {
        "alignment.py": "94038c8eb535fabc7fa8720be559cb04fdb3443e3f0c9e32ef4d8a1280226487",
        "alignment.schema.json": "88f2c6ee39ad3b49d436365e9f9fe07e1031bcc897cee64739fc9cbf8056b3a3"
    },
    "symbolic_graph": {
        "graph.schema.json": "e065b0386f0f361ea6a9a55fc1f78293cca7c98f742f83e04c370202da3d322d",
        "validate.py": "04773ae50d91ba9bf1256ec8794c0ea28d40cb69e165f7e9f44e4aae56a2e4fb"
    }
}


def verify_snapshot(module_id: str) -> None:
    for name, expected in PINNED_FILES.get(module_id, {}).items():
        source = Path(__file__).resolve().parents[2] / module_id / name
        try:
            actual = hashlib.sha256(source.read_bytes()).hexdigest()
        except OSError as exc:
            raise AdapterUnavailable(f"missing pinned file: {module_id}/{name}") from exc
        if actual != expected:
            raise AdapterUnavailable(f"snapshot mismatch: {module_id}/{name}")


def _one(payloads: list[Any]) -> Any:
    if len(payloads) != 1:
        raise AdapterInputError("this adapter requires exactly one input dataset")
    return payloads[0]


def _graph(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    del parameters, seed
    try:
        from tools.symbolic_graph.validate import validate_graph
    except ModuleNotFoundError as exc:
        raise AdapterUnavailable("pinned symbolic_graph implementation or dependency is unavailable") from exc
    return validate_graph(_one(payloads))


def _registry(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    del parameters, seed
    try:
        from tools.hypothesis_preregistry.registry import validate_registry
    except ModuleNotFoundError as exc:
        raise AdapterUnavailable("pinned hypothesis_preregistry implementation is unavailable") from exc
    return validate_registry(_one(payloads))


def _alignment(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    del parameters, seed
    try:
        from tools.semantic_role_alignment.alignment import validate_alignment
    except ModuleNotFoundError as exc:
        raise AdapterUnavailable("pinned semantic_role_alignment implementation is unavailable") from exc
    return validate_alignment(_one(payloads))


def _diagnostics(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    del seed
    try:
        from tools.decipherment_harness.harness import analyze_tokens
    except ModuleNotFoundError as exc:
        raise AdapterUnavailable("pinned decipherment_harness implementation is unavailable") from exc
    corpus = _one(payloads)
    if not isinstance(corpus, dict) or set(corpus) - {"tokens"} or not isinstance(corpus.get("tokens"), list):
        raise AdapterInputError("corpus diagnostics input must be an object containing only tokens")
    return analyze_tokens(corpus["tokens"], **parameters)


def _descriptive(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    del seed
    from ..statistics import describe

    values = _one(payloads)
    if parameters or not isinstance(values, dict) or set(values) != {"values"} or not isinstance(values["values"], list):
        raise AdapterInputError("builtin.descriptive requires one JSON object containing only a values array")
    return describe(values["values"])


def _permutation(payloads: list[Any], parameters: dict[str, Any], seed: int | None) -> Any:
    from ..statistics import permutation_test_mean_difference

    expected = {"comparison_id", "alternative", "permutations"}
    payload = _one(payloads)
    if (
        set(parameters) != expected
        or not isinstance(parameters["comparison_id"], str)
        or not parameters["comparison_id"].strip()
        or not isinstance(payload, dict)
        or set(payload) != {"group_a", "group_b"}
        or not isinstance(payload["group_a"], list)
        or not isinstance(payload["group_b"], list)
        or seed is None
    ):
        raise AdapterInputError("builtin.permutation_test has an invalid input contract")
    return {
        "comparison_id": parameters["comparison_id"],
        **permutation_test_mean_difference(
            payload["group_a"], payload["group_b"], parameters["permutations"], seed,
            parameters["alternative"],
        ),
    }


ADAPTERS = {
    "symbolic_graph": AdapterSpec("symbolic_graph", GRAPH_COMMIT, _graph),
    "hypothesis_preregistry": AdapterSpec("hypothesis_preregistry", REGISTRY_COMMIT, _registry),
    "semantic_role_alignment": AdapterSpec("semantic_role_alignment", ALIGNMENT_COMMIT, _alignment),
    "decipherment_harness": AdapterSpec("decipherment_harness", DIAGNOSTICS_COMMIT, _diagnostics),
    "builtin.descriptive": AdapterSpec("builtin.descriptive", "1.0.0", _descriptive),
    "builtin.permutation_test": AdapterSpec("builtin.permutation_test", "1.0.0", _permutation),
}


def decode_dataset(path_bytes: bytes) -> Any:
    def unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result = {}
        for key, value in pairs:
            if key in result:
                raise AdapterInputError(f"duplicate input JSON key: {key}")
            result[key] = value
        return result

    try:
        return json.loads(path_bytes.decode("utf-8"), object_pairs_hook=unique, parse_constant=_bad_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterInputError("dataset file must contain valid UTF-8 JSON") from exc


def _bad_constant(value: str) -> None:
    raise AdapterInputError(f"non-finite dataset number is not allowed: {value}")
