"""Fault-injection tests — each hazard's cause is injected and its risk control verified."""

from __future__ import annotations

import pytest

from pump.alarms import AlarmId
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter

PRESSURE_RELIEF_MMHG = 100.0  # SRS-102
BOLUS_LIMIT_ML = 0.05  # SRS-102


@pytest.mark.req("SRS-101")
@pytest.mark.tc("TC-101-01")
def test_occlusion_detected_and_motor_stopped(infusing: BenchAdapter) -> None:
    """HAZ-02: a downstream occlusion raises OCCLUSION (high) and stops forward pumping.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject a downstream occlusion | Line pressure starts to rise
    2. Wait for OCCLUSION (max 30 s) | OCCLUSION (high) raised
    3. Read state and motor output | State ALARM; motor output ≤ 0 (stopped or relieving pressure)
    """
    infusing.inject("occlusion")
    assert infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 30) is not None
    infusing.sync()
    assert infusing.state == State.ALARM
    assert infusing.motor_output() <= 0.0


@pytest.mark.req("SRS-102")
@pytest.mark.tc("TC-102-01")
def test_pressure_relief_limits_bolus(infusing: BenchAdapter) -> None:
    """HAZ-04: back-off relieves line pressure below 100 mmHg; bolus on release ≤ 0.05 mL.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject an occlusion; wait for the alarm | OCCLUSION (high) raised; motor reverses
    2. Wait until the motor stops | Line pressure below 100 mmHg
    3. Release the occlusion; measure delivered volume over 3 s | Bolus ≤ 0.05 mL
    """
    infusing.inject("occlusion")
    assert infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 30) is not None
    assert infusing.run_until(lambda: infusing.motor_output() == 0.0, 60) is not None
    assert infusing.measure_pressure() < PRESSURE_RELIEF_MMHG
    v0 = infusing.measure_delivered_ml()
    infusing.inject("occlusion", active=False)
    infusing.run(3)
    assert infusing.measure_delivered_ml() - v0 <= BOLUS_LIMIT_ML


@pytest.mark.req("SRS-101", "SRS-203")
@pytest.mark.tc("TC-101-03")
def test_recovery_after_occlusion(infusing: BenchAdapter) -> None:
    """After the occlusion is cleared and acknowledged, the infusion can be resumed.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject an occlusion; wait for the alarm and pressure relief | OCCLUSION raised; motor stopped
    2. Release the occlusion; wait 2 s; send ACKNOWLEDGE | Alarm cleared
    3. Send RESUME; run 5 s | State INFUSING
    """
    infusing.inject("occlusion")
    infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 30)
    infusing.run_until(lambda: infusing.motor_output() == 0.0, 60)
    infusing.inject("occlusion", active=False)
    infusing.run(2)
    assert infusing.command("acknowledge") == Error.NONE
    assert AlarmId.OCCLUSION not in infusing.active_alarms()
    assert infusing.command("resume") == Error.NONE
    infusing.run(5)
    assert infusing.state == State.INFUSING


@pytest.mark.req("SRS-103")
@pytest.mark.tc("TC-103-01")
def test_air_in_line_stops_motor(infusing: BenchAdapter) -> None:
    """HAZ-03: a 100 µL air bubble raises AIR_IN_LINE and stops the motor within 1.0 s.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject a 100 µL air bubble | —
    2. Wait for AIR_IN_LINE and motor stop | Both within 1.0 s
    """
    infusing.inject("air_bubble", volume_ul=100.0)
    elapsed = infusing.run_until(
        lambda: AlarmId.AIR_IN_LINE in infusing.active_alarms() and infusing.motor_output() == 0.0, 2.0
    )
    assert elapsed is not None and elapsed <= 1.0


@pytest.mark.req("SRS-104")
@pytest.mark.tc("TC-104-01")
def test_stuck_pressure_sensor_detected(infusing: BenchAdapter) -> None:
    """HAZ-06: a pressure sensor stuck at a constant value raises PRESSURE_SENSOR_FAULT.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Freeze the pressure sensor at its current reading | —
    2. Wait for PRESSURE_SENSOR_FAULT (max 15 s) | Raised within 10.5 s
    3. Read motor output | Motor stopped (0)
    """
    infusing.inject("pressure_sensor_stuck")
    elapsed = infusing.run_until(lambda: AlarmId.PRESSURE_SENSOR_FAULT in infusing.active_alarms(), 15)
    assert elapsed is not None, "no PRESSURE_SENSOR_FAULT within 15 s of a stuck pressure sensor"
    assert elapsed <= 10.5, f"PRESSURE_SENSOR_FAULT after {elapsed:.2f} s (limit 10.5 s)"
    assert infusing.motor_output() == 0.0


@pytest.mark.req("SRS-105")
@pytest.mark.tc("TC-105-01")
def test_motor_drift_detected(infusing: BenchAdapter) -> None:
    """HAZ-01: a motor running 25 % fast raises MOTOR_FAULT after 5 s of deviation.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject motor drift ×1.25 | Measured rate deviates by 25 %
    2. Wait for MOTOR_FAULT (max 10 s) | Raised after more than 5.0 s and within 5.6 s
    3. Read motor output | Motor stopped (0)
    """
    infusing.inject("motor_drift", factor=1.25)
    elapsed = infusing.run_until(lambda: AlarmId.MOTOR_FAULT in infusing.active_alarms(), 10)
    assert elapsed is not None, "no MOTOR_FAULT within 10 s of a 25 % motor drift"
    assert 5.0 < elapsed <= 5.6, f"MOTOR_FAULT after {elapsed:.2f} s (expected 5.0-5.6 s)"
    assert infusing.motor_output() == 0.0


@pytest.mark.req("SRS-106")
@pytest.mark.tc("TC-106-01")
def test_driver_refuses_corrupt_rate(infusing: BenchAdapter) -> None:
    """HAZ-01/05: a 900 mL/h command sent straight to the driver is refused and the motor stops.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Send 900 mL/h directly to the motor driver (bypassing the controller) | Driver refuses the command
    2. Run 0.2 s; read motor, alarms and state | Motor 0; MOTOR_FAULT (high); state ALARM
    """
    infusing.inject("corrupt_rate_command", rate_mlh=900.0)
    infusing.run(0.2)
    assert infusing.motor_output() == 0.0
    assert AlarmId.MOTOR_FAULT in infusing.active_alarms()
    assert infusing.state == State.ALARM


@pytest.mark.req("SRS-108")
@pytest.mark.tc("TC-108-01")
def test_watchdog_stops_motor_on_controller_hang(infusing: BenchAdapter) -> None:
    """HAZ-01: if the controller hangs, the driver stops the motor within 0.5 s (+1 tick).

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Hang the controller for 2 s | Controller stops servicing the watchdog
    2. Wait for motor stop | Motor stopped within 0.51 s
    3. Run 2 s | WATCHDOG (high) active
    4. Send ACKNOWLEDGE | State PAUSED
    5. Send RESUME; run 2 s | Motor running again
    """
    infusing.inject("controller_hang", duration_s=2.0)
    elapsed = infusing.run_until(lambda: infusing.motor_output() == 0.0, 2.0)
    assert elapsed is not None and elapsed <= 0.51
    infusing.run(2)
    assert AlarmId.WATCHDOG in infusing.active_alarms()
    infusing.command("acknowledge")
    assert infusing.state == State.PAUSED
    assert infusing.command("resume") == Error.NONE
    infusing.run(2)
    assert infusing.motor_output() > 0.0
