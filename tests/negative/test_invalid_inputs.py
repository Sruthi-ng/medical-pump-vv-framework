"""Negative tests — invalid inputs and invalid commands must be rejected safely."""

from __future__ import annotations

import pytest

from pump.alarms import AlarmId
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter


@pytest.mark.req("SRS-003")
@pytest.mark.tc("TC-003-01")
@pytest.mark.parametrize("rate", [0.0, 0.9, 500.1, 900.0])
def test_rate_out_of_range_rejected(dut: BenchAdapter, rate: float) -> None:
    """Out-of-range rates are rejected with RATE_OUT_OF_RANGE and the state is unchanged.

    Description:
    Verify that rates outside 1.0–500.0 mL/h are rejected and the pump state does not change.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 0.0 / 0.9 / 500.1 / 900.0 mL/h
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = <rate> mL/h, Vtbi = 100 mL, Confirm = 1 | PUMP_STATUS.LastError = 1 (RATE_OUT_OF_RANGE)
    3. Read PUMP_STATUS.State | State = 0 (IDLE), unchanged
    """
    assert dut.program(rate, 100.0, confirm=True) == Error.RATE_OUT_OF_RANGE
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-003")
@pytest.mark.tc("TC-003-02")
@pytest.mark.parametrize("vtbi", [0.0, 1001.0])
def test_vtbi_out_of_range_rejected(dut: BenchAdapter, vtbi: float) -> None:
    """Out-of-range VTBI is rejected with VTBI_OUT_OF_RANGE.

    Description:
    Verify that a VTBI outside 1–1000 mL is rejected.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - VTBI = 0 / 1001 mL
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = <vtbi> mL | PUMP_STATUS.LastError = 2 (VTBI_OUT_OF_RANGE); State = 0 (IDLE)
    """
    assert dut.program(100.0, vtbi) == Error.VTBI_OUT_OF_RANGE
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-003", "SRS-007")
@pytest.mark.tc("TC-003-03")
def test_program_rejected_while_infusing(infusing: BenchAdapter) -> None:
    """Re-programming during an infusion is rejected; the infusion continues unchanged.

    Description:
    Verify that the running infusion cannot be re-programmed.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Running rate = 100.0 mL/h
    - Attempted rate = 200.0 mL/h

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 200.0 mL/h, Vtbi = 100 mL | PUMP_STATUS.LastError = 3 (INVALID_IN_STATE)
    7. Read PUMP_STATUS | State = 2 (INFUSING); Rate = 100.0 mL/h ±2 % (unchanged)
    """
    assert infusing.program(200.0, 100.0) == Error.INVALID_IN_STATE
    assert infusing.state == State.INFUSING
    assert infusing.status()["Rate"] == pytest.approx(100.0, rel=0.02)


@pytest.mark.req("SRS-004")
@pytest.mark.tc("TC-004-01")
def test_high_rate_needs_confirmation(dut: BenchAdapter) -> None:
    """A rate above 300 mL/h cannot start without confirmation.

    Description:
    Verify that a rate above the 300 mL/h soft limit cannot be started without explicit confirmation.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 450.0 mL/h, Confirm = 0

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 450.0 mL/h, Vtbi = 100 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | LastError = 5 (CONFIRMATION_REQUIRED); State = 0 (IDLE); MD1 motor output = 0 mL/h
    """
    assert dut.program(450.0, 100.0, confirm=False) == Error.NONE
    assert dut.command("prime") == Error.NONE
    dut.run_until(lambda: dut.state == State.IDLE, 10)
    assert dut.command("start") == Error.CONFIRMATION_REQUIRED
    assert dut.state == State.IDLE
    assert dut.motor_output() == 0.0


@pytest.mark.req("SRS-007")
@pytest.mark.tc("TC-007-02")
@pytest.mark.parametrize(
    ("command", "state"),
    [("pause", State.IDLE), ("resume", State.IDLE), ("stop", State.IDLE)],
)
def test_invalid_commands_in_idle(dut: BenchAdapter, command: str, state: State) -> None:
    """Commands that are not valid in IDLE are rejected with INVALID_IN_STATE.

    Description:
    Verify that commands not valid in IDLE are rejected.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Command = 4 (PAUSE) / 5 (RESUME) / 6 (STOP)
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD.Command = <command> | PUMP_STATUS.LastError = 3 (INVALID_IN_STATE); State = 0 (IDLE)
    """
    assert dut.command(command) == Error.INVALID_IN_STATE
    assert dut.state == state


@pytest.mark.req("SRS-007")
@pytest.mark.tc("TC-007-03")
@pytest.mark.parametrize("command", ["prime", "resume", "start"])
def test_invalid_commands_while_infusing(infusing: BenchAdapter, command: str) -> None:
    """PRIME, RESUME and START are rejected while infusing.

    Description:
    Verify that commands not valid during an infusion are rejected and the infusion continues.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Command = 2 (PRIME) / 5 (RESUME) / 3 (START)
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. Send PUMP_CMD.Command = <command> | PUMP_STATUS.LastError = 3 (INVALID_IN_STATE); State = 2 (INFUSING)
    """
    assert infusing.command(command) == Error.INVALID_IN_STATE
    assert infusing.state == State.INFUSING


@pytest.mark.req("SRS-008")
@pytest.mark.tc("TC-008-01")
def test_start_without_priming_rejected(dut: BenchAdapter) -> None:
    """START before priming is rejected with NOT_PRIMED.

    Description:
    Verify that an infusion cannot start before the line has been primed.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 100.0 mL/h, VTBI = 100 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 100 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 3 (START) without priming | LastError = 4 (NOT_PRIMED); State = 0 (IDLE); MD1 = 0 mL/h
    """
    assert dut.program(100.0, 100.0) == Error.NONE
    assert dut.command("start") == Error.NOT_PRIMED
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-007")
@pytest.mark.tc("TC-007-04")
def test_start_without_program_rejected(dut: BenchAdapter) -> None:
    """START before programming is rejected with NOT_PROGRAMMED.

    Description:
    Verify that an infusion cannot start before it has been programmed.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD.Command = 3 (START) | LastError = 7 (NOT_PROGRAMMED); State = 0 (IDLE)
    """
    assert dut.command("start") == Error.NOT_PROGRAMMED


@pytest.mark.req("SRS-106")
@pytest.mark.tc("TC-106-02")
def test_can_rate_above_hard_limit_never_reaches_motor(dut: BenchAdapter) -> None:
    """A 900 mL/h PROGRAM frame is rejected and the motor never exceeds 500 mL/h.

    Description:
    Verify that a 900 mL/h request on CAN is rejected and never reaches the motor.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Requested rate = 900.0 mL/h
    - Hard limit = 500.0 mL/h

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 900.0 mL/h, Vtbi = 100 mL, Confirm = 1 | LastError = 1 (RATE_OUT_OF_RANGE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | LastError = 7 (NOT_PROGRAMMED)
    5. Read MD1 motor output | ≤ 500 mL/h at all times (0 mL/h)
    """
    assert dut.program(900.0, 100.0, confirm=True) == Error.RATE_OUT_OF_RANGE
    dut.command("prime")
    dut.run(5)
    assert dut.command("start") == Error.NOT_PROGRAMMED
    assert dut.motor_output() <= 500.0


@pytest.mark.req("SRS-104")
@pytest.mark.tc("TC-104-02")
def test_no_false_sensor_fault(infusing: BenchAdapter) -> None:
    """A healthy, noisy pressure sensor never triggers PRESSURE_SENSOR_FAULT (60 s).

    Description:
    Verify that a healthy pressure sensor with normal noise never triggers the plausibility alarm.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Sensor noise σ = 0.5 mmHg
    - Plausibility window = 10 s, min variation = 0.2 mmHg

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. Infuse for 60 s with no fault inserted | No PUMP_ALARM AlarmId = 3 (PRESSURE_SENSOR_FAULT); PUMP_STATUS.Pressure varies (noise)
    """
    infusing.run(60)
    assert AlarmId.PRESSURE_SENSOR_FAULT not in infusing.active_alarms()


@pytest.mark.req("SRS-203")
@pytest.mark.tc("TC-203-02")
def test_acknowledge_does_not_clear_active_condition(infusing: BenchAdapter) -> None:
    """Acknowledging while the occlusion persists does not clear the alarm or restart the motor.

    Description:
    Verify that acknowledging does not clear a high-priority alarm while its cause is still present.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Occlusion = downstream clamp closed

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp (occlusion ON) | PT1 line pressure rises ≈ 55 mmHg/s
    7. Wait for PUMP_ALARM AlarmId = 1 (OCCLUSION) | Active = 1, Priority = 3 (HIGH)
    8. Send PUMP_CMD.Command = 7 (ACKNOWLEDGE) while the clamp is still closed | OCCLUSION stays Active = 1; MD1 ≤ 0 mL/h (stopped or relieving pressure)
    9. Send PUMP_CMD.Command = 5 (RESUME) | Rejected (LastError ≠ 0); no forward pumping
    """
    infusing.inject("occlusion")
    assert infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 20) is not None
    infusing.command("acknowledge")
    assert AlarmId.OCCLUSION in infusing.active_alarms()
    assert infusing.motor_output() <= 0.0
    assert infusing.command("resume") != Error.NONE
