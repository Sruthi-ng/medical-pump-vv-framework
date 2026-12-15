"""Plant model: the simulated pump hardware (the 'dSPACE model' of this SIL bench).

Physics (simplified, deterministic):
  * Motor follows its command with a first-order lag; a drift factor models a faulty motor.
  * The patient line has compliance: pumped fluid that cannot flow out (occlusion) is
    stored in the line and raises the pressure. When the occlusion is released, the stored
    volume flows out as a bolus.
  * Sensors: pressure (with Gaussian noise), air-in-line bubble detector, motor encoder,
    reservoir level.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

P_REST_MMHG = 20.0  # line pressure with no flow
COMPLIANCE_ML_PER_MMHG = 0.0005  # stored volume per mmHg above rest
MOTOR_TAU_S = 0.3
LINE_TAU_S = 0.2


@dataclass
class PlantFaults:
    occluded: bool = False
    pending_air_ul: float = 0.0
    pressure_stuck_at: float | None = None
    motor_drift_factor: float = 1.0


@dataclass
class PumpPlant:
    reservoir_ml: float = 250.0
    seed: int = 42
    pressure_noise_mmhg: float = 0.5
    faults: PlantFaults = field(default_factory=PlantFaults)

    motor_rate_mlh: float = 0.0  # actual (signed: negative = reverse)
    stored_ml: float = 0.0  # volume stored in line compliance
    delivered_ml: float = 0.0  # volume delivered to the patient
    pumped_ml: float = 0.0  # volume drawn from the reservoir

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    # ------------------------------------------------------------------ physics
    def step(self, dt: float, motor_cmd_mlh: float) -> None:
        target = motor_cmd_mlh * self.faults.motor_drift_factor
        self.motor_rate_mlh += (target - self.motor_rate_mlh) * min(1.0, dt / MOTOR_TAU_S)

        q_in = self.motor_rate_mlh / 3600.0  # mL/s
        if q_in > 0 and self.reservoir_ml <= 0.0:
            q_in = 0.0  # running dry
        self.reservoir_ml -= q_in * dt
        self.pumped_ml += q_in * dt

        if self.faults.occluded:
            self.stored_ml = max(0.0, self.stored_ml + q_in * dt)
            q_out = 0.0
        else:
            target_stored = COMPLIANCE_ML_PER_MMHG * 0.1 * max(self.motor_rate_mlh, 0.0)
            d_stored = (target_stored - self.stored_ml) * min(1.0, dt / LINE_TAU_S)
            q_out = q_in - d_stored / dt
            self.stored_ml += d_stored
        self.delivered_ml += max(0.0, q_out) * dt

    @property
    def pressure_mmhg(self) -> float:
        return P_REST_MMHG + self.stored_ml / COMPLIANCE_ML_PER_MMHG

    # ------------------------------------------------------------------ sensors
    def read_pressure(self) -> float:
        if self.faults.pressure_stuck_at is not None:
            return self.faults.pressure_stuck_at
        return max(0.0, self.pressure_mmhg + self._rng.gauss(0.0, self.pressure_noise_mmhg))

    def read_air_ul(self) -> float:
        """Bubble detector: reports the size of a bubble passing the sensor, once."""
        if self.motor_rate_mlh <= 0.0:
            return 0.0
        bubble, self.faults.pending_air_ul = self.faults.pending_air_ul, 0.0
        return bubble

    def read_motor_rate(self) -> float:
        return self.motor_rate_mlh

    def read_reservoir(self) -> float:
        return max(0.0, self.reservoir_ml)
