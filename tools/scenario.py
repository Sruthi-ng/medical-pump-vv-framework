"""Run one fault scenario on the SIL bench and judge it against its requirement.

Usage:  python -m tools.scenario occlusion [--out build/scenario]
Writes a markdown report (also to the GitHub job summary) and an SVG waveform.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from tools.trace.bench_data import SCENARIOS, run_scenario
from tools.trace.portal import waveform_svg

# scenario -> (requirement, expected alarm, check description, max latency after fault [s] or None)
EXPECT = {
    "occlusion": ("SRS-101", "OCCLUSION", "alarm within 5.0 s of pressure > 300 mmHg", None),
    "air_bubble": ("SRS-103", "AIR_IN_LINE", "alarm and motor stop within 1.0 s", 1.0),
    "stuck_sensor": ("SRS-104", "PRESSURE_SENSOR_FAULT", "alarm after 10 s without variation", 10.5),
    "motor_drift": ("SRS-105", "MOTOR_FAULT", "alarm after more than 5.0 s of deviation", 5.6),
    "controller_hang": ("SRS-108", "WATCHDOG", "motor stop within 0.5 s", 0.51),
    "hard_limit": ("SRS-106", "MOTOR_FAULT", "command refused, motor stopped immediately", 0.02),
}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=sorted(SCENARIOS))
    ap.add_argument("--out", default="build/scenario")
    args = ap.parse_args(argv)

    tr = run_scenario(args.scenario)
    req, alarm, check, limit = EXPECT[args.scenario]
    raised = [(t, a, p) for t, k, a, p in tr.events if k == "raised" and a == alarm]
    first = raised[0][0] - tr.fault_at if raised else None

    if args.scenario == "occlusion" and raised:
        crossing = next((t for t, p, _, _ in tr.samples if t >= tr.fault_at and p > 300), tr.fault_at)
        latency, limit = raised[0][0] - crossing, 5.0
    else:
        latency = first
    ok = latency is not None and limit is not None and latency <= limit
    stopped = all(m <= 0 for t, _, m, _ in tr.samples if raised and t > raised[0][0] + 0.1)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.scenario}.svg").write_text(
        '<?xml version="1.0"?>'
        + waveform_svg(tr)
        .replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
        .replace('class="wave dark"', 'class="wave dark" style="background:#0f2230;font-family:sans-serif"'),
        encoding="utf-8",
    )
    md = [
        f"## 🧪 Scenario `{args.scenario}` — {tr.title}",
        "",
        "| Requirement | Expected | Observed | Verdict |",
        "|---|---|---|---|",
        f"| **{req}** | {alarm}: {check} | "
        + (f"{alarm} after **{latency:.2f} s**" if latency is not None else "no alarm")
        + f" · motor {'stopped' if stopped else 'NOT stopped'} | {'✅ PASS' if ok and stopped else '❌ FAIL'} |",
        "",
        "### Alarm timeline (seconds after fault injection)",
        "```",
        *[f"{t - tr.fault_at:+7.2f}s  {k:<8} {a} ({p})" for t, k, a, p in tr.events],
        "```",
        "### CAN trace excerpt",
        "```",
        *[
            f"{f['t']:7.2f}s  {f['name']:<12} "
            + " ".join(f"{k}={int(v) if v == int(v) else v}" for k, v in f["signals"].items())
            for f in tr.can
        ],
        "```",
        f"Waveform: `{out / (args.scenario + '.svg')}` (download the **scenario** artifact).",
    ]
    text = "\n".join(md)
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    (out / f"{args.scenario}.md").write_text(text, encoding="utf-8")
    return 0 if ok and stopped else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
