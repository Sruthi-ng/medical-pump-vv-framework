"""V&V summary report for a release (attached to the GitHub release as its notes)."""

from __future__ import annotations

import json
from pathlib import Path

from tools.trace.model import build


def summary_markdown(results: Path, version: str) -> str:
    run = json.loads(results.read_text(encoding="utf-8"))
    model = build(results=results)
    res = run["results"]
    failed = [r for r in res if r["outcome"] == "failed"]
    safety = [rv for rv in model.requirements if rv.req.is_safety]
    verified = sum(rv.verdict == "verified" for rv in safety)
    all_verified = sum(rv.verdict == "verified" for rv in model.requirements)
    suspect = [rv.req.id for rv in model.requirements if rv.suspect]
    releasable = not failed and not suspect and verified == len(safety)
    by_level: dict[str, list[int]] = {}
    for r in res:
        counts = by_level.setdefault(r["level"].replace("_", " "), [0, 0])
        counts[0 if r["outcome"] == "passed" else 1] += 1
    lines = [
        f"# V&V summary report — {version}",
        "",
        f"**Verdict: {'✅ RELEASABLE' if releasable else '❌ NOT RELEASABLE'}**",
        "",
        "| Item | Result |",
        "|---|---|",
        f"| Commit | `{run['commit']}` |",
        f"| Requirements verified | {all_verified}/{len(model.requirements)} |",
        f"| Safety-relevant requirements verified | {verified}/{len(safety)} |",
        f"| Test cases passed | {len(res) - len(failed)}/{len(res)} |",
        f"| Suspect requirements | {', '.join(suspect) or 'none'} |",
        f"| CI evidence | {run.get('run_url') or 'local'} |",
        "",
        "## Results by test level",
        "| Level | Passed | Failed |",
        "|---|---|---|",
        *[f"| {lvl} | {p} | {f} |" for lvl, (p, f) in sorted(by_level.items())],
        "",
        "## Residual risk (ISO 14971 style)",
        "| Hazard | Initial | Residual | Controls verified |",
        "|---|---|---|---|",
    ]
    for h in model.hazards:
        ok = all(model.req(c).verdict == "verified" for c in h.controls)
        lines.append(f"| {h.id} {h.title} | {h.initial_risk} | {h.residual_risk} | {'✅' if ok else '❌'} |")
    lines += [
        "",
        "_Modelled on ISO 14971 / IEC 62304 / IEC 60601-2-24 for demonstration; not a regulatory submission._",
    ]
    return "\n".join(lines)
