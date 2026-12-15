# 📘 Project Bible — Medical Pump Controller: Automated V&V Framework

> **This document is the single source of truth for this project.**
> Every phase is planned from it, built against it and verified against it.
> If something is not in the Bible, it is not done without first updating the Bible.
> Changes are requested by the customer (Sruthi) and logged in §11 *Change log*.

| Item | Value |
|---|---|
| Repository | `Sruthi-ng/medical-pump-vv-framework` (public) |
| Customer / owner | Sruthi (V&V / Test Engineer) |
| Builder | Claude (AI assistant), working autonomously against this Bible |
| Bible version | 1.8 — 2026-12-15 |
| Status | Phase 14 in progress (see §10) |

---

## 1. Purpose

Build a **portfolio-grade, software-in-the-loop (SIL) V&V toolchain** for a simulated medical infusion pump that:

1. Shows recruiters a **complete regulated V&V lifecycle** — risk → requirements → design → tests → traceability → defects → releases — not just a script.
2. Runs **without hardware**, mirroring a dSPACE HIL + Vector CANoe + DOORS/Polarion + Jira toolchain using **free tools only**.
3. Is **used weekly** as a living project: requirement changes, defects and regressions flow through it.
4. Proves the customer's core message: **AI and automation reduce manual effort** — the customer directs, the toolchain executes.

## 2. Customer requirements (CR) — what "done right" means

These are the acceptance criteria for the whole project. Every phase traces to them (§6).

| ID | Customer requirement | Verified by |
|---|---|---|
| **CR-01** | Demonstrate a full regulated V&V lifecycle (risk, requirements, tests, traceability, defects, releases, change control) | Portal shows every link end-to-end |
| **CR-02** | No hardware: SIL plant model + virtual CAN bus, with a HIL-ready adapter layer | Tests run in CI with no device |
| **CR-03** | Free tools only (GitHub Free, Actions, Pages, Codespaces quota, open-source Python libs) | No paid service or credentials in repo |
| **CR-04** | **Minimal manual work for the customer** — automate everything possible; list every unavoidable manual action explicitly | §7 automation inventory |
| **CR-05** | Visually clear: colour-coded diagrams, badges, animated banner, screenshots, GIF, portal pages | README + portal review |
| **CR-06** | Requirement 360° view: linked hazard, tests, automation status, result history per software version, issues, change history | Portal requirement pages |
| **CR-07** | Dashboard: coverage, pass rate, open defects, risk heat map, trend per version | Portal dashboard |
| **CR-08** | Multi-team process visible: requirements, development, test, QA ownership and review | CODEOWNERS, labels, issue forms |
| **CR-09** | Change control: suspect links, impact analysis, re-verification | Lifecycle demo (Phase 7) |
| **CR-10** | Defect loop: auto-raise on test failure, link to requirement + version, auto-close on fix | Lifecycle demo (Phase 7) |
| **CR-11** | Living project: weekly scheduled regression, "Run scenario" fault button, Codespaces hands-on | Workflows present and green |
| **CR-12** | Real-world mapping: explain how each part scales to a real device project | Portal "Real-world mapping" page + README |
| **CR-13** | Honest claims: *"modelled on"* standards, never *"compliant with"* | Text review of README/portal/docs |
| **CR-14** | Every phase: explained before building, summarised after, with one interview talking point | Phase reports in chat |
| **CR-15** | All project text in English | Text review |
| **CR-16** | Interactive bench panel (CANoe-panel style) for manual testing: power, program, commands, fault injection, live display, live signals, decoded CAN trace; runs the real pump code in the browser; session log export as manual test evidence | Portal *Bench panel* page works in a browser |
| **CR-18** | DOORS-like requirements module: folder tree (system requirements, software requirements by type, risk analysis, test specification); object pages with attributes (status, review, verification, owner, last change), clickable parent links (system requirement, hazard) and child links (test cases), each coloured by verification status | Portal *Requirements* module |
| **CR-19** | Test case specifications: preconditions, numbered steps with expected results, actual result (verdict + automatically recorded execution log + failure message), result history per version, link back to requirements | Portal test case pages |
| **CR-20** | DOORS-style single object box: upstream links on top, object ID and title in the middle, downstream links below, then the object text, attributes and evidence, all in one card. Test cases written as realistic specifications: description, bench preconditions, test data, numbered steps with DBC signal names, values and tolerances | Portal object pages; test specs |
| **CR-21** | Clearer DOORS-like navigation: expandable tree (+ / −) down to individual objects, links shown with direction and link type (satisfies, mitigates, verified by, implemented by) and a links table, object details split into tabs (essentials first; results, logs, history on demand) | Portal module pages |
| **CR-22** | One consistent ALM-style portal: navigation grouped by tool role; test runs, work items (defects / change requests) and release baselines viewable as object pages inside the portal; hazards merged into the requirements module; automation script shown in the portal (no GitHub detour); GitHub only for actions, marked ↗ | Portal navigation and pages |
| **CR-23** | Change control: (a) any requirement change, however made, raises a "Verification needed" work item for the test team and is highlighted until re-reviewed and passing, then auto-closes; (b) requirements are never deleted directly: they become *obsolete* with a reference to a change request approved by a person (label `approved`); CI blocks unapproved removal, orphan tests and hazards controlled by obsolete requirements | Live examples A (SRS-103) and B (SRS-006) |
| **CR-17** | DOORS-like use without YAML: every requirement page has "Request a change" and "Report a defect" buttons opening pre-filled issue forms | Buttons open the right forms |

## 3. System overview

```
┌─────────────────┐  CAN commands  ┌──────────────────┐
│ Pump Controller │───────────────▶│   Plant Model    │  motor, line pressure,
│  (DUT: state    │◀───────────────│ (simulated HW)   │  air sensor, reservoir,
│   machine)      │  CAN sensor    └────────▲─────────┘  sensor noise
└────────┬────────┘  frames                 │
         │ alarms                   ┌───────┴──────────┐
         ▼                          │  Fault Injector  │  occlusion, air, stuck/
   Alarm Manager ──▶ SNS (moto)     └──────────────────┘  drifting sensor, motor drift
         ▲
   Test bench (pytest, via SIL/HIL adapter)
         │
         ▼
   Traceability engine ──▶ V&V portal (GitHub Pages) + CI quality gates
```

**Key design decisions** (each is an interview talking point):

| Decision | Why |
|---|---|
| Simulated **virtual clock**, not wall-clock time | Deterministic, fast tests; timing requirements ("alarm ≤ 3 s") testable exactly |
| Controller talks to plant over a **virtual CAN bus** (python-can + DBC via cantools) | Mirrors a real ECU; same test code could run on Vector hardware |
| **Adapter layer** between tests and bench (`SilAdapter`; `HilAdapter` stub) | Tests never touch the simulator directly → swap SIL for dSPACE via ASAM XIL |
| Requirements and hazards as **YAML in Git** | Reviewable, diffable, baselined by release tags (DOORS/Polarion equivalent) |
| Tests linked by `@pytest.mark.req("SRS-xxx")` | Machine-readable traceability, no manual matrix |
| **moto** for AWS SNS | Tests the cloud alarm path with zero cost and no credentials |
| Static portal generated by CI | Free hosting on GitHub Pages; no server or database |

## 4. Standards mirrored ("modelled on", not compliant)

| Standard | Where it shows up |
|---|---|
| ISO 14971 | Hazard analysis, 5×5 risk matrix, risk controls → safety requirements, residual risk |
| IEC 62304 | Lifecycle mapping: requirements, architecture, unit/integration/system verification, problem resolution, configuration management |
| IEC 60601-1-8 / IEC 60601-2-24 | Alarm priorities (high/medium/low), occlusion and air-in-line alarm behaviour, alarm re-escalation |
| ISO 13485 | Document control: versioned docs, reviews, records |
| ISO 26262 / ASPICE | Cross-domain analogy only (requirements-based testing, bidirectional traceability, SWE.4–SWE.6) |

## 5. Toolchain mapping (real job → this project)

| Real project | This project |
|---|---|
| DOORS / Polarion | `requirements/*.yaml` + release tags as baselines |
| dSPACE HIL rig | Python plant model (SIL) behind adapter; ASAM XIL in real life |
| Vector CANoe / CANalyzer | python-can virtual bus + DBC (cantools); CAN trace logs |
| Jira / Polarion work items | GitHub Issues + issue forms + labels |
| Team ownership / review | CODEOWNERS (`@Sruthi-ng` acting per team; simulated) |
| Jenkins / test rack | GitHub Actions |
| Test reports / V&V report | Generated HTML portal + V&V summary per release |
| DOORS suspect links | Requirement hash vs. test-reviewed hash → "suspect" |

## 6. Phases

Each phase: **Plan → Build → Self-verify (exit criteria) → Push → Report**. A phase is closed only when every exit criterion passes. Claude never pushes a red build.

### Phase 1 — Repository ✅
- Customer created the empty public repo; Claude attached and cloned it.

### Phase 2 — Foundations: risk, requirements, process (CR-01, 08, 13)
- `requirements/hazards.yaml`: ~8 hazards (HAZ-01…08) with cause, harm, severity S1–S5, probability P1–P5, initial risk, risk controls (→ SRS IDs), residual risk.
- `requirements/srs.yaml`: ~25 requirements — `SRS-0xx` functional, `SRS-1xx` safety (each with `hazards:`), `SRS-2xx` alarms; fields: id, title, text, type, priority, verification method, owner team, status.
- `tools/validate_requirements.py`: schema check; every hazard has ≥1 control; every control ID exists; every safety requirement links a hazard; unique IDs.
- Process files: `CODEOWNERS`, issue forms (Defect, Change Request, Test Failure), PR template, label definitions (`labels.yml`).
- Project skeleton: `pyproject.toml`, `.gitignore`, `LICENSE` (MIT), `CLAUDE.md`, minimal CI running the validator.
- **Exit:** validator passes; CI green.

### Phase 3 — Device under test (CR-02)
- `src/pump/`: virtual clock, plant model (motor, pressure, air sensor, reservoir, noise), controller state machine (Idle → Priming → Infusing → Paused → Alarm → Stopped), alarm manager (priorities, silence + re-escalation), fault injector, CAN layer (`pump.dbc`).
- **Exit:** smoke simulation runs; ruff + mypy clean.

### Phase 4 — Test suite (CR-01, 02)
- `tests/` by level: functional, boundary (BVA), negative, fault-injection, timing, CAN interface; adapter layer (`SilAdapter`, `HilAdapter` stub).
- Every test carries `@pytest.mark.req(...)`; every SRS has ≥1 test.
- **Exit:** all tests pass; coverage ≥ 90 %; 100 % of safety requirements covered.

### Phase 5 — Traceability engine and portal (CR-06, 07, 12)
- `tools/trace/`: collect requirements, hazards, tests, results (JUnit XML), issues (GitHub API in CI), git history → model.
- Suspect-link detection (requirement content hash vs. last reviewed hash).
- Portal pages: Dashboard, Requirements list, Requirement 360°, Hazards (heat map), Test runs (test × version matrix), Defects, Releases, Lifecycle timeline, Real-world mapping.
- Result history persisted per version/run on a `vv-history` branch.
- **Exit:** portal builds locally; screenshots look correct.

### Phase 6 — CI/CD and automation (CR-04, 09, 10, 11)
- `ci.yml` — every push: requirements gate, lint/types, SIL tests (coverage ≥ 90 %), traceability gate.
  On `main`, release tags and the Monday schedule additionally: defect sync (`tools/defects.py`),
  run recorded on the `vv-history` branch, portal built and deployed to GitHub Pages.
  Weekly report (`tools/weekly.py`) on schedule, or on demand with `[weekly-report]` in a commit message.
- `ops.yml` — **issues-as-code**: request files in `ops/requests/*.yml` become GitHub issues (idempotent);
  labels synced from `.github/labels.yml`. Lets automation that can only push to Git raise change requests.
- `impact.yml` — branch `cr/<issue>-<topic>` or a PR touching requirements → impact analysis comment on the
  issue/PR and `status:suspect` label.
- `scenario.yml` — "Run scenario" button (fault dropdown) → verdict against the requirement + waveform artifact.
- **Release job (in `ci.yml`)** — a push to `main` whose `pump.__version__` has no release yet is a
  *release candidate*: its run is recorded under that version, then the release gate runs
  (`check --release`: no failures, no suspect requirement). Pass → CI creates the tag and the GitHub release
  with the V&V summary as notes. Fail → no tag, "not releasable". Nobody pushes tags by hand.
- `.devcontainer/` for Codespaces.
- **Exit:** all workflows green on GitHub; portal live (after customer action M2).

### Phase 7 — Lifecycle demo: real history (CR-09, 10)
1. Version 1.0.0 on `main` → CI releases **v1.0.0** with the V&V summary.
2. Change request raised as issue via `ops/requests/CR-001.yml`: tighten SRS-101 occlusion alarm 5.0 s → 3.0 s.
3. Branch `cr/<n>-occlusion-3s` changes SRS-101 → impact comment, linked tests **suspect**.
4. Development + test update on the branch (detection debounce, test limit 3.0 s, `trace review SRS-101`),
   version 1.1.0, merged to `main` (release candidate **v1.1.0**). The refactor carries a seeded regression in the
   pressure plausibility check → CI fails → **defect auto-raised**, release gate blocks v1.1.0 (not releasable).
   *Documented exception to rule §9.3: this one red build on `main` is deliberate, to demonstrate the gate.*
5. Fix with `Fixes #<defect>` → **v1.1.1**: CI green, defect auto-closed, release published.
- **Exit:** portal requirement, releases and lifecycle pages show the full story.

### Phase 9 — Interactive bench panel and requirement actions (CR-16, CR-17)
- `panel.html` in the portal: Pyodide (Python in the browser, free CDN) runs `pump` unchanged; commands are sent as
  PUMP_CMD frames, display and trace come from PUMP_STATUS / PUMP_ALARM frames decoded with `pump.dbc`.
- Browser fallback for the CAN layer (`pump/canlite.py`): minimal DBC codec + in-memory bus, used only where
  `cantools` / `python-can` cannot load. A parity test proves it encodes/decodes identically to `cantools` (tool qualification).
- Bench power switch (KL30-style), speed 1×/5×/20×, session log export (JSON) as manual test evidence.
- "Request a change" / "Report a defect" buttons on each requirement page.
- **Exit:** panel verified in a headless browser (power on → infuse → occlusion → alarm → acknowledge); all CI gates green.

### Phase 10 — DOORS-like requirements module and test specifications (CR-18, CR-19)
- New level **system requirements** (`requirements/sys.yaml`, SYS-01…06) as parents of the SRS (V-model: system → software → test).
  Validator: every SRS has an existing parent; every system requirement has children.
- Test specifications written in each test's docstring (Preconditions / Steps `action | expected`), so spec and automation
  cannot drift apart. The bench adapter records every action and measurement during execution → **actual result log**.
- Portal: module tree + folder grids + object pages (SYS, SRS, HAZ, TC) with link status colours; review status derived from
  suspect links (changed requirement → "review pending").
- **Exit:** every system-level test has a structured spec; all object pages render; all CI gates green.

### Phase 11 — Object box layout and realistic test specifications (CR-20)
- Object pages (SYS, SRS, HAZ, TC) rebuilt as one object box: parents → ID/title → children → text → attributes → evidence.
  Test cases list all upstream documents (SRS, SYS, HAZ); the automation script is the downstream link.
- All 42 system-level test specifications rewritten: Description, Preconditions (bench, instruments), Test data, Steps with
  `PUMP_CMD` / `PUMP_STATUS` / `PUMP_ALARM` signal values and tolerances, fault-insertion actions, instrument readings.
  Values only from what the bench really has (mL/h, mmHg, µL, s) — no invented signals.
- **Exit:** every test spec has description, preconditions and steps with signal names; pages render; CI green.

### Phase 12 — Expandable tree, typed links and tabbed object views (CR-21)
- Tree: native expand/collapse (+ / −) per folder, objects listed with status dot; current object's path opened and highlighted;
  expansion state remembered per browser.
- Link rows labelled by direction and type; "Links" tab = link table (direction, type, object, title, status).
- Tabs: SRS (Requirement · Links · Verification · History and issues), TC (Specification · Actual result · Links · History),
  SYS / HAZ (Overview · Links). Without JavaScript all sections remain visible.
- **Exit:** pages verified in a headless browser (tree toggles, tabs switch); CI green.

### Phase 13 — Consistent ALM portal (CR-22)
- Sidebar groups: Overview · Requirements (DOORS-style) · Test management (Polarion-style: test runs, release baselines) ·
  Work items (Jira-style: defects, change requests) · Audit trail · Bench.
- Test case page: **Automation** tab with the test function source; "implemented by" links to it.
- Test runs: run list → run page with every test case result (linked to TC pages).
- Work items: issue pages rendered in the portal (body + automation comments, sanitised), linked requirements as chips.
- Releases: baseline page per release with verdict, results and requirement changes since the previous baseline.
- Hazards page merged into *Risk analysis* (heat maps there); Lifecycle renamed *Audit trail*, links internal.
- **Exit:** no portal page links to GitHub except actions and CI evidence (↗); pages verified headless; CI green.

### Phase 14 — Change control: verification-needed notification and approved deletion (CR-23)
- `tools/suspects.py` (CI, main): one "Verification needed" issue per suspect requirement (impact analysis inside,
  labels `type:verification`, `team:test`, `auto`); closed automatically once reviewed and all linked tests pass.
- Requirement status `obsolete` + `change_request: "#n"`; validator: removal vs. last release baseline is an error,
  obsolete needs a CR reference, hazards may not be controlled by obsolete requirements.
- `tools/approvals.py` (CI): every obsolete requirement's CR must carry the label `approved` (set by a person = CCB).
- Trace gate: tests linked to obsolete or unknown requirements fail ("orphan test").
- Portal: obsolete shown struck through with its CR; dashboard banner for requirements needing verification.
- Examples: A = SRS-103 changed directly on main (50 → 40 µL); B = unapproved deletion of SRS-006 blocked, then
  CR "merge SRS-006 into SRS-005" approved by the customer (the one manual approval) and applied.
- **Exit:** both examples visible end-to-end in issues and portal; CI green at the end.

### Phase 8 — Visual README (CR-05, 12, 13)
- Animated SVG banner, live badges, Mermaid architecture/state/traceability diagrams (colour-coded), risk heat map, auto-captured portal screenshots, test-run GIF, GitHub callouts, real-world mapping, quick start, interview-ready "How it works".
- **Exit:** README renders correctly on GitHub; every claim honest (CR-13).

## 7. Automation inventory

### Customer's manual actions (complete list)
| # | Action | When | Status |
|---|---|---|---|
| M1 | Create empty repo | Phase 1 | ✅ done |
| M2 | Settings → Pages → Source: **GitHub Actions** (1 click) | Phase 6 | ✅ done |
| M3 | Optional: Codespaces / reviewing results / raising issues by choice | Ongoing | optional |

Claude's GitHub API access from its workspace is limited to git push. Labels, issues and Pages content are therefore created **by workflows** (GITHUB_TOKEN), not by hand.

### Fully automated
Writing all code/docs/tests · running and fixing tests until green · README visuals regenerated from real output (`python -m tools.readme_assets`) · requirement validation · traceability matrix · suspect links · impact analysis comments · defect raise/close · weekly regression + summary · fault scenarios · coverage and quality gates · portal build + deploy · release V&V summary · screenshots, GIF, badges.

## 8. Weekly operating loop (after Phase 8)

| Event | Customer does | System does |
|---|---|---|
| Manual / exploratory test | Opens the portal *Bench panel* | Real pump code runs in the browser; session log exported as evidence |
| Monday | nothing | Regression run → history → portal refresh → summary issue (GitHub email) |
| Requirement changes | Tells Claude in chat, or edits YAML on GitHub | PR → impact comment → suspect tests → re-run → portal |
| Issue found | Fills Defect form (requirement dropdown) | Labels, links to requirement page |
| Test fails | nothing | Defect auto-raised; auto-closed when fix passes |
| Practice | "Run scenario" button | Fault injected, tests run, results shown |

## 9. Working rules for Claude (process discipline)

1. **Read this Bible before every phase and every change.** Work only within it.
2. Before each phase: post a short plan (what, why) in chat. After: summary, links, one interview talking point (CR-14).
3. Verify every exit criterion before pushing. Never push a red build.
4. Proceed phase to phase **without waiting** for the customer, unless blocked (missing access, a decision only the customer can make, or a conflict with this Bible).
5. Any customer change → update this Bible first (§11), then implement.
6. Honest wording only (CR-13). Free tools only (CR-03). English only (CR-15).
7. Conventional commits (`feat:`, `test:`, `docs:`, `ci:`, `fix:`), referencing requirement/issue IDs where relevant.
8. Keep §10 status current at the end of every phase.

## 10. Phase status

| Phase | Status | Date |
|---|---|---|
| 1 Repository | ✅ Done | 2026-12-15 |
| 2 Foundations | ✅ Done | 2026-12-15 |
| 3 Device under test | ✅ Done | 2026-12-15 |
| 4 Test suite | ✅ Done (78→79 tests, 97 % coverage, 1 DUT bug found) | 2026-12-15 |
| 5 Traceability and portal | ✅ Done (1 DUT bug found in review) | 2026-12-15 |
| 6 CI/CD and automation | ✅ Done (Pages enabled by customer, M2) | 2026-12-15 |
| 7 Lifecycle demo | ✅ Done: v1.0.0 → CR #2 → v1.1.0 blocked, defect #3 → v1.1.1 released, #3 auto-closed | 2026-12-15 |
| 8 Visual README | ✅ Done | 2026-12-15 |
| 14 Change control (notify, approve) | ⏳ In progress | |
| 13 Consistent ALM portal | ✅ Done (0 unmarked GitHub links; work items, runs, baselines in portal) | 2026-12-15 |
| 12 Tree, typed links, tabs | ✅ Done (verified headless: tree path opens, tabs switch, expand/collapse all) | 2026-12-15 |
| 11 Object box layout and realistic test specs | ✅ Done (42 specs with DBC signals) | 2026-12-15 |
| 10 Requirements module and test specs | ✅ Done (6 SYS, 42 specified test cases, execution logs) | 2026-12-15 |
| 9 Bench panel and requirement actions | ✅ Done (verified headless: power → infuse → occlusion → silence → ack) | 2026-12-15 |

## 11. Change log

| Version | Date | Change | Requested by |
|---|---|---|---|
| 1.0 | 2026-12-15 | Initial Bible: scope, CRs, phases, automation, rules | Sruthi |
| 1.8 | 2026-12-15 | CR-23 change control: verification-needed notification, approved deletion; Phase 14 | Sruthi |
| 1.7 | 2026-12-15 | CR-22 consistent ALM portal, Phase 13 | Sruthi |
| 1.6 | 2026-12-15 | CR-21 expandable tree, typed links, tabbed views, Phase 12 | Sruthi |
| 1.5 | 2026-12-15 | CR-20 single object box, realistic test specifications, Phase 11 | Sruthi |
| 1.4 | 2026-12-15 | CR-18 DOORS-like module with system requirement level, CR-19 test case specifications, Phase 10 | Sruthi |
| 1.3 | 2026-12-15 | CR-16 interactive bench panel, CR-17 requirement action buttons, Phase 9 | Sruthi |
| 1.2 | 2026-12-15 | Releases cut by CI on version change instead of hand-pushed tags (Claude's Git access cannot push tags; also a stricter process) | Claude |
| 1.1 | 2026-12-15 | Detailed Phase 6/7 design: issues-as-code, impact on `cr/*` branches, weekly trigger, release gate, deliberate red build in the demo | Claude (design detail within existing CRs) |
