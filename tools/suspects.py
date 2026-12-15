"""Notify the test team when a requirement changed: one "Verification needed" work item per suspect requirement.

A requirement is suspect when its text no longer matches what its tests were reviewed against
(requirements/verification_baseline.yaml). The work item lists the change and the linked tests; it closes
automatically once the tests are re-reviewed (`python -m tools.trace review SRS-xxx`) and all of them pass.
Usage (CI, main):  python -m tools.suspects build/results.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from tools.defects import portal_url
from tools.gh import GitHub
from tools.trace.impact import scan_tests
from tools.trace.model import build

MARKER = "<!-- vv-suspect: {rid} -->"


def main(argv: list[str]) -> int:
    results = Path(argv[0] if argv else "build/results.json")
    run = json.loads(results.read_text(encoding="utf-8"))
    model = build(results=results)
    links = scan_tests()
    gh = GitHub()
    open_items = {
        i["body"].split("<!-- vv-suspect: ", 1)[1].split(" -->", 1)[0]: i
        for i in gh.issues("open")
        if "<!-- vv-suspect:" in (i.get("body") or "")
    }
    for rv in model.requirements:
        rid = rv.req.id
        if rv.suspect and rid not in open_items:
            tests = links.get(rid, [])
            hazards = ", ".join(f"{h.id} {h.title}" for h in rv.hazards) or "none"
            body = "\n".join(
                [
                    MARKER.format(rid=rid),
                    f"**Requirement [{rid}]({portal_url(f'req/{rid}.html')}) changed** "
                    "after its tests were last reviewed.",
                    "",
                    f"> {rv.req.text}",
                    "",
                    f"- Detected in `{run['ref']}` @ `{run['commit']}` ({run['version']})",
                    f"- Hazards controlled: {hazards}",
                    f"- Linked test cases to re-review and re-run ({len(tests)}):",
                    *[f"  - [ ] `{tc}` — `{fn}`" for tc, fn in tests],
                    "",
                    "### What the test team does",
                    "1. Check every linked test case against the new text and update it if needed",
                    f"2. Mark them reviewed: `python -m tools.trace review {rid}`",
                    "3. Push: this work item closes automatically once all linked tests pass",
                ]
            )
            issue = gh.create_issue(
                f"[Verification needed] {rid} changed: re-review and re-run {len(tests)} test case(s)",
                body,
                ["type:verification", "status:suspect", "team:test", "auto"],
            )
            print(f"raised #{issue['number']} for {rid}")
        elif not rv.suspect and rid in open_items:
            linked = [t for t in rv.tests]
            if linked and all(t.latest == "passed" for t in linked):
                number = open_items[rid]["number"]
                gh.comment(
                    number,
                    f"✅ {rid} re-reviewed and all {len(linked)} linked test case(s) pass in `{run['ref']}` @ "
                    f"`{run['commit']}` — {run.get('run_url') or 'local run'}\n\nVerification complete. Closing.",
                )
                gh.set_state(number, "closed", "completed")
                print(f"closed #{number}: {rid} verified")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
