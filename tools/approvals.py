"""Change control gate: every obsolete requirement must reference a change request approved by a person.

Approval = the label `approved` on a change-request issue, set by the change control board (a human).
Usage (CI):  python -m tools.approvals      (needs GITHUB_TOKEN; skipped locally without one)
"""

from __future__ import annotations

import os
import sys

from tools.reqlib import load_requirements


def main() -> int:
    obsolete = [r for r in load_requirements() if not r.is_active]
    if not obsolete:
        print("✅ no obsolete requirements — nothing to approve")
        return 0
    if not os.environ.get("GITHUB_TOKEN"):
        print("⚠️ GITHUB_TOKEN not set: approval check skipped (runs in CI)")
        return 0
    from tools.gh import GitHub

    gh, errors = GitHub(), []
    for r in obsolete:
        number = r.change_request.lstrip("#")
        issue = gh.request("GET", f"/issues/{number}") if number.isdigit() else None
        labels = {lb["name"] for lb in (issue or {}).get("labels", [])}
        if issue is None:
            errors.append(f"{r.id}: change request {r.change_request} not found")
        elif "type:change-request" not in labels:
            errors.append(f"{r.id}: {r.change_request} is not a change request")
        elif "approved" not in labels:
            errors.append(f"{r.id}: change request {r.change_request} is NOT approved (label 'approved' missing)")
        else:
            print(f"✅ {r.id} obsolete by approved {r.change_request}: {issue['title']}")
    for e in errors:
        print(f"❌ {e}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
