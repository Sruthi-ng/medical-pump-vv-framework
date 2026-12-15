"""Functional tests — nominal behaviour of the pump."""

from __future__ import annotations

import pytest

from pump.alarms import AlarmId
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter
from tests.conftest import start_infusion


@pytest.mark.req("SRS-005")
@pytest.mark.tc("TC-005-01")
@pytest.mark.parametrize("rate", [10.0, 100.0, 300.0])
def test_flow_rate_accuracy(dut: BenchAdapter, rate: float) -> None:
    """Delivered flow is within ±5 % of the programmed rate in steady state.

    Description:
    Verify that the delivered flow matches the programmed rate within ±5 % in steady state, measured gravimetrically at the patient end.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 10.0 / 100.0 / 300.0 mL/h
    - VTBI = 1000 mL
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = <rate> mL/h, Vtbi = 1000 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to <rate> mL/h
    5. Wait 10 s, then record SC1 scale reading V0 | V0 recorded; PUMP_STATUS.State = 2 (INFUSING)
    6. Continue infusing 60 s, then record SC1 reading V1 | Delivered flow (V1 − V0) × 60 = <rate> mL/h ±5 %
    """
    start_infusion(dut, rate=rate, vtbi=1000.0)
    dut.run(10)
    v0 = dut.measure_delivered_ml()
    dut.run(60)
    measured = (dut.measure_delivered_ml() - v0) * 60.0  # mL per hour
    assert measured == pytest.approx(rate, rel=0.05)


@pytest.mark.req("SRS-005")  # relinked from obsolete SRS-006 (CR #5)
@pytest.mark.tc("TC-006-01")
def test_volume_infused_tracking(dut: BenchAdapter) -> None:
    """Reported volume infused matches the volume measured at the patient end.

    Description:
    Verify that the volume reported by the pump (PUMP_STATUS.VolumeInfused) matches the volume measured by the reference scale.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 250.0 mL/h
    - VTBI = 500 mL
    - Duration = 120 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 250.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 250.0 mL/h
    5. Record SC1 reading V0 and PUMP_STATUS.VolumeInfused R0 | Both start values recorded
    6. Infuse 120 s; record SC1 reading V1 and PUMP_STATUS.VolumeInfused R1 | (R1 − R0) = (V1 − V0) ±2 % (at least ±0.1 mL); expected ≈ 8.3 mL
    """
    start_infusion(dut, rate=250.0)
    v0 = dut.measure_delivered_ml()
    reported0 = dut.status()["VolumeInfused"]
    dut.run(120)
    delivered = dut.measure_delivered_ml() - v0
    reported = dut.status()["VolumeInfused"] - reported0
    assert reported == pytest.approx(delivered, abs=max(0.1, 0.02 * delivered))


@pytest.mark.req("SRS-007", "SRS-011")
@pytest.mark.tc("TC-007-01")
def test_nominal_state_machine(dut: BenchAdapter) -> None:
    """IDLE → PRIMING → IDLE → INFUSING → PAUSED → INFUSING → IDLE, all via CAN commands.

    Description:
    Verify the nominal operating sequence of the state machine, driven only through PUMP_CMD frames.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 100.0 mL/h
    - VTBI = 100 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 100 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Send PUMP_CMD.Command = 4 (PAUSE) | PUMP_STATUS.State = 3 (PAUSED); MD1 motor output = 0 mL/h
    6. Send PUMP_CMD.Command = 5 (RESUME) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output = 100 mL/h
    7. Send PUMP_CMD.Command = 6 (STOP) | PUMP_STATUS.State = 0 (IDLE); MD1 motor output = 0 mL/h
    """
    assert dut.state == State.IDLE
    assert dut.program(100.0, 100.0) == Error.NONE
    assert dut.command("prime") == Error.NONE
    assert dut.state == State.PRIMING
    assert dut.run_until(lambda: dut.state == State.IDLE, 10) is not None
    assert dut.command("start") == Error.NONE
    assert dut.state == State.INFUSING
    assert dut.command("pause") == Error.NONE
    assert dut.state == State.PAUSED
    assert dut.motor_output() == 0.0
    assert dut.command("resume") == Error.NONE
    assert dut.state == State.INFUSING
    assert dut.command("stop") == Error.NONE
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-009")
@pytest.mark.tc("TC-009-01")
def test_stop_at_vtbi(dut: BenchAdapter) -> None:
    """At VTBI the motor stops, state is COMPLETE and INFUSION_COMPLETE (low) is raised.

    Description:
    Verify that the pump stops by itself when the volume to be infused (VTBI) has been delivered.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 300.0 mL/h
    - VTBI = 2 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 300.0 mL/h, Vtbi = 2 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 300.0 mL/h
    5. Monitor PUMP_STATUS.State for up to 60 s | State = 5 (COMPLETE) after ≈ 24 s
    6. Read MD1 motor output and PUMP_ALARM frames | Motor output = 0 mL/h; PUMP_ALARM: AlarmId = 20 (INFUSION_COMPLETE), Priority = 1 (LOW), Active = 1
    7. Read SC1 delivered volume since START | 2.0 mL ±0.1 mL
    """
    start_infusion(dut, rate=300.0, vtbi=2.0)
    v0 = dut.measure_delivered_ml()
    assert dut.run_until(lambda: dut.state == State.COMPLETE, 60) is not None
    dut.run(2)
    assert dut.motor_output() == 0.0
    assert AlarmId.INFUSION_COMPLETE in dut.active_alarms()
    assert dut.measure_delivered_ml() - v0 == pytest.approx(2.0, abs=0.1)


@pytest.mark.req("SRS-009", "SRS-001")
@pytest.mark.tc("TC-009-02")
def test_reprogram_after_complete(dut: BenchAdapter) -> None:
    """After COMPLETE, a new program returns the pump to IDLE and clears the completion alarm.

    Description:
    Verify that a completed infusion can be re-programmed and that the completion alarm is then cleared.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - First program: 300.0 mL/h, 1 mL
    - Second program: 50.0 mL/h, 10 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 300.0 mL/h, Vtbi = 1 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 300.0 mL/h
    5. Wait for PUMP_STATUS.State = 5 (COMPLETE) | State = 5 (COMPLETE); INFUSION_COMPLETE (LOW) active
    6. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 50.0 mL/h, Vtbi = 10 mL | LastError = 0 (NONE); State = 0 (IDLE); PUMP_ALARM AlarmId = 20 with Active = 0
    """
    start_infusion(dut, rate=300.0, vtbi=1.0)
    assert dut.run_until(lambda: dut.state == State.COMPLETE, 60) is not None
    assert dut.program(50.0, 10.0) == Error.NONE
    assert dut.state == State.IDLE
    assert AlarmId.INFUSION_COMPLETE not in dut.active_alarms()


@pytest.mark.req("SRS-107")
@pytest.mark.tc("TC-107-01")
def test_reservoir_low_then_empty(dut: BenchAdapter) -> None:
    """RESERVOIR_LOW (medium) below 10 mL; RESERVOIR_EMPTY (high) + motor stop below 1 mL.

    Description:
    Verify the two-stage reservoir monitoring: medium-priority warning below 10 mL, high-priority alarm and motor stop below 1 mL.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 500.0 mL/h (confirmed)
    - Start reservoir = 11 mL
    - Thresholds: LOW < 10 mL, EMPTY < 1 mL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 500.0 mL/h, Vtbi = 1000 mL, Confirm = 1 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 500.0 mL/h
    5. Set reservoir level to 11 mL (bench) | No reservoir alarm yet
    6. Monitor PUMP_ALARM for up to 30 s | AlarmId = 10 (RESERVOIR_LOW), Priority = 2 (MEDIUM), Active = 1 after ≈ 7 s; State stays 2 (INFUSING)
    7. Monitor PUMP_ALARM for up to 120 s | AlarmId = 5 (RESERVOIR_EMPTY), Priority = 3 (HIGH), Active = 1; State = 4 (ALARM); MD1 = 0 mL/h
    """
    start_infusion(dut, rate=500.0, vtbi=1000.0, confirm=True)
    dut.set_reservoir(11.0)
    assert dut.run_until(lambda: AlarmId.RESERVOIR_LOW in dut.active_alarms(), 30) is not None
    assert dut.state == State.INFUSING  # medium alarm does not stop therapy
    assert dut.run_until(lambda: AlarmId.RESERVOIR_EMPTY in dut.active_alarms(), 120) is not None
    dut.sync()
    assert dut.state == State.ALARM
    assert dut.motor_output() == 0.0


@pytest.mark.req("SRS-201")
@pytest.mark.tc("TC-201-01")
def test_highest_priority_indicated(dut: BenchAdapter) -> None:
    """With a medium and a high alarm active, the high-priority alarm is indicated.

    Description:
    Verify that the display always shows the highest-priority active alarm when alarms of different priority are active together.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Reservoir = 9 mL
    - Air bubble = 100 µL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 500.0 mL/h, Vtbi = 1000 mL, Confirm = 1 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 500.0 mL/h
    5. Set reservoir level to 9 mL | RESERVOIR_LOW (MEDIUM) active; display shows RESERVOIR_LOW
    6. FIU: inject 100 µL air bubble at the air-in-line sensor | AIR_IN_LINE (HIGH) active; display shows AIR_IN_LINE (highest priority) on top
    """
    start_infusion(dut, rate=500.0, vtbi=1000.0, confirm=True)
    dut.set_reservoir(9.0)
    dut.run(0.2)
    assert dut.highest_alarm() == AlarmId.RESERVOIR_LOW
    dut.inject("air_bubble", volume_ul=100.0)
    dut.run(0.2)
    assert dut.highest_alarm() == AlarmId.AIR_IN_LINE


@pytest.mark.req("SRS-203")
@pytest.mark.tc("TC-203-01")
def test_high_alarm_latches_until_acknowledged(dut: BenchAdapter) -> None:
    """A high-priority alarm stays active after its condition clears, until acknowledged.

    Description:
    Verify that a high-priority alarm stays active after its cause has gone, until the user acknowledges it, and that the infusion can then be resumed.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Air bubble = 100 µL

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: inject 100 µL air bubble; wait 2 s (bubble has passed the sensor) | PUMP_ALARM AlarmId = 2 (AIR_IN_LINE) Active = 1 stays latched; State = 4 (ALARM); MD1 = 0 mL/h
    7. Send PUMP_CMD.Command = 7 (ACKNOWLEDGE) | PUMP_ALARM AlarmId = 2 Active = 0; State = 3 (PAUSED)
    8. Send PUMP_CMD.Command = 5 (RESUME) | State = 2 (INFUSING); MD1 = 100 mL/h
    """
    start_infusion(dut)
    dut.inject("air_bubble", volume_ul=100.0)
    dut.run(2)  # condition handled (motor stopped)
    assert AlarmId.AIR_IN_LINE in dut.active_alarms()
    assert dut.state == State.ALARM
    assert dut.command("acknowledge") == Error.NONE
    assert AlarmId.AIR_IN_LINE not in dut.active_alarms()
    assert dut.state == State.PAUSED
    assert dut.command("resume") == Error.NONE
    assert dut.state == State.INFUSING
