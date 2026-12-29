"""Validate a v1 graph and report only explicitly asserted relationships."""
import argparse
import json
import math
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = json.loads(Path(__file__).with_name("graph.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
TARGETS = {"TRANSLATED_AS": "Translation", "GLOSSED_AS": "Gloss", "MEASURED_AS": "Measurement"}


def validate_graph(graph):
    error = next(VALIDATOR.iter_errors(graph), None)
    if error:
        raise ValueError(f"{error.json_path}: failed {error.validator} constraint")

    types = {}
    for index, node in enumerate(graph["nodes"]):
        if node["id"] in types:
            raise ValueError(f"nodes[{index}]: duplicate id")
        types[node["id"]] = node["type"]

    counts = Counter()
    for index, edge in enumerate(graph["edges"]):
        kind = edge["type"]
        prefix = f"edges[{index}]"
        for key in ("from", "to"):
            if edge[key] not in types:
                raise ValueError(f"{prefix}: unresolved {key}")
        if kind in TARGETS and types[edge["to"]] != TARGETS[kind]:
            raise ValueError(f"{prefix}: expected {TARGETS[kind]} target")
        if "witness" in edge and types.get(edge["witness"]) != "Witness":
            raise ValueError(f"{prefix}: expected Witness reference")
        if kind == "MEASURED_AS":
            for key in ("value", "uncertainty"):
                if isinstance(edge[key], float) and not math.isfinite(edge[key]):
                    raise ValueError(f"{prefix}: nonfinite {key}")
        counts[kind] += 1

    # A citation on RESEMBLES never changes the relationship's meaning.
    return {
        "explicit_edges": dict(sorted(counts.items())),
        "resemblance_hypotheses": counts["RESEMBLES"],
        "documented_transmissions": counts["COPIED_FROM"],
    }


def unique_fields(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON field")
        obj[key] = value
    return obj


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("graph", type=Path)
    args = parser.parse_args()
    try:
        graph = json.loads(args.graph.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
        print(json.dumps(validate_graph(graph), sort_keys=True))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
