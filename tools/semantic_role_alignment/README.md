# Semantic-Role Translation Alignment v1

This dependency-free annotation validator compares supplied alignments between
a reconstructed and a published translation without calculating word-match
accuracy. It records token and phrase alignments, semantic roles, supplied,
omitted, ambiguous, and added concepts, ambiguity classes, source classes,
citations/references, and manuscript-variant dependencies.

Run from the repository root:

```sh
python3 -m unittest tools.semantic_role_alignment.test_alignment
python3 tools/semantic_role_alignment/validate.py tools/semantic_role_alignment/example.json
```

Each source semantic concept must have exactly one role annotation per
translation. Role labels are AGENT, ACTION, PATIENT, LOCATION, INSTRUMENT,
MANNER, and TEMPORAL_RELATION. `PARAPHRASTIC`, `SPLIT`, and `MERGED` alignments
are represented explicitly, so lexical form differences are not treated as
semantic failure. Unknown IDs, duplicate keys, inconsistent omission/addition
shapes, and unresolved variant references are rejected. Cross-reference
validation requires running the Python validator in addition to checking the
JSON Schema.

The output reports annotation counts and a per-concept comparison only. It
sets `lexical_accuracy_score` to null and does not infer role meaning, decide
translation correctness, or establish historical transmission. References,
source classes, and manuscript-variant dependencies are annotator supplied and
are not authenticated. The included example is synthetic and contains no
historical or published translation text.

Claim state: IMPLEMENTED IN SOFTWARE for structural annotation checks.
Translation interpretations remain HYPOTHESIS unless supported by independent
documentary and linguistic evidence.
