"""SIL adapter — drives the simulated pump over its virtual CAN bus."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pump.alarms import PRIORITY, AlarmEvent, AlarmId
from pump.bench import SilBench
from pump.can_interface import Command, Frame
from pump.controller import Error
from tests.adapters.base import BenchAdapter


class SilAdapter(BenchAdapter):
    """Every action and measurement is recorded in ``log`` — the test's actual-result evidence."""

    instances: list[SilAdapter] = []

    def __init__(self, notifier: Callable[[AlarmEvent], None] | None = None, seed: int = 42) -> None:
        self.bench = SilBench(seed=seed, notifier=notifier)
        self.log: list[str] = []
        self._quiet = False
        self.bench.alarms.subscribe(self._on_alarm)
        SilAdapter.instances.append(self)
        self.bench.run(0.1)  # first status frame
        self._log("bench powered, pump in IDLE")

    def _log(self, text: str) -> None:
        if not self._quiet and len(self.log) < 80:
            self.log.append(f"t={self.bench.clock.now:7.2f}s  {text}")

    def _on_alarm(self, event: AlarmEvent) -> None:
        if event.alarm is not None and event.priority is not None and event.kind.value in ("raised", "cleared"):
            self._log(f"ALARM {event.alarm.name} ({event.priority.name}) {event.kind.value}")

    # ---------------------------------------------------------- time
    @property
    def now(self) -> float:
        return self.bench.clock.now

    def run(self, seconds: float) -> None:
        self.bench.run(seconds)
        self._log(f"ran {seconds:g} s")

    def run_until(self, condition: Callable[[], bool], timeout_s: float) -> float | None:
        def quiet_condition() -> bool:
            self._quiet = True
            try:
                return condition()
            finally:
                self._quiet = False

        elapsed = self.bench.run_until(quiet_condition, timeout_s)
        outcome = f"met after {elapsed:.2f} s" if elapsed is not None else f"NOT met within {timeout_s:g} s"
        self._log(f"waited for condition: {outcome}")
        return elapsed

    # ---------------------------------------------------------- commands
    def _await_status(self) -> Error:
        """Wait for the next status frame after a command and return its LastError."""
        count = len(self.frames("PUMP_STATUS"))
        self.bench.run_until(lambda: len(self.frames("PUMP_STATUS")) > count, 0.5)
        return Error(int(self.status()["LastError"]))

    def sync(self) -> None:
        self._await_status()

    def program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Error:
        self.bench.send_command(Command.PROGRAM, Rate=rate_mlh, Vtbi=vtbi_ml, Confirm=int(confirm))
        result = self._await_status()
        self._log(
            f"CAN PUMP_CMD PROGRAM rate={rate_mlh:g} mL/h vtbi={vtbi_ml:g} mL confirm={int(confirm)} -> {result.name}"
        )
        return result

    def command(self, name: str) -> Error:
        self.bench.send_command(Command[name.upper()])
        result = self._await_status()
        self._log(f"CAN PUMP_CMD {name.upper()} -> {result.name}, state {self.state.name}")
        return result

    def ui_program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Error:
        result = self.bench.controller.program(rate_mlh, vtbi_ml, confirm).error
        self._log(f"UI program rate={rate_mlh:g} mL/h vtbi={vtbi_ml:g} mL -> {result.name}")
        return result

    # ---------------------------------------------------------- observation
    def status(self) -> dict[str, float]:
        for frame in reversed(self.bench.trace):
            if frame.name == "PUMP_STATUS":
                return frame.signals
        raise AssertionError("no PUMP_STATUS frame received")

    def frames(self, name: str | None = None) -> list[Frame]:
        return [f for f in self.bench.trace if name is None or f.name == name]

    def active_alarms(self) -> set[AlarmId]:
        """Reconstructed from PUMP_ALARM frames, as a CAN tester would."""
        active: dict[int, bool] = {}
        for f in self.frames("PUMP_ALARM"):
            active[int(f.signals["AlarmId"])] = bool(f.signals["Active"])
        return {AlarmId(a) for a, on in active.items() if on}

    def highest_alarm(self) -> AlarmId | None:
        alarm = self.bench.alarms.highest()  # what the display shows
        return alarm.id if alarm else None

    def audible(self) -> bool:
        return self.bench.alarms.audible

    # ---------------------------------------------------------- measurement
    def measure_delivered_ml(self) -> float:
        value = self.bench.plant.delivered_ml
        self._log(f"measured delivered volume = {value:.3f} mL")
        return value

    def measure_pressure(self) -> float:
        value = self.bench.plant.pressure_mmhg
        self._log(f"measured line pressure = {value:.1f} mmHg")
        return value

    def motor_output(self) -> float:
        value = self.bench.driver.output_mlh
        self._log(f"measured motor output = {value:.1f} mL/h")
        return value

    def set_reservoir(self, volume_ml: float) -> None:
        self.bench.plant.reservoir_ml = volume_ml
        self._log(f"reservoir set to {volume_ml:g} mL")

    # ---------------------------------------------------------- faults
    def inject(self, fault: str, **kwargs: Any) -> None:
        self.bench.faults.inject(fault, **kwargs)
        detail = ", ".join(f"{k}={v}" for k, v in kwargs.items())
        self._log(f"FAULT injected: {fault}{' (' + detail + ')' if detail else ''}")

    def close(self) -> None:
        self.bench.close()


def alarm_priority(alarm: AlarmId) -> int:
    return int(PRIORITY[alarm])
