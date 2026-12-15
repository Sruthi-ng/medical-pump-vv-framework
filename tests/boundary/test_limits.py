"""Boundary value analysis (BVA) — values on and just beyond every specified limit."""

from __future__ import annotations

import pytest

from pump.alarms import AlarmId
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter
from tests.conftest import start_infusion


@pytest.mark.req("SRS-001")
@pytest.mark.tc("TC-001-01")
@pytest.mark.parametrize("rate", [1.0, 1.1, 250.0, 499.9, 500.0])
def test_rate_valid_boundaries(dut: BenchAdapter, rate: float) -> None:
    """Rates on and inside the 1.0–500.0 mL/h boundaries are accepted.

    Description:
    Boundary value analysis of the programmable rate range: values on and just inside 1.0 and 500.0 mL/h are accepted.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 1.0 / 1.1 / 250.0 / 499.9 / 500.0 mL/h
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = <rate> mL/h, Vtbi = 100 mL, Confirm = 1 | PUMP_STATUS.LastError = 0 (NONE); State = 0 (IDLE)
    """
    assert dut.program(rate, 100.0, confirm=True) == Error.NONE


@pytest.mark.req("SRS-001")
@pytest.mark.tc("TC-001-02")
@pytest.mark.parametrize(("rate", "expected"), [(123.4, Error.NONE), (123.45, Error.RATE_OUT_OF_RANGE)])
def test_rate_resolution(dut: BenchAdapter, rate: float, expected: Error) -> None:
    """Rate resolution is 0.1 mL/h: finer values are rejected.

    Description:
    Verify the rate resolution of 0.1 mL/h: a value with finer resolution must be rejected. Entered via the user interface because the CAN signal resolution is already 0.1 mL/h.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 123.4 (valid) / 123.45 (invalid) mL/h
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Enter rate <rate> mL/h and VTBI 100 mL on the user interface | 123.4 → accepted (NONE); 123.45 → rejected with RATE_OUT_OF_RANGE
    """
    assert dut.ui_program(rate, 100.0) == expected


@pytest.mark.req("SRS-002")
@pytest.mark.tc("TC-002-01")
@pytest.mark.parametrize("vtbi", [1.0, 2.0, 999.0, 1000.0])
def test_vtbi_valid_boundaries(dut: BenchAdapter, vtbi: float) -> None:
    """VTBI on and inside the 1–1000 mL boundaries is accepted.

    Description:
    Boundary value analysis of the VTBI range 1–1000 mL.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - VTBI = 1 / 2 / 999 / 1000 mL
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = <vtbi> mL | PUMP_STATUS.LastError = 0 (NONE)
    """
    assert dut.program(100.0, vtbi) == Error.NONE


@pytest.mark.req("SRS-004")
@pytest.mark.tc("TC-004-02")
@pytest.mark.parametrize(("rate", "needs_confirm"), [(300.0, False), (300.1, True)])
def test_soft_limit_boundary(dut: BenchAdapter, rate: float, needs_confirm: bool) -> None:
    """300.0 mL/h starts without confirmation; 300.1 mL/h requires it.

    Description:
    Boundary of the soft limit: up to 300.0 mL/h no confirmation is needed; from 300.1 mL/h START requires it.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 300.0 / 300.1 mL/h, Confirm = 0
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = <rate> mL/h, Vtbi = 100 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | 300.0: State = 2 (INFUSING). 300.1: LastError = 5 (CONFIRMATION_REQUIRED), State = 0 (IDLE)
    """
    assert dut.program(rate, 100.0) == Error.NONE
    assert dut.command("prime") == Error.NONE
    dut.run_until(lambda: dut.state == State.IDLE, 10)
    expected = Error.CONFIRMATION_REQUIRED if needs_confirm else Error.NONE
    assert dut.command("start") == expected


@pytest.mark.req("SRS-103")
@pytest.mark.tc("TC-103-02")
@pytest.mark.parametrize(("bubble_ul", "alarm"), [(39.0, False), (40.0, True)])
def test_air_bubble_threshold(dut: BenchAdapter, bubble_ul: float, alarm: bool) -> None:
    """A 39 µL bubble is tolerated; a 40 µL bubble raises AIR_IN_LINE.

    Description:
    Boundary of the air-in-line alarm threshold (40 µL).

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Bubble size = 39 / 40 µL
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: inject an air bubble of <size> µL; observe PUMP_ALARM for 1 s | 39 µL: no PUMP_ALARM, State = 2 (INFUSING). 40 µL: AlarmId = 2 (AIR_IN_LINE) Active = 1
    """
    start_infusion(dut)
    dut.inject("air_bubble", volume_ul=bubble_ul)
    dut.run(1.0)
    assert (AlarmId.AIR_IN_LINE in dut.active_alarms()) is alarm


@pytest.mark.req("SRS-105")
@pytest.mark.tc("TC-105-02")
def test_motor_deviation_within_tolerance(infusing: BenchAdapter) -> None:
    """An 8 % motor deviation (inside the 10 % tolerance) does not raise MOTOR_FAULT.

    Description:
    Verify that a motor deviation inside the 10 % tolerance does not cause a nuisance alarm.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Motor drift = ×1.08
    - Tolerance = 10 %, fault time = 5.0 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: set motor drift factor to 1.08 (motor runs 8 % fast) | MD1 motor output ≈ 108 mL/h
    7. Observe for 30 s | No PUMP_ALARM AlarmId = 4 (MOTOR_FAULT); State stays 2 (INFUSING)
    """
    infusing.inject("motor_drift", factor=1.08)
    infusing.run(30)
    assert AlarmId.MOTOR_FAULT not in infusing.active_alarms()
    assert infusing.state == State.INFUSING


@pytest.mark.req("SRS-108")
@pytest.mark.tc("TC-108-02")
def test_short_controller_stall_tolerated(infusing: BenchAdapter) -> None:
    """A 0.4 s controller stall (below the 0.5 s watchdog) does not stop the pump.

    Description:
    Verify that a controller stall shorter than the 0.5 s watchdog timeout is tolerated.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Stall duration = 0.4 s
    - Watchdog timeout = 0.5 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: halt the controller task for 0.4 s | Motor keeps running (MD1 = 100 mL/h)
    7. Observe for 2 s | No PUMP_ALARM AlarmId = 6 (WATCHDOG); State stays 2 (INFUSING)
    """
    infusing.inject("controller_hang", duration_s=0.4)
    infusing.run(2)
    assert AlarmId.WATCHDOG not in infusing.active_alarms()
    assert infusing.state == State.INFUSING
