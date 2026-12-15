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
    """Out-of-range rates are rejected with RATE_OUT_OF_RANGE and the state is unchanged."""
    assert dut.program(rate, 100.0, confirm=True) == Error.RATE_OUT_OF_RANGE
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-003")
@pytest.mark.tc("TC-003-02")
@pytest.mark.parametrize("vtbi", [0.0, 1001.0])
def test_vtbi_out_of_range_rejected(dut: BenchAdapter, vtbi: float) -> None:
    """Out-of-range VTBI is rejected with VTBI_OUT_OF_RANGE."""
    assert dut.program(100.0, vtbi) == Error.VTBI_OUT_OF_RANGE
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-003", "SRS-007")
@pytest.mark.tc("TC-003-03")
def test_program_rejected_while_infusing(infusing: BenchAdapter) -> None:
    """Re-programming during an infusion is rejected; the infusion continues unchanged."""
    assert infusing.program(200.0, 100.0) == Error.INVALID_IN_STATE
    assert infusing.state == State.INFUSING
    assert infusing.status()["Rate"] == pytest.approx(100.0, rel=0.02)


@pytest.mark.req("SRS-004")
@pytest.mark.tc("TC-004-01")
def test_high_rate_needs_confirmation(dut: BenchAdapter) -> None:
    """A rate above 300 mL/h cannot start without confirmation."""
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
    """Commands that are not valid in IDLE are rejected with INVALID_IN_STATE."""
    assert dut.command(command) == Error.INVALID_IN_STATE
    assert dut.state == state


@pytest.mark.req("SRS-007")
@pytest.mark.tc("TC-007-03")
@pytest.mark.parametrize("command", ["prime", "resume", "start"])
def test_invalid_commands_while_infusing(infusing: BenchAdapter, command: str) -> None:
    """PRIME, RESUME and START are rejected while infusing."""
    assert infusing.command(command) == Error.INVALID_IN_STATE
    assert infusing.state == State.INFUSING


@pytest.mark.req("SRS-008")
@pytest.mark.tc("TC-008-01")
def test_start_without_priming_rejected(dut: BenchAdapter) -> None:
    """START before priming is rejected with NOT_PRIMED."""
    assert dut.program(100.0, 100.0) == Error.NONE
    assert dut.command("start") == Error.NOT_PRIMED
    assert dut.state == State.IDLE


@pytest.mark.req("SRS-007")
@pytest.mark.tc("TC-007-04")
def test_start_without_program_rejected(dut: BenchAdapter) -> None:
    """START before programming is rejected with NOT_PROGRAMMED."""
    assert dut.command("start") == Error.NOT_PROGRAMMED


@pytest.mark.req("SRS-106")
@pytest.mark.tc("TC-106-02")
def test_can_rate_above_hard_limit_never_reaches_motor(dut: BenchAdapter) -> None:
    """A 900 mL/h PROGRAM frame is rejected and the motor never exceeds 500 mL/h."""
    assert dut.program(900.0, 100.0, confirm=True) == Error.RATE_OUT_OF_RANGE
    dut.command("prime")
    dut.run(5)
    assert dut.command("start") == Error.NOT_PROGRAMMED
    assert dut.motor_output() <= 500.0


@pytest.mark.req("SRS-104")
@pytest.mark.tc("TC-104-02")
def test_no_false_sensor_fault(infusing: BenchAdapter) -> None:
    """A healthy, noisy pressure sensor never triggers PRESSURE_SENSOR_FAULT (60 s)."""
    infusing.run(60)
    assert AlarmId.PRESSURE_SENSOR_FAULT not in infusing.active_alarms()


@pytest.mark.req("SRS-203")
@pytest.mark.tc("TC-203-02")
def test_acknowledge_does_not_clear_active_condition(infusing: BenchAdapter) -> None:
    """Acknowledging while the occlusion persists does not clear the alarm or restart the motor."""
    infusing.inject("occlusion")
    assert infusing.run_until(lambda: AlarmId.OCCLUSION in infusing.active_alarms(), 20) is not None
    infusing.command("acknowledge")
    assert AlarmId.OCCLUSION in infusing.active_alarms()
    assert infusing.motor_output() <= 0.0
    assert infusing.command("resume") != Error.NONE
