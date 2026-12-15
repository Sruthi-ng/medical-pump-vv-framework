"""Impact analysis: which hazards and tests are affected by a requirement change."""

from __future__ import annotations

import ast
import difflib
from pathlib import Path

import yaml

from tools.reqlib import ROOT, Requirement, load_hazards, load_requirements
from tools.trace.model import _git


def scan_tests(test_dir: Path = ROOT / "tests") -> dict[str, list[tuple[str, str]]]:
    """Static scan: requirement ID -> [(test case ID, test function)] from pytest markers."""
    links: dict[str, list[tuple[str, str]]] = {}
    for path in sorted(test_dir.rglob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef):
                continue
            reqs: list[str] = []
            tc = node.name
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    args = [a.value for a in dec.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                    if dec.func.attr == "req":
                        reqs += args
                    elif dec.func.attr == "tc" and args:
                        tc = args[0]
            for r in reqs:
                links.setdefault(r, []).append((tc, f"{path.relative_to(ROOT)}::{node.name}"))
    return links


def _requirements_at(ref: str) -> dict[str, Requirement]:
    content = _git("show", f"{ref}:requirements/srs.yaml")
    if not content:
        return {}
    return {r["id"]: Requirement(**r) for r in yaml.safe_load(content)["requirements"]}


def impact_markdown(base: str, _results: Path | None = None) -> str:
    old = _requirements_at(base)
    new = {r.id: r for r in load_requirements()}
    hazards = {h.id: h for h in load_hazards()}
    tests = scan_tests()

    changed = [rid for rid in new if rid in old and old[rid].content_hash != new[rid].content_hash]
    obsoleted = [rid for rid in new if rid in old and old[rid].is_active and not new[rid].is_active]
    added = [rid for rid in new if rid not in old]
    removed = [rid for rid in old if rid not in new]

    md = [f"## 🔍 Impact analysis (vs `{base}`)", ""]
    if not (changed or added or removed or obsoleted):
        md.append("No requirement content changed. ✅")
        return "\n".join(md)

    md.append(
        f"**{len(changed)} changed · {len(added)} added · {len(obsoleted)} obsoleted · {len(removed)} removed**\n"
    )
    for rid in obsoleted:
        r = new[rid]
        md.append(f"### ⚫ Obsoleted: {rid} — {r.title} (change request {r.change_request})")
        md.append("- Requires the change request to carry the label `approved` (CI blocks until then)")
        linked = tests.get(rid, [])
        md.append(
            f"- 🧪 {len(linked)} test(s) still linked: retire or relink them"
            if linked
            else "- 🧪 No tests still linked ✅"
        )
        md += [f"  - `{tc}` — `{fn}`" for tc, fn in linked]
        md.append("")
    for rid in changed + added:
        r = new[rid]
        md.append(f"### {'✏️ Changed' if rid in changed else '➕ Added'}: {rid} — {r.title}")
        if rid in changed:
            diff = difflib.ndiff([old[rid].text], [r.text])
            md.append("```diff")
            md += [("- " if d.startswith("-") else "+ ") + d[2:] for d in diff if d[:1] in "+-"]
            md.append("```")
        for hz in r.hazards:
            h = hazards.get(hz)
            if h:
                md.append(
                    f"- ⚠️ Hazard **{h.id}** {h.title} — initial risk {h.initial_risk}, residual {h.residual_risk}"
                )
        linked = tests.get(rid, [])
        if linked:
            md.append(f"- 🧪 **{len(linked)} linked test(s) become SUSPECT** until re-reviewed:")
            md += [f"  - `{tc}` — `{fn}`" for tc, fn in linked]
        else:
            md.append("- ❗ No linked tests — a new test case is required")
        md.append("")
    for rid in removed:
        md.append(f"### ➖ Removed: {rid} — linked tests: {len(tests.get(rid, []))} (must be retired or relinked)")
    md += [
        "### ✅ Required actions",
        "- [ ] Development: update the design / implementation",
        "- [ ] Test: update the linked tests, then `python -m tools.trace review " + " ".join(changed + added) + "`",
        "- [ ] QA: confirm all safety requirements are verified before release",
    ]
    return "\n".join(md)
