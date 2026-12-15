"""Run a narrated demo on the SIL bench:  python -m pump [scenario]

Scenarios: nominal, occlusion, air, stuck_sensor, motor_drift, watchdog, hard_limit
"""

from __future__ import annotations

import sys

from pump import __version__
from pump.alarms import AlarmEvent
from pump.bench import SilBench
from pump.controller import State

SCENARIOS = ("nominal", "occlusion", "air", "stuck_sensor", "motor_drift", "watchdog", "hard_limit")
COLOR = {"HIGH": "\033[91m", "MEDIUM": "\033[93m", "LOW": "\033[96m"}
RESET = "\033[0m"


def log(bench: SilBench, text: str) -> None:
    print(f"  t={bench.clock.now:7.2f}s  {text}")


def run(scenario: str) -> int:
    print(f"\n▶ Pump SIL bench v{__version__} — scenario: {scenario}\n")
    with SilBench() as bench:
        c = bench.controller

        def on_alarm(e: AlarmEvent) -> None:
            if e.alarm is not None and e.priority is not None:
                col = COLOR.get(e.priority.name, "")
                log(bench, f"{col}ALARM {e.kind.value:<17} {e.alarm.name} ({e.priority.name}){RESET}")

        bench.alarms.subscribe(on_alarm)
        c.program(100.0, 50.0)
        log(bench, "programmed 100.0 mL/h, VTBI 50 mL")
        c.prime()
        bench.run_until(lambda: c.primed, 10)
        log(bench, "line primed")
        c.start()
        log(bench, f"infusion started → state {c.state.name}")
        bench.run(10)
        log(bench, f"steady state: rate {c.measured_rate:.1f} mL/h, pressure {c.filtered_pressure:.1f} mmHg")

        f = bench.faults
        if scenario == "occlusion":
            f.occlusion()
        elif scenario == "air":
            f.air_bubble(80)
        elif scenario == "stuck_sensor":
            f.pressure_sensor_stuck()
        elif scenario == "motor_drift":
            f.motor_drift(1.25)
        elif scenario == "watchdog":
            f.controller_hang(1.0)
        elif scenario == "hard_limit":
            f.corrupt_rate_command(900)
        if scenario != "nominal":
            log(bench, f"⚡ fault injected: {scenario}")
        bench.run_until(lambda: c.state == State.ALARM, 30)
        bench.run(5)
        log(bench, f"final state {c.state.name}, motor output {bench.driver.output_mlh:.1f} mL/h")
        print(f"\n  CAN frames captured: {len(bench.trace)}\n")
    return 0


def main(argv: list[str]) -> int:
    scenario = argv[0] if argv else "occlusion"
    if scenario not in SCENARIOS:
        print(f"unknown scenario; choose one of: {', '.join(SCENARIOS)}")
        return 2
    return run(scenario)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
