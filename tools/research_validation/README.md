# Research Validation Pipeline v1

**Claim state:** IMPLEMENTED IN SOFTWARE for manifest validation, bounded
execution, statistical helpers, and evidence formatting. This pipeline does not
establish a scientific claim or independent reproduction.

## Gap analysis and integration status

Recovery was reviewed against `234ef0c7fb4b11ffe3c79095d888afada61118c8`. It has
domain-specific research code and a canonical claims/evidence policy, but no
unified, versioned manifest, allowlisted research runner, normalized evidence
report, independent-result comparator, or public-only reproduction bundle.
No `AGENTS.md` exists; CONTRIBUTING and the claims/evidence and evidence-custody
policies were reviewed. No equivalent open pipeline issue or PR was found by
title search.

PR #567 is merged in the verified main snapshot; #568–#570 remain open. This implementation pins
their exact source commits and defines fixed adapters, but intentionally does
not vendor their implementations or claim integration while they are absent
from `main`. Until each source PR is merged or its exact module snapshot is
otherwise made available in the checkout, its adapter result is `UNAVAILABLE`.
The local `builtin.descriptive` adapter is executable now and exists to prove
the manifest, integrity, runner, and output contracts end to end. A second built-in adapter executes seeded permutation tests.

| Pinned adapter | Required PR | Source commit | Current-main status |
|---|---:|---|---|
| `symbolic_graph` | #567 | `51b523dffad39df8c55a7d81a5abae50f939c20a` | merged; exact blobs verified |
| `hypothesis_preregistry` | #568 | `5a497e14f94614fddc450792307ffa3ae7a4a257` | open; exact snapshot pending integration |
| `semantic_role_alignment` | #569 | `8be3025ae101807d4b20d75dcfe985e99db4badb` | open; exact snapshot pending integration |
| `decipherment_harness` | #570 | `4ee473d5bbdd36c0a65dd4f2d45d99255ebe76ec` | open; exact snapshot pending integration |

The adapter registry is static; manifests cannot name Python modules, shell
commands, entry points, or arbitrary plugins. A pinned dependency missing from
the current checkout or with a different commit reference is reported, never
simulated.

Each adapter module must reference exactly one dataset. The JSON Schema and
Python validator enforce this before dispatch. Adapter capability metadata
distinguishes declared parameters and seeds from effective values: settings
not consumed by an adapter are recorded as unused rather than represented as
applied. A JSON `null` adapter result is a failed result, not a successful
empty value. Evidence reports distinguish execution status from evidence
completeness; unknown or failed provenance remains visible and does not raise
the claim ceiling above `HYPOTHESIS`.

## Run

The built-in examples run offline with Python 3.12+ and the standard library. The optional graph adapter also uses jsonschema.

```sh
python3 -m tools.research_validation.runner \
  --manifest tools/research_validation/examples/manifest.json \
  --output /tmp/rvp-reference

python3 -m tools.research_validation.runner \
  --manifest tools/research_validation/examples/manifest.json \
  --output /tmp/rvp-dry-run \
  --dry-run

python3 -m tools.research_validation.compare_results \
  --reference /tmp/rvp-reference/result.json \
  --candidate /tmp/rvp-reference/result.json
```

The synthetic manifest fixture is `examples/manifest.json` with its
`synthetic_values.json` input. Its expected descriptive output is `n=5`,
mean `3`, sample variance `2.5`, minimum `1`, and maximum `5`.
Keep external evaluation materials in a separate local package. A completed execution does not establish independent reproduction.

The runner writes `result.json`, `evidence.json`, and `report.md`. Deterministic
outputs, SHA-256 inputs, and statuses are separated from timestamps, local
platform, and timing metadata. Runtime is process-bounded;
manifest, total input, and serialized output sizes are capped. Input paths are
relative to the manifest and resolved inside its directory. Each input digest
is checked both during preflight and immediately before decoding.
`--dry-run` validates the manifest and inputs and confirms adapter registry pins
without executing modules; `PINNED_NOT_EXECUTED` is not an availability result.

## Statistical behavior

`statistics.py` implements descriptive summaries (sample variance for `n>1`),
empirical Monte Carlo p-values with the `(extreme+1)/(resamples+1)` correction
and inclusive ties, one-sided and zero-centered two-sided alternatives,
pooled Cohen's d for independent groups, seeded label-permutation comparisons
(exchangeability under the null), seeded percentile bootstrap intervals for an
iid mean, Bonferroni and Benjamini-Hochberg adjusted p-values, and sensitivity
ranges. Empty/singleton/constant data are explicit; invalid values, nonfinite
values, impossible sample counts, zero pooled variance, and overflow are
rejected. These helpers do not imply causation or decipherment.

## Reproduction versus confirmation

The comparator requires equal input digests and exact module version/source
pins. It applies only path-specific absolute tolerances present identically in
both predeclared manifests; it never widens a tolerance. It reports numerical
agreement separately from environment differences and always emits
`scientific_confirmation: false`. Incomplete, exploratory, unavailable, or
failed runs cannot qualify as successful reproduction.

All generated claims remain `HYPOTHESIS`, no automated claim promotion is
permitted, and human review is mandatory. Registration time ordering is
self-declared, not authenticated. The external protocol does not contact or
identify a tester.

## Verification

Run from the repository root using Python 3.12 or later.

```sh
python3 -m unittest discover -s tools/research_validation/tests
python3 -m tools.research_validation.benchmark
```

For an optional integration check, use a temporary checkout with the four public
tool directories from the exact commits above. Install the symbolic graph
dependency in the test environment. Run
`python3 -m tools.research_validation.integration_check`. It checks all four
synthetic fixtures twice. The diagnostics adapter reads only the token list.
The runner checks selected source and schema file digests against the public
snapshots. These checks do not authenticate Git history or transitive dependencies.

This candidate was reconstructed from edit history and repaired locally.
It is a review draft. Use a fresh output directory for each run. Each adapter
result has a separate size limit. The limits do not bound total report size or
memory use. A report comparison checks supplied records, without establishing
that either report was independently produced.

## Offline review and optional numerical qualification

Open dashboard.html in the run output directory. It is a read-only, script-free
view of one run. Expand sections to inspect discrepancies and missing evidence.
Treat it with the same access restrictions as result.json. Independent review
and control outcomes require separate evidence.

From the repository root run `python3 -m tools.research_validation.qualification`
with NumPy and SciPy installed separately (tested with 2.4.6 and 1.17.1).
These are optional development dependencies. The command checks sample summaries,
linear quantiles, pooled effect sizes via Student's t, BH adjustment, rational
Bonferroni references and resampling calculations. It exits on a mismatch using
math.isclose with relative and absolute tolerances of 1e-12. Resampling replays
the same Python draws with independent NumPy reductions. This checks arithmetic
on fixed examples only. It does not validate the RNG or establish interval coverage.
