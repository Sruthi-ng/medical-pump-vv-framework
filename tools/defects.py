"""Defect automation: raise an issue for each newly failing test case, close it when it passes again.

Usage (in CI):  python -m tools.defects build/results.json
One issue per test case (parametrised variants are grouped). Idempotent: re-runs never duplicate.
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.gh import GitHub
from tools.reqlib import load_requirements

MARKER = "<!-- vv-test: {tc} -->"


def base_tc(tc: str) -> str:
    return tc.split("[", 1)[0]


def portal_url(path: str) -> str:
    owner, name = os.environ.get("GITHUB_REPOSITORY", "owner/repo").split("/")
    return f"https://{owner.lower()}.github.io/{name}/{path}"


def issue_body(tc: str, failures: list[dict[str, Any]], run: dict[str, Any]) -> str:
    reqs = sorted({q for f in failures for q in f["requirements"]})
    lines = [
        MARKER.format(tc=tc),
        f"**Automated test failure** in `{tc}`: {failures[0]['title']}",
        "",
        "| Field | Value |",
        "|---|---|",
        f"| Software version | `{run['version']}` (ref `{run['ref']}`) |",
        f"| Commit | `{run['commit']}` |",
        f"| CI run | {run.get('run_url') or 'local'} |",
        f"| Test level | {failures[0]['level'].replace('_', ' ')} |",
        "| Requirements | " + ", ".join(f"[{r}]({portal_url(f'req/{r}.html')})" for r in reqs) + " |",
        "",
        "### Failure details",
    ]
    for f in failures:
        lines.append(f"- `{f['tc']}` — `{f['message'][:300] or 'see CI log'}`")
    lines += [
        "",
        "### Next steps",
        "- [ ] Development: analyse root cause and fix (reference this issue with `Fixes #<n>`)",
        "- [ ] Test: confirm the test case itself is correct",
        "",
        "_This issue closes automatically when the test case passes again in CI._",
    ]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    run = json.loads(Path(argv[0] if argv else "build/results.json").read_text(encoding="utf-8"))
    gh = GitHub()
    safety = {r.id for r in load_requirements() if r.is_safety}

    failed: dict[str, list[dict[str, Any]]] = defaultdict(list)
    passed: set[str] = set()
    for res in run["results"]:
        (failed[base_tc(res["tc"])].append(res) if res["outcome"] == "failed" else passed.add(base_tc(res["tc"])))
    passed -= set(failed)

    open_issues = [i for i in gh.issues("open") if "<!-- vv-test:" in (i.get("body") or "")]
    by_tc = {i["body"].split("<!-- vv-test: ", 1)[1].split(" -->", 1)[0]: i for i in open_issues}

    for tc, failures in failed.items():
        if tc in by_tc:
            gh.comment(
                by_tc[tc]["number"], f"❌ Still failing in `{run['ref']}` @ `{run['commit']}` — {run['run_url']}"
            )
            print(f"still failing: {tc} (#{by_tc[tc]['number']})")
            continue
        reqs = sorted({q for f in failures for q in f["requirements"]})
        severity = "sev:critical" if set(reqs) & safety else "sev:major"
        title = f"[Test failure] {tc} ({', '.join(reqs)}) in {run['version']}"
        issue = gh.create_issue(
            title, issue_body(tc, failures, run), ["type:test-failure", "auto", severity, "team:development"]
        )
        print(f"raised #{issue['number']}: {title}")

    for tc, issue in by_tc.items():
        if tc in passed:
            gh.comment(
                issue["number"],
                f"✅ `{tc}` passes in `{run['ref']}` @ `{run['commit']}` ({run['version']}) — {run['run_url']}\n\n"
                "Verified by automated regression. Closing.",
            )
            gh.set_state(issue["number"], "closed", "completed")
            print(f"closed #{issue['number']}: {tc} passes")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
