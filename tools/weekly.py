"""Weekly V&V report: summarise the regression run as a GitHub issue (GitHub emails the owner).

Usage (in CI):  python -m tools.weekly build/results.json
Closes the previous weekly report so only the current one stays open.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from tools.defects import portal_url
from tools.gh import GitHub
from tools.trace.model import build

MARKER = "<!-- vv-weekly -->"


def report(results: Path) -> tuple[str, str]:
    run = json.loads(results.read_text(encoding="utf-8"))
    model = build(results=results)
    res = run["results"]
    failed = [r for r in res if r["outcome"] == "failed"]
    safety = [rv for rv in model.requirements if rv.req.is_safety]
    verified = sum(rv.verdict == "verified" for rv in safety)
    suspect = [rv.req.id for rv in model.requirements if rv.suspect]
    status = "🔴 Action needed" if failed or suspect else "🟢 All verified"
    date = time.strftime("%d %b %Y")
    title = f"Weekly V&V report — {date} — {status}"
    lines = [
        MARKER,
        f"## {status}",
        "",
        "| Check | Result |",
        "|---|---|",
        f"| Software version | `{run['version']}` @ `{run['commit']}` |",
        f"| Tests | **{len(res) - len(failed)}/{len(res)} passed** |",
        f"| Safety requirements verified | **{verified}/{len(safety)}** |",
        f"| Suspect requirements | {', '.join(suspect) or 'none'} |",
        f"| CI run | {run.get('run_url') or 'local'} |",
        "",
    ]
    if failed:
        lines.append("### ❌ Failing test cases (defects are raised automatically)")
        lines += [f"- `{r['tc']}` ({', '.join(r['requirements'])}): {r['message'][:160]}" for r in failed]
        lines.append("")
    lines += [
        "### What to do this week",
        "- Review open defects: they are linked to their requirements in the portal",
        "- Practise a fault: **Actions → Run scenario → Run workflow**",
        f"- Portal: {portal_url('index.html')}",
    ]
    return title, "\n".join(lines)


def main(argv: list[str]) -> int:
    title, body = report(Path(argv[0] if argv else "build/results.json"))
    print(body)
    gh = GitHub()
    for issue in gh.issues("open"):
        if MARKER in (issue.get("body") or ""):
            gh.set_state(issue["number"], "closed", "completed")
    issue = gh.create_issue(title, body, ["type:weekly-report", "auto"])
    print(f"weekly report #{issue['number']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
