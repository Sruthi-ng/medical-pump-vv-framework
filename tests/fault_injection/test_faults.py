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

    Description:
    HAZ-02: verify that a downstream occlusion is detected, a high-priority alarm is raised and forward pumping stops.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 100.0 mL/h
    - Occlusion limit = 300 mmHg

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp (occlusion ON) | PT1 line pressure rises ≈ 55 mmHg/s
    7. Monitor PUMP_ALARM for up to 30 s | AlarmId = 1 (OCCLUSION), Priority = 3 (HIGH), Active = 1
    8. Read PUMP_STATUS.State and MD1 | State = 4 (ALARM); MD1 ≤ 0 mL/h (stopped or reversing)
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

    Description:
    HAZ-04: verify the pressure relief (motor back-off) after an occlusion, so that releasing the clamp gives at most a 0.05 mL bolus.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Back-off target = 100 mmHg
    - Bolus limit = 0.05 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp; wait for OCCLUSION | OCCLUSION (HIGH) Active = 1
    7. Observe MD1 until the motor stops | MD1 = −100 mL/h (reverse) then 0 mL/h; PT1 < 100 mmHg
    8. Record SC1 reading V0; FIU: open the clamp; wait 3 s; record SC1 reading V1 | Bolus V1 − V0 ≤ 0.05 mL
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

    Description:
    Verify the recovery sequence after an occlusion: clear the cause, acknowledge, resume.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp; wait for OCCLUSION and pressure relief | OCCLUSION Active = 1; MD1 = 0 mL/h; PT1 < 100 mmHg
    7. FIU: open the clamp; wait 2 s | OCCLUSION still latched (Active = 1)
    8. Send PUMP_CMD.Command = 7 (ACKNOWLEDGE) | PUMP_ALARM AlarmId = 1 Active = 0; State = 3 (PAUSED)
    9. Send PUMP_CMD.Command = 5 (RESUME); run 5 s | State = 2 (INFUSING); MD1 = 100 mL/h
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

    Description:
    HAZ-03: verify that an air bubble of 100 µL raises AIR_IN_LINE and stops the motor within 1.0 s.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Bubble = 100 µL
    - Limit = 1.0 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: inject a 100 µL air bubble at the air-in-line sensor; start timer | —
    7. Measure time until PUMP_ALARM AlarmId = 2 (AIR_IN_LINE) Active = 1 and MD1 = 0 mL/h | ≤ 1.0 s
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

    Description:
    HAZ-06: verify that a pressure sensor frozen at a constant value is detected by the plausibility check.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Plausibility window = 10 s
    - Min variation = 0.2 mmHg

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: freeze the pump's pressure sensor at its current reading (≈ 30 mmHg); start timer | PUMP_STATUS.Pressure becomes constant
    7. Monitor PUMP_ALARM for up to 15 s | AlarmId = 3 (PRESSURE_SENSOR_FAULT), Priority = 3 (HIGH), Active = 1 within 10.5 s
    8. Read MD1 motor output | 0 mL/h (motor stopped)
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

    Description:
    HAZ-01: verify that a motor running 25 % too fast is detected after the 5 s fault time.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Motor drift = ×1.25
    - Tolerance = 10 %
    - Fault time = 5.0 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: set motor drift factor to 1.25; start timer | MD1 motor output ≈ 125 mL/h
    7. Monitor PUMP_ALARM for up to 10 s | AlarmId = 4 (MOTOR_FAULT), Priority = 3 (HIGH) after > 5.0 s and ≤ 5.6 s
    8. Read MD1 motor output | 0 mL/h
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

    Description:
    HAZ-01/HAZ-05: verify that the independent motor driver refuses a 900 mL/h command that bypasses the controller.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Corrupted rate = 900 mL/h
    - Hard limit = 500.0 mL/h

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: write 900 mL/h directly to the motor driver input (corrupted command) | Driver refuses: MD1 = 0 mL/h
    7. Wait 0.2 s; read PUMP_ALARM and PUMP_STATUS | AlarmId = 4 (MOTOR_FAULT) Active = 1; State = 4 (ALARM)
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

    Description:
    HAZ-01: verify that the motor driver watchdog stops the motor within 0.5 s if the controller hangs, and that the pump can be recovered.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Hang duration = 2.0 s
    - Watchdog timeout = 0.5 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: halt the controller task for 2.0 s; start timer | Controller stops kicking the watchdog
    7. Measure time until MD1 = 0 mL/h | ≤ 0.51 s
    8. Wait 2 s (controller running again) | PUMP_ALARM AlarmId = 6 (WATCHDOG), Priority = 3 (HIGH), Active = 1
    9. Send PUMP_CMD.Command = 7 (ACKNOWLEDGE) | WATCHDOG Active = 0; State = 3 (PAUSED)
    10. Send PUMP_CMD.Command = 5 (RESUME); run 2 s | State = 2 (INFUSING); MD1 > 0 mL/h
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
