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
    """Delivered flow is within ±5 % of the programmed rate in steady state."""
    start_infusion(dut, rate=rate, vtbi=1000.0)
    dut.run(10)
    v0 = dut.measure_delivered_ml()
    dut.run(60)
    measured = (dut.measure_delivered_ml() - v0) * 60.0  # mL per hour
    assert measured == pytest.approx(rate, rel=0.05)


@pytest.mark.req("SRS-006")
@pytest.mark.tc("TC-006-01")
def test_volume_infused_tracking(dut: BenchAdapter) -> None:
    """Reported volume infused matches the volume measured at the patient end."""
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
    """IDLE → PRIMING → IDLE → INFUSING → PAUSED → INFUSING → IDLE, all via CAN commands."""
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
    """At VTBI the motor stops, state is COMPLETE and INFUSION_COMPLETE (low) is raised."""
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
    """After COMPLETE, a new program returns the pump to IDLE and clears the completion alarm."""
    start_infusion(dut, rate=300.0, vtbi=1.0)
    assert dut.run_until(lambda: dut.state == State.COMPLETE, 60) is not None
    assert dut.program(50.0, 10.0) == Error.NONE
    assert dut.state == State.IDLE
    assert AlarmId.INFUSION_COMPLETE not in dut.active_alarms()


@pytest.mark.req("SRS-107")
@pytest.mark.tc("TC-107-01")
def test_reservoir_low_then_empty(dut: BenchAdapter) -> None:
    """RESERVOIR_LOW (medium) below 10 mL; RESERVOIR_EMPTY (high) + motor stop below 1 mL."""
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
    """With a medium and a high alarm active, the high-priority alarm is indicated."""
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
    """A high-priority alarm stays active after its condition clears, until acknowledged."""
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
