# Requirement traceability

| Requirement area | Implementation | Regression evidence |
|---|---|---|
| Strict manifest / duplicate keys / IDs | `manifest.py`, `manifest.schema.json` | `tests/test_manifest.py` |
| Timestamps / post-hoc status / input digest | `manifest.py` | `tests/test_manifest.py` |
| Fixed adapters / bounded deterministic runner | `runner.py`, `adapters/registry.py` | `tests/test_runner.py` |
| Descriptive and inferential helpers | `statistics.py` | `tests/test_statistics.py` |
| Evidence completeness / claim boundary | `evidence.py`, `claim_gate.py` | `tests/test_evidence.py` |
| Reproduction result classification | `compare_results.py` | `tests/test_comparison.py` |
| Output coverage and independent reproduction | `compare_results.py` | `tests/test_recovery.py` |

## Out of scope for this revision

Live external identity verification, external communications, arbitrary plugin
support, private data, paid APIs, dashboard integrations, scientific claim
promotion, and merge authorization.
