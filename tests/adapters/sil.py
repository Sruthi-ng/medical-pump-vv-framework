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
    def __init__(self, notifier: Callable[[AlarmEvent], None] | None = None, seed: int = 42) -> None:
        self.bench = SilBench(seed=seed, notifier=notifier)
        self.bench.run(0.1)  # first status frame

    # ---------------------------------------------------------- time
    @property
    def now(self) -> float:
        return self.bench.clock.now

    def run(self, seconds: float) -> None:
        self.bench.run(seconds)

    def run_until(self, condition: Callable[[], bool], timeout_s: float) -> float | None:
        return self.bench.run_until(condition, timeout_s)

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
        return self._await_status()

    def command(self, name: str) -> Error:
        self.bench.send_command(Command[name.upper()])
        return self._await_status()

    def ui_program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Error:
        return self.bench.controller.program(rate_mlh, vtbi_ml, confirm).error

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
        return self.bench.plant.delivered_ml

    def measure_pressure(self) -> float:
        return self.bench.plant.pressure_mmhg

    def motor_output(self) -> float:
        return self.bench.driver.output_mlh

    def set_reservoir(self, volume_ml: float) -> None:
        self.bench.plant.reservoir_ml = volume_ml

    # ---------------------------------------------------------- faults
    def inject(self, fault: str, **kwargs: Any) -> None:
        self.bench.faults.inject(fault, **kwargs)

    def close(self) -> None:
        self.bench.close()


def alarm_priority(alarm: AlarmId) -> int:
    return int(PRIORITY[alarm])
