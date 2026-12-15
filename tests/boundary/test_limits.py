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

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    - Parameter: rate 1.0 / 1.1 / 250.0 / 499.9 / 500.0 mL/h
    Steps:
    1. Send PROGRAM with the rate under test, VTBI 100 mL, confirmed | Accepted (LastError NONE)
    """
    assert dut.program(rate, 100.0, confirm=True) == Error.NONE


@pytest.mark.req("SRS-001")
@pytest.mark.tc("TC-001-02")
@pytest.mark.parametrize(("rate", "expected"), [(123.4, Error.NONE), (123.45, Error.RATE_OUT_OF_RANGE)])
def test_rate_resolution(dut: BenchAdapter, rate: float, expected: Error) -> None:
    """Rate resolution is 0.1 mL/h: finer values are rejected.

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    - Parameter: rate 123.4 (valid) / 123.45 (finer than 0.1) mL/h
    Steps:
    1. Program the rate under test via the user interface | 123.4 accepted; 123.45 rejected with RATE_OUT_OF_RANGE
    """
    assert dut.ui_program(rate, 100.0) == expected


@pytest.mark.req("SRS-002")
@pytest.mark.tc("TC-002-01")
@pytest.mark.parametrize("vtbi", [1.0, 2.0, 999.0, 1000.0])
def test_vtbi_valid_boundaries(dut: BenchAdapter, vtbi: float) -> None:
    """VTBI on and inside the 1–1000 mL boundaries is accepted.

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    - Parameter: VTBI 1 / 2 / 999 / 1000 mL
    Steps:
    1. Send PROGRAM 100 mL/h with the VTBI under test | Accepted (LastError NONE)
    """
    assert dut.program(100.0, vtbi) == Error.NONE


@pytest.mark.req("SRS-004")
@pytest.mark.tc("TC-004-02")
@pytest.mark.parametrize(("rate", "needs_confirm"), [(300.0, False), (300.1, True)])
def test_soft_limit_boundary(dut: BenchAdapter, rate: float, needs_confirm: bool) -> None:
    """300.0 mL/h starts without confirmation; 300.1 mL/h requires it.

    Preconditions:
    - Bench powered; pump in IDLE, not programmed
    - Parameter: rate 300.0 / 300.1 mL/h, no confirmation
    Steps:
    1. Program the rate under test without confirmation; prime | Pump in IDLE, primed
    2. Send START | 300.0: accepted. 300.1: rejected with CONFIRMATION_REQUIRED
    """
    assert dut.program(rate, 100.0) == Error.NONE
    assert dut.command("prime") == Error.NONE
    dut.run_until(lambda: dut.state == State.IDLE, 10)
    expected = Error.CONFIRMATION_REQUIRED if needs_confirm else Error.NONE
    assert dut.command("start") == expected


@pytest.mark.req("SRS-103")
@pytest.mark.tc("TC-103-02")
@pytest.mark.parametrize(("bubble_ul", "alarm"), [(49.0, False), (50.0, True)])
def test_air_bubble_threshold(dut: BenchAdapter, bubble_ul: float, alarm: bool) -> None:
    """A 49 µL bubble is tolerated; a 50 µL bubble raises AIR_IN_LINE.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    - Parameter: bubble 49 µL / 50 µL
    Steps:
    1. Inject the air bubble under test; wait 1 s | 49 µL: no AIR_IN_LINE. 50 µL: AIR_IN_LINE raised
    """
    start_infusion(dut)
    dut.inject("air_bubble", volume_ul=bubble_ul)
    dut.run(1.0)
    assert (AlarmId.AIR_IN_LINE in dut.active_alarms()) is alarm


@pytest.mark.req("SRS-105")
@pytest.mark.tc("TC-105-02")
def test_motor_deviation_within_tolerance(infusing: BenchAdapter) -> None:
    """An 8 % motor deviation (inside the 10 % tolerance) does not raise MOTOR_FAULT.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject motor drift ×1.08 (inside the 10 % tolerance) | —
    2. Run 30 s | No MOTOR_FAULT; pump stays INFUSING
    """
    infusing.inject("motor_drift", factor=1.08)
    infusing.run(30)
    assert AlarmId.MOTOR_FAULT not in infusing.active_alarms()
    assert infusing.state == State.INFUSING


@pytest.mark.req("SRS-108")
@pytest.mark.tc("TC-108-02")
def test_short_controller_stall_tolerated(infusing: BenchAdapter) -> None:
    """A 0.4 s controller stall (below the 0.5 s watchdog) does not stop the pump.

    Preconditions:
    - Pump programmed 100 mL/h, VTBI 500 mL, primed and infusing for 10 s (steady state)
    Steps:
    1. Inject a 0.4 s controller hang (below the 0.5 s watchdog) | —
    2. Run 2 s | No WATCHDOG alarm; pump stays INFUSING
    """
    infusing.inject("controller_hang", duration_s=0.4)
    infusing.run(2)
    assert AlarmId.WATCHDOG not in infusing.active_alarms()
    assert infusing.state == State.INFUSING
