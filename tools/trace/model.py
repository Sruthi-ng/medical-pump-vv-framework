"""Traceability model: hazards -> requirements -> tests -> results -> versions -> issues -> changes.

All inputs are machine-generated or version-controlled, so the matrix is never maintained by hand.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from tools.reqlib import (
    ROOT,
    Hazard,
    Requirement,
    SystemRequirement,
    load_baseline,
    load_hazards,
    load_requirements,
    load_system_requirements,
)

REQ_RE = re.compile(r"SRS-\d{3}")
SEMVER_RE = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


# --------------------------------------------------------------------------- inputs
def load_runs(history_dir: Path | None, current: Path | None) -> list[dict[str, Any]]:
    """All recorded test runs (history branch + current run), oldest first, de-duplicated."""
    runs: dict[str, dict[str, Any]] = {}
    paths: list[Path] = []
    if history_dir and history_dir.exists():
        paths += sorted(history_dir.glob("*.json"))
    if current and current.exists():
        paths.append(current)
    for p in paths:
        data = json.loads(p.read_text(encoding="utf-8"))
        key = str(data.get("run_id") or f"{data.get('commit')}-{data.get('timestamp')}")
        data.setdefault("run_id", key)
        runs[key] = data
    return sorted(runs.values(), key=lambda r: str(r.get("timestamp", "")))


def load_issues(path: Path | None) -> list[dict[str, Any]]:
    if not path or not path.exists():
        return []
    issues = json.loads(path.read_text(encoding="utf-8"))
    return [i for i in issues if "pull_request" not in i]


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return ""


def requirement_changes() -> dict[str, list[dict[str, str]]]:
    """Per requirement: the commits that added or changed its verifiable content."""
    log = _git("log", "--reverse", "--format=%H|%h|%cI|%s", "--", "requirements/srs.yaml")
    changes: dict[str, list[dict[str, str]]] = {}
    previous: dict[str, tuple[str, str]] = {}
    for line in log.splitlines():
        sha, short, date, subject = line.split("|", 3)
        content = _git("show", f"{sha}:requirements/srs.yaml")
        if not content:
            continue
        try:
            reqs = yaml.safe_load(content)["requirements"]
        except (yaml.YAMLError, KeyError, TypeError):
            continue
        current = {r["id"]: (Requirement(**r).content_hash, r.get("status", "")) for r in reqs}
        for rid, h in current.items():
            if rid not in previous:
                kind = "baselined" if not previous else "added"
            elif h[1] == "obsolete" and previous[rid][1] != "obsolete":
                kind = "obsoleted"
            elif previous[rid][0] != h[0]:
                kind = "changed"
            else:
                continue
            changes.setdefault(rid, []).append(
                {"commit": short, "sha": sha, "date": date, "subject": subject, "kind": kind}
            )
        previous = current
    return changes


def release_tags() -> list[dict[str, str]]:
    out = _git(
        "for-each-ref",
        "--sort=creatordate",
        "--format=%(refname:short)|%(creatordate:iso-strict)",
        "refs/tags",
    )
    tags = []
    for line in out.splitlines():
        name, date = line.split("|", 1)
        if SEMVER_RE.match(name):
            tags.append({"name": name, "date": date})
    return tags


# --------------------------------------------------------------------------- model
def parse_spec(doc: str) -> dict[str, Any]:
    """Docstring test specification -> title, description, preconditions, test data, steps [(action, expected)]."""
    spec: dict[str, Any] = {"title": "", "description": "", "preconditions": [], "data": [], "steps": []}
    sections = {
        "Description:": "description",
        "Preconditions:": "preconditions",
        "Test data:": "data",
        "Steps:": "steps",
    }
    section = ""
    for raw in doc.splitlines():
        line = raw.strip()
        if not spec["title"] and line:
            spec["title"] = line
        elif line in sections:
            section = sections[line]
        elif section == "description" and line:
            spec["description"] = (spec["description"] + " " + line).strip()
        elif section in ("preconditions", "data") and line.startswith("- "):
            spec[section].append(line[2:])
        elif section == "steps" and line[:1].isdigit() and ". " in line:
            action, _, expected = line.split(". ", 1)[1].partition(" | ")
            spec["steps"].append((action.strip(), expected.strip()))
    return spec


@dataclass
class TestView:
    tc: str
    title: str
    level: str
    nodeid: str
    history: dict[str, str] = field(default_factory=dict)  # column -> outcome
    latest: str = "not run"
    message: str = ""
    spec: dict[str, Any] = field(default_factory=dict)
    execution_log: list[str] = field(default_factory=list)
    source: str = ""
    requirements: list[str] = field(default_factory=list)

    @property
    def base(self) -> str:
        return self.tc.split("[", 1)[0]

    @property
    def param(self) -> str:
        return self.tc.split("[", 1)[1].rstrip("]") if "[" in self.tc else ""

    @property
    def slug(self) -> str:
        return re.sub(r"[^A-Za-z0-9._-]", "_", self.tc)

    @property
    def status(self) -> str:
        return {"passed": "verified", "failed": "failed"}.get(self.latest, "untested")


@dataclass
class RequirementView:
    req: Requirement
    hazards: list[Hazard]
    tests: list[TestView]
    issues: list[dict[str, Any]]
    changes: list[dict[str, str]]
    suspect: bool

    @property
    def verdict(self) -> str:
        if not self.req.is_active:
            return "obsolete"
        if not self.tests:
            return "untested"
        if any(t.latest == "failed" for t in self.tests):
            return "failed"
        if self.suspect:
            return "suspect"
        if all(t.latest == "passed" for t in self.tests):
            return "verified"
        return "untested"

    @property
    def review(self) -> str:
        return (
            "Review pending (changed)" if self.suspect else ("Reviewed" if self.req.status == "approved" else "Draft")
        )

    @property
    def open_issues(self) -> list[dict[str, Any]]:
        return [i for i in self.issues if i.get("state") == "open"]


def semver_key(name: str) -> tuple[int, int, int]:
    m = SEMVER_RE.match(name)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else (999, 0, 0)


def column_of(run: dict[str, Any]) -> str:
    ref = str(run.get("ref", ""))
    return ref if SEMVER_RE.match(ref) else "latest"


def aggregate(statuses: list[str]) -> str:
    if not statuses:
        return "untested"
    for s in ("failed", "suspect", "untested"):
        if s in statuses:
            return s
    return "verified"


@dataclass
class SystemView:
    sys: SystemRequirement
    children: list[RequirementView]

    @property
    def verdict(self) -> str:
        return aggregate([c.verdict for c in self.children if c.req.is_active])


@dataclass
class Model:
    requirements: list[RequirementView]
    hazards: list[Hazard]
    runs: list[dict[str, Any]]
    columns: list[str]
    issues: list[dict[str, Any]]
    tests: list[TestView]
    coverage: float | None
    tags: list[dict[str, str]]
    systems: list[SystemView] = field(default_factory=list)

    def hazard_verdict(self, hazard: Hazard) -> str:
        return aggregate([self.req(c).verdict for c in hazard.controls])

    def test(self, slug: str) -> TestView:
        return next(t for t in self.tests if t.slug == slug)

    @property
    def latest_run(self) -> dict[str, Any] | None:
        return self.runs[-1] if self.runs else None

    def req(self, rid: str) -> RequirementView:
        return next(r for r in self.requirements if r.req.id == rid)


def build(
    results: Path | None = None,
    history_dir: Path | None = None,
    issues_file: Path | None = None,
    coverage_file: Path | None = None,
) -> Model:
    reqs = load_requirements()
    hazards = load_hazards()
    baseline = load_baseline()
    runs = load_runs(history_dir, results)
    issues = load_issues(issues_file)
    changes = requirement_changes()
    tags = release_tags()

    # columns: each release version (latest run of that tag) + the latest run overall
    by_column: dict[str, dict[str, Any]] = {}
    for run in runs:
        by_column[column_of(run)] = run
    releases = sorted((c for c in by_column if c != "latest"), key=semver_key)
    columns = releases + (["latest"] if runs else [])
    if runs:
        by_column["latest"] = runs[-1]

    tests: dict[str, TestView] = {}
    test_reqs: dict[str, set[str]] = {}
    for col in columns:
        for res in by_column[col]["results"]:
            tv = tests.setdefault(res["tc"], TestView(res["tc"], res["title"], res["level"], res["nodeid"]))
            tv.history[col] = res["outcome"]
            test_reqs.setdefault(res["tc"], set()).update(res["requirements"])
    if runs:
        latest_ids = set()
        for res in runs[-1]["results"]:
            tv = tests[res["tc"]]
            tv.latest, tv.message, tv.title = res["outcome"], res.get("message", ""), res["title"]
            tv.spec = parse_spec(res.get("spec", "")) if res.get("spec") else {}
            tv.execution_log = res.get("execution_log", [])
            tv.source = res.get("source", "")
            tv.requirements = list(res["requirements"])
            latest_ids.add(res["tc"])

    hazard_by_id = {h.id: h for h in hazards}
    views = []
    for r in reqs:
        linked = [t for tc, t in sorted(tests.items()) if r.id in test_reqs.get(tc, set())]
        linked_issues = [
            i for i in issues if r.id in set(REQ_RE.findall(f"{i.get('title', '')}\n{i.get('body') or ''}"))
        ]
        views.append(
            RequirementView(
                req=r,
                hazards=[hazard_by_id[h] for h in r.hazards if h in hazard_by_id],
                tests=linked,
                issues=linked_issues,
                changes=list(reversed(changes.get(r.id, []))),
                suspect=r.is_active and baseline.get(r.id) != r.content_hash,
            )
        )

    coverage = None
    if coverage_file and coverage_file.exists():
        coverage = json.loads(coverage_file.read_text())["totals"]["percent_covered"]

    systems = [SystemView(sr, [v for v in views if v.req.parent == sr.id]) for sr in load_system_requirements()]
    return Model(
        views, hazards, runs, columns, issues, sorted(tests.values(), key=lambda t: t.tc), coverage, tags, systems
    )
