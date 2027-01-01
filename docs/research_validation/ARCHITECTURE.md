# Research Validation Pipeline architecture

The pipeline is an offline standard-library package with five boundaries:

1. `manifest.py` validates exact fields, identifiers, timestamps, references,
   resource limits, finite numbers, and path-confined SHA-256 input files.
2. `runner.py` dispatches only module identifiers in a fixed adapter registry.
   Each module runs in a separately timed child process. The manifest cannot
   supply executable code or commands.
3. `adapters/registry.py` pins adapters to public PR commit identifiers. The
   `symbolic_graph` is present on current `main` from merged PR #567;
   `hypothesis_preregistry`, `semantic_role_alignment`, and
   `decipherment_harness` remain pending their source PRs. Missing adapters
   report `UNAVAILABLE`; they are never simulated. `builtin.descriptive`
   provides the currently runnable synthetic contract fixture.
4. `evidence.py` keeps outputs, failures, missing provenance, and uncertainty
   visible. It does not decide whether an observation supports a hypothesis.
5. `compare_results.py` compares exact inputs and pinned versions before numeric
   results; only identical, predeclared tolerances can qualify a difference.

Reproducible values live under `deterministic_result`. Wall time, platform,
and Python version live under `execution_metadata`.
The public runner accepts `PUBLIC_SYNTHETIC` manifests only.

## Current-main integration dependencies

| Adapter | Pinned source | Required contract |
|---|---|---|
| symbolic graph | PR #567 / `51b523dffad39df8c55a7d81a5abae50f939c20a` | `validate_graph(data)` |
| preregistration | PR #568 / `5a497e14f94614fddc450792307ffa3ae7a4a257` | `validate_registry(data)` |
| semantic alignment | PR #569 / `8be3025ae101807d4b20d75dcfe985e99db4badb` | `validate_alignment(data)` |
| corpus diagnostics | PR #570 / `4ee473d5bbdd36c0a65dd4f2d45d99255ebe76ec` | `analyze_tokens(tokens, **parameters)` |

These are interfaces, not proof of integrated operation. Full end-to-end
contract tests for each adapter become runnable only after the exact source
module is in the current checkout. No implementation is copied here.

## Determinism and resource controls

Manifests are limited to 1 MB; aggregate inputs and each serialized adapter result are limited to
10 MB. Adapters share a total execution time budget capped at 300 seconds. JSON duplicate
keys and non-finite numbers are rejected. Input files are confined to the
manifest directory, hashed, and decoded as JSON. The runner uses a fresh child
process for each adapter and terminates a child at timeout. Errors and partial
results are retained in machine-readable output; only a complete, pre-registered
run can have execution status `COMPLETE`.
