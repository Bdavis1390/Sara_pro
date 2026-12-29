"""Offline evidence review for one recorded run."""
from html import escape
import json


def render_dashboard(run, evidence):
    def label(value):
        return escape(str(value))

    def panel(title, value, expanded=False):
        payload = json.dumps(value, indent=2, sort_keys=True, allow_nan=False)
        return (f'<details{" open" if expanded else ""}><summary>{label(title)}</summary>'
                f'<pre>{escape(payload)}</pre></details>')

    cards = [
        ("Execution", run["overall_status"]),
        ("Independent reproduction", evidence["reproduction_status"]),
        ("Negative controls", evidence["negative_control_results"]["status"]),
        ("Claim", evidence["claim"]["current_claim_state"]),
    ]
    metrics = "".join(f"<article>{label(k)}<b>{label(v)}</b></article>" for k, v in cards)
    rows = "".join(
        f'<tr><th scope="row">{label(item["module_id"])}</th>'
        f'<td>{label(item["status"])}</td><td>{label(item.get("alternative_status", "UNKNOWN"))}</td></tr>'
        for item in run["modules"]
    )
    sections = [
        panel("Missing evidence", evidence["missing_evidence"], bool(evidence["missing_evidence"])),
        panel("Contradictory evidence", evidence["contradictory_evidence"]),
        panel("Supporting evidence", evidence["supporting_evidence"]),
        panel("Expected outputs and discrepancies", run["expected_output_results"], True),
        panel("Planned and executed comparisons", run["statistical_evaluation"]),
        panel("Module results", run["modules"]),
        panel("Inputs and provenance", run["input_digests"]),
        panel("Review requirements", evidence["reviewer_requirements"] + evidence["limitations"]),
    ]
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Evidence review · {label(run['experiment_id'])}</title>
<style>
body{{margin:auto;max-width:1040px;padding:4vw;background:#f2f5f5;color:#15333b;
font:1rem/1.55 system-ui;overflow-wrap:anywhere}}
header{{background:#113840;color:white;padding:2rem;border-radius:14px}}
small{{letter-spacing:.15em;color:#96edce}} h1{{line-height:1.15;margin:.5em 0}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));gap:12px;margin:20px 0}}
article,details,table{{background:white;border:1px solid #cddada;border-radius:10px}}
article{{padding:16px;font-size:.9rem}} b{{display:block;font: bold 1.05rem monospace;margin-top:8px}}
aside{{padding:1rem;background:#fff1cd;border-left:5px solid #bc731a}}
summary{{cursor:pointer;padding:14px;font-weight:600}} details{{margin:10px 0}}
pre{{white-space:pre-wrap;padding:0 16px}} table{{width:100%;text-align:left;table-layout:fixed}}
td,th{{padding:10px}} thead{{background:#dbeee9}}code{{font-size:.85rem}}
</style><main><header><small>RESEARCH / EVIDENCE REVIEW</small>
<h1>{label(run['experiment_id'])}</h1>Registration · {label(run['registration_status'])}
<br><code>Manifest SHA-256 · {label(run['manifest_sha256'])}</code></header>
<section>{metrics}</section>
<aside>Human review required. Execution alone cannot establish independent reproduction or promote a claim.</aside>
<h2>Module execution</h2><table><thead><tr><th>Module</th><th>Outcome</th><th>Plan</th></tr></thead>
<tbody>{rows or '<tr><td colspan="3">No modules recorded</td></tr>'}</tbody></table>
<h2>Evidence and limits</h2>{''.join(sections)}</main></html>
"""
