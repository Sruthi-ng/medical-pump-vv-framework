"""Run SIL scenarios to produce waveform data for the portal (pressure, motor, alarms, CAN)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pump.alarms import AlarmEvent, EventKind
from pump.bench import SilBench


@dataclass
class Trace:
    scenario: str
    title: str
    fault_at: float
    samples: list[tuple[float, float, float, int]] = field(default_factory=list)  # t, pressure, motor, state
    events: list[tuple[float, str, str, str]] = field(default_factory=list)  # t, kind, alarm, priority
    can: list[dict[str, Any]] = field(default_factory=list)


SCENARIOS = {
    "occlusion": ("Downstream occlusion → alarm → pressure relief", {"fault": "occlusion"}),
    "air_bubble": ("Air bubble 100 µL → immediate stop", {"fault": "air_bubble", "volume_ul": 100.0}),
    "stuck_sensor": ("Pressure sensor stuck → plausibility alarm", {"fault": "pressure_sensor_stuck"}),
    "motor_drift": ("Motor 25 % fast → rate monitor alarm", {"fault": "motor_drift", "factor": 1.25}),
    "controller_hang": (
        "Controller hang → independent watchdog stop",
        {"fault": "controller_hang", "duration_s": 3.0},
    ),
    "hard_limit": (
        "Corrupted 900 mL/h command → driver hard limit",
        {"fault": "corrupt_rate_command", "rate_mlh": 900.0},
    ),
}


def run_scenario(name: str, pre_s: float = 8.0, post_s: float = 22.0) -> Trace:
    title, spec = SCENARIOS[name]
    spec = dict(spec)
    fault = str(spec.pop("fault"))
    with SilBench() as bench:
        c = bench.controller
        trace = Trace(name, title, 0.0)

        def on_event(e: AlarmEvent) -> None:
            if e.alarm is not None and e.priority is not None and e.kind in (EventKind.RAISED, EventKind.CLEARED):
                trace.events.append((e.time, e.kind.value, e.alarm.name, e.priority.name))

        bench.alarms.subscribe(on_event)
        c.program(100.0, 500.0)
        c.prime()
        bench.run_until(lambda: c.primed, 10)
        c.start()
        bench.run(5)  # settle
        t0 = bench.clock.now

        def sample() -> None:
            trace.samples.append(
                (
                    round(bench.clock.now - t0, 2),
                    bench.plant.pressure_mmhg,
                    bench.driver.output_mlh,
                    int(c.state),
                )
            )

        steps_per_sample = 10
        for i in range(round(pre_s / bench.cfg.tick_s)):
            bench.step()
            if i % steps_per_sample == 0:
                sample()
        trace.fault_at = round(bench.clock.now - t0, 2)
        bench.faults.inject(fault, **spec)
        n0 = len(bench.trace)
        for i in range(round(post_s / bench.cfg.tick_s)):
            bench.step()
            if i % steps_per_sample == 0:
                sample()
        trace.events = [(round(t - t0, 2), k, a, p) for t, k, a, p in trace.events]
        frames = bench.trace[n0:]
        alarm_frames = [f for f in frames if f.name == "PUMP_ALARM"]
        status_frames = [f for f in frames if f.name == "PUMP_STATUS"][::10][:8]
        for f in sorted(alarm_frames[:4] + status_frames, key=lambda f: f.time)[:12]:
            trace.can.append({"t": round(f.time - t0, 2), "name": f.name, "signals": f.signals})
    return trace
