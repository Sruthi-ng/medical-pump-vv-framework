"""Timing tests — measured in simulated time, so they are exact and repeatable."""

from __future__ import annotations

import pytest

from pump.alarms import AlarmId
from pump.controller import Error, State
from tests.adapters.base import BenchAdapter
from tests.conftest import start_infusion

OCCLUSION_PRESSURE_MMHG = 300.0  # SRS-101
OCCLUSION_ALARM_LIMIT_S = 3.0  # SRS-101 (CR-001: was 5.0 s)
SILENCE_MAX_S = 120.0  # SRS-202
PAUSE_REMINDER_S = 120.0  # SRS-206


@pytest.mark.req("SRS-101")
@pytest.mark.tc("TC-101-02")
@pytest.mark.parametrize("rate", [25.0, 100.0, 300.0])
def test_occlusion_alarm_latency(dut: BenchAdapter, rate: float) -> None:
    """OCCLUSION is raised within the SRS-101 limit after line pressure exceeds 300 mmHg.

    Description:
    SRS-101 timing: measure the time from the line pressure exceeding 300 mmHg to the OCCLUSION alarm with motor stop, at low, medium and high rates.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Rate = 25.0 / 100.0 / 300.0 mL/h
    - Pressure limit = 300 mmHg
    - Latency limit = 3.0 s (CR-001)
    - Run once per value in the test data (parametrised)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = <rate> mL/h, Vtbi = 1000 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to <rate> mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = <rate> mL/h ±5 %; PUMP_STATUS.Pressure ≈ 20 + 0.1 × rate mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp (occlusion ON) | PT1 line pressure rises
    7. Wait until PT1 > 300 mmHg; start timer | Limit crossed
    8. Stop timer at PUMP_ALARM AlarmId = 1 (OCCLUSION) Active = 1 with MD1 ≤ 0 mL/h | Elapsed ≤ 3.0 s
    """
    start_infusion(dut, rate=rate, vtbi=1000.0)
    dut.run(10)
    dut.inject("occlusion")
    assert dut.run_until(lambda: dut.measure_pressure() > OCCLUSION_PRESSURE_MMHG, 120) is not None
    latency = dut.run_until(lambda: AlarmId.OCCLUSION in dut.active_alarms() and dut.motor_output() <= 0.0, 10)
    assert latency is not None, "no occlusion alarm within 10 s"
    assert latency <= OCCLUSION_ALARM_LIMIT_S


@pytest.mark.req("SRS-202")
@pytest.mark.tc("TC-202-01")
def test_silence_expires_and_alarm_reannunciates(infusing: BenchAdapter) -> None:
    """A silenced, still-active alarm becomes audible again after 120 s — not before.

    Description:
    SRS-202: verify that silencing pauses the audible alarm for at most 120 s and that it re-annunciates if the condition persists.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Silence duration = 120 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: close the downstream clamp; wait for OCCLUSION | Audible alarm ON
    7. Send PUMP_CMD.Command = 8 (SILENCE); start timer | Audible OFF; PUMP_ALARM Silenced = 1
    8. Wait 119 s | Audible still OFF
    9. Wait until the audible alarm returns | Audible ON at 120 s ±0.2 s after SILENCE
    """
    infusing.inject("occlusion")
    infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 30)
    assert infusing.audible()
    assert infusing.command("silence") == Error.NONE
    t0 = infusing.now
    infusing.run(SILENCE_MAX_S - 1.0)
    assert not infusing.audible()
    assert infusing.run_until(infusing.audible, 2.0) is not None
    assert infusing.now - t0 == pytest.approx(SILENCE_MAX_S, abs=0.2)


@pytest.mark.req("SRS-206")
@pytest.mark.tc("TC-206-01")
def test_pause_reminder(dut: BenchAdapter) -> None:
    """PAUSE_REMINDER (medium) is raised after 120 s in PAUSED, and not before.

    Description:
    SRS-206: verify the reminder alarm for an infusion left paused for more than 120 s.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Reminder time = 120 s

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Send PUMP_CMD.Command = 4 (PAUSE); start timer | State = 3 (PAUSED)
    6. Wait 119 s | No PUMP_ALARM AlarmId = 11 (PAUSE_REMINDER)
    7. Wait 2 s more | AlarmId = 11 (PAUSE_REMINDER), Priority = 2 (MEDIUM), Active = 1; State = 3 (PAUSED)
    8. Send PUMP_CMD.Command = 5 (RESUME) | PAUSE_REMINDER Active = 0; State = 2 (INFUSING)
    """
    start_infusion(dut)
    assert dut.command("pause") == Error.NONE
    dut.run(PAUSE_REMINDER_S - 1.0)
    assert AlarmId.PAUSE_REMINDER not in dut.active_alarms()
    dut.run(2.0)
    assert AlarmId.PAUSE_REMINDER in dut.active_alarms()
    assert dut.state == State.PAUSED
    assert dut.command("resume") == Error.NONE
    assert AlarmId.PAUSE_REMINDER not in dut.active_alarms()
