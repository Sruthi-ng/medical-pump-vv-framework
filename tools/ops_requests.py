"""Issues-as-code: sync labels and process request files in ops/requests/*.yml into GitHub issues.

Lets any automation (including an AI assistant that can only push to Git) raise, comment on and
close tracked issues through a reviewed, versioned file. Idempotent.

Request file:
    id: CR-001                     # unique, used as the idempotency marker
    title: "[CR] ..."
    labels: [type:change-request, team:requirements]
    state: open                    # open | closed
    body: |
      markdown...
    comments:                      # optional, posted once each, in order
      - "markdown..."
"""

from __future__ import annotations

import sys
from typing import Any

import yaml

from tools.gh import GitHub
from tools.reqlib import ROOT

REQUESTS = ROOT / "ops" / "requests"


def sync_labels(gh: GitHub) -> None:
    wanted = yaml.safe_load((ROOT / ".github" / "labels.yml").read_text(encoding="utf-8"))
    existing = {lb["name"]: lb for lb in gh.paginate("/labels")}
    for lb in wanted:
        body = {"name": lb["name"], "color": lb["color"], "description": lb.get("description", "")}
        if lb["name"] not in existing:
            gh.request("POST", "/labels", body)
            print(f"label created: {lb['name']}")
        elif existing[lb["name"]]["color"] != lb["color"]:
            gh.request("PATCH", f"/labels/{lb['name'].replace(':', '%3A')}", body)


def process(gh: GitHub, req: dict[str, Any]) -> None:
    marker = f"<!-- vv-request: {req['id']} -->"
    issue = gh.find_by_marker(marker)
    if issue is None:
        issue = gh.create_issue(req["title"], f"{marker}\n{req.get('body', '')}", req.get("labels", []))
        print(f"{req['id']}: created #{issue['number']}")
    posted = {c["body"].split(" -->", 1)[0] for c in gh.comments(issue["number"]) if "<!-- vv-comment:" in c["body"]}
    for idx, text in enumerate(req.get("comments") or []):
        cmarker = f"<!-- vv-comment: {req['id']}-{idx}"
        if cmarker not in posted:
            gh.comment(issue["number"], f"{cmarker} -->\n{text}")
            print(f"{req['id']}: comment {idx} posted")
    state = req.get("state", "open")
    if issue["state"] != state:
        gh.set_state(issue["number"], state, "completed" if state == "closed" else None)
        print(f"{req['id']}: state -> {state}")


def main() -> int:
    gh = GitHub()
    sync_labels(gh)
    for path in sorted(REQUESTS.glob("*.yml")):
        process(gh, yaml.safe_load(path.read_text(encoding="utf-8")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
