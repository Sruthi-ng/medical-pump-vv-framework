"""Validate requirements and hazard analysis (first link of the traceability chain).

Checks
  * required fields and allowed values
  * unique IDs and ID prefix matches type
  * every software requirement refines an existing system requirement, and every system requirement is refined
  * every safety requirement controls at least one hazard
  * every hazard has at least one risk control, and every control exists
  * hazard <-> requirement links are bidirectional
  * residual risk is not HIGH; MEDIUM needs an ALARP / benefit-risk justification

Usage: python -m tools.validate_requirements
Exit code 1 on any error (used as a CI quality gate).
"""

from __future__ import annotations

import re
import subprocess
import sys

import yaml

from tools.reqlib import ROOT, load_hazards, load_requirements, load_system_requirements, risk_level

ALLOWED = {
    "type": {"functional", "safety", "alarm"},
    "priority": {"must", "should"},
    "verification": {"test", "analysis", "inspection"},
    "owner": {"requirements"},
    "status": {"draft", "approved", "obsolete"},
}
PREFIX = {"functional": "SRS-0", "safety": "SRS-1", "alarm": "SRS-2"}


def removed_since_baseline(current_ids: set[str]) -> tuple[str, list[str]]:
    """Requirement IDs present in the last release baseline but missing now (deletion without approval)."""
    try:
        tags = subprocess.run(
            ["git", "tag", "--list", "v*", "--sort=-v:refname"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.split()
        if not tags:
            return "", []
        old = subprocess.run(
            ["git", "show", f"{tags[0]}:requirements/srs.yaml"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "", []
    old_ids = {r["id"] for r in yaml.safe_load(old)["requirements"]}
    return tags[0], sorted(old_ids - current_ids)


def validate() -> list[str]:
    errors: list[str] = []
    reqs = load_requirements()
    hazards = load_hazards()
    systems = load_system_requirements()
    sys_ids = {s.id for s in systems}
    req_ids = [r.id for r in reqs]
    haz_ids = [h.id for h in hazards]

    for dup in {i for i in req_ids if req_ids.count(i) > 1}:
        errors.append(f"duplicate requirement ID {dup}")
    for dup in {i for i in haz_ids if haz_ids.count(i) > 1}:
        errors.append(f"duplicate hazard ID {dup}")

    for r in reqs:
        for fld, allowed in ALLOWED.items():
            if getattr(r, fld) not in allowed:
                errors.append(f"{r.id}: {fld}={getattr(r, fld)!r} not in {sorted(allowed)}")
        if not r.id.startswith(PREFIX.get(r.type, "?")):
            errors.append(f"{r.id}: ID prefix does not match type '{r.type}'")
        if not r.text.strip():
            errors.append(f"{r.id}: empty text")
        if r.parent not in sys_ids:
            errors.append(f"{r.id}: parent {r.parent or '(none)'} is not a system requirement")
        if r.status == "obsolete":
            if not re.fullmatch(r"#\d+", r.change_request):
                errors.append(f"{r.id}: obsolete requirement must reference its approved change request ('#<issue>')")
            if r.hazards:
                errors.append(f"{r.id}: obsolete requirement cannot control hazards — move the risk control first")
            continue
        if r.type == "safety" and not r.hazards:
            errors.append(f"{r.id}: safety requirement must control at least one hazard")
        for hz in r.hazards:
            if hz not in haz_ids:
                errors.append(f"{r.id}: unknown hazard {hz}")

    baseline, removed = removed_since_baseline(set(req_ids))
    for rid in removed:
        errors.append(
            f"{rid}: removed since baseline {baseline} without approval — requirements are never deleted; "
            "set status: obsolete and reference the approved change request"
        )

    for sr in systems:
        if not any(r.parent == sr.id and r.is_active for r in reqs):
            errors.append(f"{sr.id}: system requirement has no software requirement")

    for h in hazards:
        if not h.controls:
            errors.append(f"{h.id}: hazard has no risk control")
        for c in h.controls:
            if c not in req_ids:
                errors.append(f"{h.id}: control {c} is not a requirement")
            elif not next(r for r in reqs if r.id == c).is_active:
                errors.append(f"{h.id}: control {c} is obsolete — choose an active risk control")
            else:
                req = next(r for r in reqs if r.id == c)
                if h.id not in req.hazards:
                    errors.append(f"{h.id} -> {c}: link not mirrored in {c}.hazards")
        for r in reqs:
            if h.id in r.hazards and r.id not in h.controls:
                errors.append(f"{r.id} -> {h.id}: link not mirrored in {h.id}.controls")
        init = h.initial["severity"] * h.initial["probability"]
        resid = h.residual["severity"] * h.residual["probability"]
        if resid > init:
            errors.append(f"{h.id}: residual risk higher than initial risk")
        level = risk_level(h.residual["severity"], h.residual["probability"])
        if level == "HIGH":
            errors.append(f"{h.id}: residual risk HIGH is not acceptable")
        if level == "MEDIUM" and not h.benefit_risk.strip():
            errors.append(f"{h.id}: residual risk MEDIUM requires an ALARP/benefit-risk justification")
    return errors


def main() -> int:
    errors = validate()
    reqs, hazards = load_requirements(), load_hazards()
    if errors:
        print(f"❌ {len(errors)} requirement/hazard error(s):")
        for e in errors:
            print(f"  - {e}")
        return 1
    safety = sum(r.is_safety for r in reqs)
    n_sys = len(load_system_requirements())
    print(
        f"✅ {n_sys} system + {len(reqs)} software requirements ({safety} safety-relevant), "
        f"{len(hazards)} hazards — all links valid"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
