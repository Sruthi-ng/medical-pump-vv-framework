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

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    - Parameter: rate 25 / 100 / 300 mL/h
    Steps:
    1. Program the rate under test, VTBI 1000 mL; prime; start; run 10 s | Pump in steady state
    2. Inject an occlusion; wait until the reference pressure exceeds 300 mmHg | Limit crossed
    3. Measure the time to OCCLUSION alarm and motor stop | Within the SRS-101 limit (3.0 s)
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

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject an occlusion; wait for the alarm | OCCLUSION raised; audio on
    2. Send SILENCE | Audio off
    3. Run 119 s | Audio still off
    4. Run until audio returns | Audio back on at 120 s ±0.2 s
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

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    Steps:
    1. Program, prime, start; send PAUSE | State PAUSED
    2. Run 119 s | No PAUSE_REMINDER
    3. Run 2 s more | PAUSE_REMINDER (medium) raised; state PAUSED
    4. Send RESUME | PAUSE_REMINDER cleared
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
