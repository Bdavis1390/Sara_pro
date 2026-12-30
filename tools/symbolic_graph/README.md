# Symbolic Information Graph v1

This standalone tool implements the vocabulary in #387 and the validation cases
in #391. It reads a local JSON file. It does not write to the SARA registry.

## Run from the repository root

Use an isolated Python environment. Tested with Python 3.14 and jsonschema 4.26.0.

```sh
python3 -m pip install -r tools/symbolic_graph/requirements.txt
python3 -m unittest tools.symbolic_graph.graph_checks
python3 tools/symbolic_graph/validate.py tools/symbolic_graph/example.json
```

The synthetic example reports one resemblance hypothesis and zero documented
transmissions. Invalid input exits with status 2 and produces no JSON report.
Run the Python validator in addition to the schema check. It checks unique node
IDs, endpoint resolution, witness and target types, and finite measurements.
The CLI also rejects duplicate JSON keys before validation.

## Evidence rules

- Nodes have a unique ID, a type and an optional label. Each directed edge names
  its endpoints with `from` and `to`. IDs are case sensitive.
- Every `RESEMBLES` remains a hypothesis, even with a citation. No traversal,
  similarity score, or citation generates another relationship.
- Add a separate edge such as
  `{"type":"COPIED_FROM","from":"a","to":"b","source":"Synthetic record 1"}`
  to record a transmission assertion. The report counts supplied edges,
  including repeats. These counts do not establish independent corroboration.
- Translation and gloss edges require a nonblank source citation and the ID of
  a Witness node. Their targets must be Translation and Gloss nodes, respectively.
- A measurement points to a Measurement node and carries a nonblank unit,
  a finite numeric value, and a finite nonnegative absolute uncertainty in that unit.
- A citation is text supplied by the author. The tool cannot authenticate sources,
  establish historical truth, verify units, infer semantics, or prove causation.
  Unrecognized fields and unsupported relationship types are rejected.

Claim state is IMPLEMENTED IN SOFTWARE for structural checks. The underlying
resemblance claims remain HYPOTHESIS. No corpus or physical validation is implied.
