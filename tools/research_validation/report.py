"""Deterministic human-readable report rendering."""

from __future__ import annotations

import json
from typing import Any


def render_markdown(run_result: dict[str, Any], evidence: dict[str, Any]) -> str:
    lines = [
        f"# Research validation: {run_result['experiment_id']}",
        "",
        f"- **Overall execution:** `{run_result['overall_status']}`",
        f"- **Registration:** `{run_result['registration_status']}`",
        f"- **Reproduction:** `{evidence['reproduction_status']}`",
        f"- **Current claim state:** `{evidence['claim']['current_claim_state']}`",
        f"- **Claim ceiling:** `{evidence['claim']['claim_state_ceiling']}`",
        "- **Automatic claim promotion:** prohibited",
        "",
        "## Module results",
        "",
        "| Module | Version | Status | Details |",
        "|---|---|---|---|",
    ]
    for item in run_result["modules"]:
        details = item.get("error", "")
        lines.append(
            f"| `{item['module_id']}` | `{item['version']}` | `{item['status']}` | {details} |"
        )
    lines.extend(["", "## Missing evidence", ""])
    if evidence["missing_evidence"]:
        lines.extend(f"- `{item['item']}`: `{item['status']}`" for item in evidence["missing_evidence"])
    else:
        lines.append("- No execution-level evidence gaps were recorded; human review is still required.")
    lines.extend(["", "## Expected output checks", ""])
    for item in run_result["expected_output_results"]:
        lines.append(f"- `{item['output_id']}` / `{item['module_id']}`: `{item['status']}`")
    lines.extend(["", "## Statistical outputs", ""])
    outputs = [
        item for item in run_result["modules"]
        if item.get("result") is not None
        and (item["module_id"] == "builtin.permutation_test" or item["module_id"] == "builtin.descriptive")
    ]
    if outputs:
        for item in outputs:
            rendered = json.dumps(item["result"], sort_keys=True, allow_nan=False)
            if len(rendered) > 1500:
                rendered = rendered[:1500] + "... [truncated; full value is in evidence.json]"
            lines.append(f"- `{item['module_id']}`: `{rendered}`")
    else:
        lines.append("- No statistical module output was produced.")
    lines.extend([
        "",
        "## Statistical evaluation",
        "",
        f"- Planned comparisons: {run_result['statistical_evaluation']['planned']}",
        f"- Executed comparisons: {run_result['statistical_evaluation']['executed']}",
        f"- Unexecuted planned comparisons: {run_result['statistical_evaluation']['unexecuted_planned']}",
        f"- Unplanned exploratory comparisons: {run_result['statistical_evaluation']['unplanned_exploratory']}",
        "",
        "## Negative controls and independent discrepancies",
        "",
        "- Negative controls: `NOT_RUN` for this execution unless separately recorded in module outputs.",
        "- Independent reproduction discrepancies: `NOT_APPLICABLE` until a candidate report is compared.",
        "",
        "## Reviewer requirements",
        "",
        "- Review dataset provenance, contradictory evidence, uncertainty, controls, and claim scope.",
        "- Confirm external reproduction independently before making external-validation claims.",
    ])
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {item}" for item in evidence["limitations"])
    lines.extend(["", ""])
    return "\n".join(lines)
