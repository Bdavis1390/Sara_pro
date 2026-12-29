# Physical-Ratio Hypothesis Preregistration Registry v1

This dependency-free local validator records candidate ratio hypotheses before
measurement and marks timestamp-ordered post-hoc records exploratory. It does
not select physical constants, measure source material, calculate statistical
significance, or write to the SARA registry.

Run these commands from the repository root with Python 3.9 or later.

```sh
python3 -m unittest tools.hypothesis_preregistry.test_registry
python3 tools/hypothesis_preregistry/validate.py tools/hypothesis_preregistry/example.json
```

The registry schema requires a target feature, candidate equation, quantity
and units, transform/normalization, justified tolerance, planned and tested
alternatives, null-distribution method and sample count, multiple-comparison
method and family size, replication rule, failure criterion, and registration
and first-measurement timestamps. Unknown fields and duplicate JSON keys fail
closed. The tested-alternative list must match its count, and the family
correction size must cover both planned and tested alternatives. Tolerance
inputs are limited to 512 decimal digits and an absolute exponent of 512.

Use the Python validator for cross-field checks and unique IDs. Version 1
allows zero tests while measurement is pending. Once measurements are logged,
tested alternatives absent from the preregistered plan are classified
exploratory. Planned and tested alternatives must be unique. A correction
method of OTHER requires a nonblank other_method and no other method accepts
that field.

The report always sets `claim_state` to `HYPOTHESIS` and
`claim_upgrade_allowed` to `false`. A null measurement timestamp yields
`REGISTERED_PENDING_MEASUREMENT`. A measurement timestamp at or before the
registration timestamp is labeled `EXPLORATORY_POST_HOC`. A later timestamp is
labeled `REGISTERED_BEFORE_MEASUREMENT`. These timestamps are self-reported.
The tool cannot authenticate when either event occurred.
Registration does not establish a physical relationship, replication,
independent sourcing, valid null model, statistical significance, or causal
transmission.

This is a standalone software prototype for issue #400 and parent issues #384
and #393. It does not alter existing claim states or integrate with runtime
claim promotion.
