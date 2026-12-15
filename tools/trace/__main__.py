"""Traceability CLI.

python -m tools.trace check   [--results F] [--release]   quality gate (CI)
python -m tools.trace review  SRS-101 [SRS-102 ...] | --all  mark tests re-reviewed after a change
python -m tools.trace impact  --base REF                     impact analysis of requirement changes
python -m tools.trace portal  [--results F] [--history D] [--issues F] [--coverage F] [--out D]
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

from tools.reqlib import BASELINE_FILE, load_baseline, load_requirements
from tools.trace.model import Model, build


def _summary(md: str) -> None:
    print(md)
    target = os.environ.get("GITHUB_STEP_SUMMARY")
    if target:
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")


def matrix_markdown(model: Model) -> str:
    icon = {"passed": "✅", "failed": "❌", "skipped": "⏭️", "not run": "⬜"}
    verdict = {
        "verified": "🟢 verified",
        "failed": "🔴 failed",
        "suspect": "🟡 suspect",
        "untested": "⚪ untested",
        "obsolete": "⚫ obsolete",
    }
    lines = [
        "| Requirement | Type | Hazards | Tests | Result | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for rv in model.requirements:
        results = "".join(icon.get(t.latest, "⬜") for t in rv.tests) or "—"
        lines.append(
            f"| **{rv.req.id}** {rv.req.title} | {rv.req.type} | {', '.join(rv.req.hazards) or '—'} "
            f"| {len(rv.tests)} | {results} | {verdict[rv.verdict]} |"
        )
    return "\n".join(lines)


def cmd_check(args: argparse.Namespace) -> int:
    model = build(results=Path(args.results))
    errors, warnings = [], []
    active = {rv.req.id for rv in model.requirements if rv.req.is_active}
    for t in model.tests:
        if t.latest == "not run":
            continue
        for q in t.requirements:
            if q not in active:
                state = "obsolete" if any(rv.req.id == q for rv in model.requirements) else "unknown"
                errors.append(f"orphan test {t.tc}: linked to {state} requirement {q} — retire or relink it")
    for rv in model.requirements:
        if not rv.req.is_active:
            continue
        if not rv.tests:
            errors.append(f"{rv.req.id} has no test")
        failed = [t.tc for t in rv.tests if t.latest == "failed"]
        if failed:
            errors.append(f"{rv.req.id} failed: {', '.join(failed)}")
        if rv.suspect:
            msg = f"{rv.req.id} is SUSPECT (requirement changed since its tests were last reviewed)"
            (errors if args.release else warnings).append(msg)
    safety = [rv for rv in model.requirements if rv.req.is_safety and rv.req.is_active]
    verified = sum(rv.verdict == "verified" for rv in safety)
    md = [
        "## 🔗 Traceability gate",
        f"- Requirements: **{len(model.requirements)}** · safety-relevant verified: **{verified}/{len(safety)}**",
        f"- Tests in this run: **{len(model.tests)}**",
        "",
        matrix_markdown(model),
        "",
    ]
    md += [f"> ⚠️ {w}" for w in warnings]
    md += [f"> ❌ {e}" for e in errors]
    md.append("\n**Result: " + ("❌ FAILED" if errors else "✅ PASSED") + "**")
    _summary("\n".join(md))
    return 1 if errors else 0


def cmd_review(args: argparse.Namespace) -> int:
    reqs = {r.id: r for r in load_requirements()}
    baseline = load_baseline()
    ids = list(reqs) if args.all else args.ids
    for rid in ids:
        if rid not in reqs:
            print(f"unknown requirement {rid}")
            return 1
        baseline[rid] = reqs[rid].content_hash
    header = (
        "# Verification baseline: content hash of each requirement when its tests were last reviewed.\n"
        "# If a requirement's text changes, its hash no longer matches -> linked tests become SUSPECT.\n"
        "# Update after re-reviewing tests:  python -m tools.trace review SRS-xxx\n"
    )
    BASELINE_FILE.write_text(
        header + yaml.safe_dump({"reviewed": dict(sorted(baseline.items()))}, sort_keys=False),
        encoding="utf-8",
    )
    print(f"✅ reviewed: {', '.join(ids)}")
    return 0


def cmd_impact(args: argparse.Namespace) -> int:
    from tools.trace.impact import impact_markdown

    md = impact_markdown(args.base, Path(args.results) if args.results else None)
    _summary(md)
    if args.out:
        Path(args.out).write_text(md, encoding="utf-8")
    return 0


def cmd_summary(args: argparse.Namespace) -> int:
    from tools.trace.summary import summary_markdown

    md = summary_markdown(Path(args.results), args.version)
    Path(args.out).write_text(md, encoding="utf-8")
    print(md)
    return 0


def cmd_portal(args: argparse.Namespace) -> int:
    from tools.trace.portal import render_portal

    model = build(
        results=Path(args.results) if args.results else None,
        history_dir=Path(args.history) if args.history else None,
        issues_file=Path(args.issues) if args.issues else None,
        coverage_file=Path(args.coverage) if args.coverage else None,
    )
    out = Path(args.out)
    render_portal(model, out)
    print(f"✅ portal written to {out}/ ({len(model.requirements)} requirement pages, {len(model.runs)} runs)")
    return 0


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m tools.trace")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--results", default="build/results.json")
    c.add_argument("--release", action="store_true", help="suspect requirements are errors")
    r = sub.add_parser("review")
    r.add_argument("ids", nargs="*")
    r.add_argument("--all", action="store_true")
    i = sub.add_parser("impact")
    i.add_argument("--base", default="origin/main")
    i.add_argument("--results")
    i.add_argument("--out")
    sm = sub.add_parser("summary")
    sm.add_argument("--results", default="build/results.json")
    sm.add_argument("--version", required=True)
    sm.add_argument("--out", default="build/vv-summary.md")
    po = sub.add_parser("portal")
    po.add_argument("--results", default="build/results.json")
    po.add_argument("--history")
    po.add_argument("--issues")
    po.add_argument("--coverage")
    po.add_argument("--out", default="site")
    args = p.parse_args(argv)
    commands = {
        "check": cmd_check,
        "review": cmd_review,
        "impact": cmd_impact,
        "summary": cmd_summary,
        "portal": cmd_portal,
    }
    return commands[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
