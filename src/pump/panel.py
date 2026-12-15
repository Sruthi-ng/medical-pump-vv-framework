"""Session API for the interactive bench panel (manual testing, CANoe-panel style).

The panel drives the SIL bench like a test engineer at a rig: it switches bench power, sends
PUMP_CMD frames, injects faults, and reads the display from PUMP_STATUS / PUMP_ALARM frames.
Every action and alarm is logged with simulated time, so a manual session can be exported as
test evidence.
"""

from __future__ import annotations

import json
from typing import Any

from pump import __version__
from pump.alarms import AlarmEvent, EventKind
from pump.bench import SilBench
from pump.can_interface import Command
from pump.controller import Error, State


class PanelSession:
    def __init__(self) -> None:
        self.bench: SilBench | None = None
        self.log: list[dict[str, Any]] = []
        self._cursor = 0
        self._t_offset = 0.0  # keeps session time running across power cycles

    # ------------------------------------------------------------- helpers
    @property
    def now(self) -> float:
        return round(self._t_offset + (self.bench.clock.now if self.bench else 0.0), 2)

    def _record(self, kind: str, text: str) -> None:
        self.log.append({"t": self.now, "kind": kind, "text": text})

    def _on_alarm(self, event: AlarmEvent) -> None:
        if event.alarm is not None and event.priority is not None and event.kind != EventKind.ACKNOWLEDGED:
            self._record("alarm", f"{event.alarm.name} ({event.priority.name}) {event.kind.value}")
        elif event.kind in (EventKind.SILENCED, EventKind.REANNUNCIATED):
            self._record("alarm", f"audio {event.kind.value}")

    # ------------------------------------------------------------- bench power (KL30)
    def power(self, on: bool) -> None:
        if on and self.bench is None:
            self.bench = SilBench()
            self.bench.alarms.subscribe(self._on_alarm)
            self._cursor = 0
            self._record("power", "bench power ON: pump boots to IDLE")
        elif not on and self.bench is not None:
            self._record("power", "bench power OFF")
            self._t_offset += self.bench.clock.now
            self.bench.close()
            self.bench = None

    # ------------------------------------------------------------- commands (PUMP_CMD)
    def command(self, name: str, rate: float = 0.0, vtbi: float = 0.0, confirm: bool = False) -> None:
        if self.bench is None:
            return
        cmd = Command[name.upper()]
        if cmd == Command.PROGRAM:
            self.bench.send_command(cmd, Rate=rate, Vtbi=vtbi, Confirm=int(confirm))
            self._record("command", f"PROGRAM rate={rate} mL/h vtbi={vtbi} mL confirm={int(confirm)}")
        else:
            self.bench.send_command(cmd)
            self._record("command", cmd.name)

    # ------------------------------------------------------------- fault insertion
    def fault(self, name: str, value: float = 0.0) -> None:
        if self.bench is None:
            return
        f, plant = self.bench.faults, self.bench.plant.faults
        if name == "occlusion_on":
            f.occlusion(True)
        elif name == "occlusion_off":
            f.occlusion(False)
        elif name == "air_bubble":
            f.air_bubble(value)
        elif name == "sensor_stuck":
            f.pressure_sensor_stuck()
        elif name == "sensor_ok":
            plant.pressure_stuck_at = None
        elif name == "motor_drift":
            f.motor_drift(value)
        elif name == "controller_hang":
            f.controller_hang(value)
        elif name == "corrupt_command":
            f.corrupt_rate_command(value)
        elif name == "reservoir":
            self.bench.plant.reservoir_ml = value
        else:
            return
        self._record("fault", f"{name} {value:g}" if value else name)

    # ------------------------------------------------------------- simulation
    def step(self, seconds: float) -> str:
        """Advance the bench and return the panel snapshot (JSON)."""
        if self.bench is None:
            return json.dumps({"power": False, "t": self.now, "log": self.log[-12:]})
        b = self.bench
        b.run(max(seconds, b.cfg.tick_s))
        frames = b.trace[self._cursor :]
        self._cursor = len(b.trace)
        status = next((f.signals for f in reversed(b.trace) if f.name == "PUMP_STATUS"), None)
        alarms = [{"name": a.id.name, "priority": a.priority.name, "id": int(a.id)} for a in b.alarms.active]
        snap = {
            "power": True,
            "version": __version__,
            "t": self.now,
            "display": {
                "state": State(int(status["State"])).name if status else "BOOT",
                "error": Error(int(status["LastError"])).name if status else "NONE",
                "rate": status["Rate"] if status else 0.0,
                "volume": status["VolumeInfused"] if status else 0.0,
                "pressure": status["Pressure"] if status else 0.0,
            },
            "alarms": alarms,
            "audible": b.alarms.audible,
            "silenced": b.alarms.silenced,
            "instruments": {
                "line_pressure": round(b.plant.pressure_mmhg, 1),
                "motor_output": round(b.driver.output_mlh, 1),
                "delivered_ml": round(b.plant.delivered_ml, 3),
                "reservoir_ml": round(b.plant.reservoir_ml, 2),
            },
            "faults": {
                "occlusion": b.plant.faults.occluded,
                "sensor_stuck": b.plant.faults.pressure_stuck_at is not None,
                "motor_drift": b.plant.faults.motor_drift_factor,
            },
            "frames": [
                {"t": round(self._t_offset + fr.time, 2), "name": fr.name, "signals": fr.signals}
                for fr in frames
                if fr.name == "PUMP_ALARM"
            ]
            + [
                {"t": round(self._t_offset + fr.time, 2), "name": fr.name, "signals": fr.signals}
                for fr in frames
                if fr.name == "PUMP_STATUS"
            ][-5:],
            "log": self.log[-12:],
        }
        return json.dumps(snap)

    def export_log(self) -> str:
        return json.dumps(
            {
                "bench": "pump SIL bench panel",
                "software_version": __version__,
                "session_time_s": self.now,
                "entries": self.log,
            },
            indent=2,
        )
