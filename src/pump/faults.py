"""Fault injector — the 'failure insertion unit' of the SIL bench.

On a HIL rig these faults are injected by hardware (pinch valve, air injector,
sensor simulator, CAN disturbance). Here they act on the plant model.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pump.bench import SilBench


class Fault(StrEnum):
    OCCLUSION = "occlusion"
    AIR_BUBBLE = "air_bubble"
    PRESSURE_SENSOR_STUCK = "pressure_sensor_stuck"
    MOTOR_DRIFT = "motor_drift"
    CONTROLLER_HANG = "controller_hang"
    CORRUPT_RATE_COMMAND = "corrupt_rate_command"


@dataclass
class FaultInjector:
    bench: SilBench
    log: list[tuple[float, str, str]] = field(default_factory=list)

    def _record(self, fault: Fault, detail: str = "") -> None:
        self.log.append((self.bench.clock.now, fault.value, detail))

    def occlusion(self, active: bool = True) -> None:
        self.bench.plant.faults.occluded = active
        self._record(Fault.OCCLUSION, "on" if active else "released")

    def air_bubble(self, volume_ul: float) -> None:
        self.bench.plant.faults.pending_air_ul = volume_ul
        self._record(Fault.AIR_BUBBLE, f"{volume_ul} uL")

    def pressure_sensor_stuck(self, value: float | None = None) -> None:
        stuck = value if value is not None else round(self.bench.plant.pressure_mmhg, 1)
        self.bench.plant.faults.pressure_stuck_at = stuck
        self._record(Fault.PRESSURE_SENSOR_STUCK, f"{stuck} mmHg")

    def motor_drift(self, factor: float) -> None:
        self.bench.plant.faults.motor_drift_factor = factor
        self._record(Fault.MOTOR_DRIFT, f"x{factor}")

    def controller_hang(self, duration_s: float) -> None:
        self.bench.hang_until = self.bench.clock.now + duration_s
        self._record(Fault.CONTROLLER_HANG, f"{duration_s} s")

    def corrupt_rate_command(self, rate_mlh: float) -> None:
        """Send a rate straight to the motor driver, bypassing controller validation."""
        self.bench.driver.command(rate_mlh)
        self._record(Fault.CORRUPT_RATE_COMMAND, f"{rate_mlh} mL/h")

    def inject(self, fault: Fault | str, **kwargs: float) -> None:
        name = Fault(fault)
        if name == Fault.OCCLUSION:
            self.occlusion(bool(kwargs.get("active", True)))
        elif name == Fault.AIR_BUBBLE:
            self.air_bubble(kwargs.get("volume_ul", 100.0))
        elif name == Fault.PRESSURE_SENSOR_STUCK:
            self.pressure_sensor_stuck(kwargs.get("value"))
        elif name == Fault.MOTOR_DRIFT:
            self.motor_drift(kwargs.get("factor", 1.25))
        elif name == Fault.CONTROLLER_HANG:
            self.controller_hang(kwargs.get("duration_s", 1.0))
        else:
            self.corrupt_rate_command(kwargs.get("rate_mlh", 900.0))
