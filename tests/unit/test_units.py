"""Unit tests (IEC 62304 software unit verification) for individual modules."""

from __future__ import annotations

import pytest

from pump.__main__ import SCENARIOS, main
from pump.alarms import PRIORITY, AlarmId, AlarmManager, EventKind, Priority
from pump.clock import VirtualClock
from pump.driver import DriverFault, MotorDriver
from pump.faults import Fault


def test_every_alarm_has_one_priority() -> None:
    assert set(PRIORITY) == set(AlarmId)
    assert all(isinstance(p, Priority) for p in PRIORITY.values())


def test_clock_rejects_non_positive_step() -> None:
    with pytest.raises(ValueError):
        VirtualClock().advance(0)


def test_alarm_manager_lifecycle() -> None:
    am = AlarmManager(silence_max_s=10)
    am.silence(0.0)  # nothing to silence
    assert not am.silenced
    am.raise_alarm(1.0, AlarmId.RESERVOIR_LOW)
    am.raise_alarm(1.5, AlarmId.RESERVOIR_LOW)  # duplicate ignored
    assert [e.kind for e in am.events] == [EventKind.RAISED]
    am.condition_cleared(2.0, AlarmId.RESERVOIR_LOW)  # medium: clears without ack
    assert not am.active
    am.condition_cleared(2.0, AlarmId.OCCLUSION)  # unknown: no-op
    am.raise_alarm(3.0, AlarmId.OCCLUSION)
    am.acknowledge_all(3.5)
    am.condition_cleared(4.0, AlarmId.OCCLUSION)  # acknowledged: clears immediately
    assert not am.active


def test_alarm_retriggers_after_condition_returns() -> None:
    am = AlarmManager()
    am.raise_alarm(0.0, AlarmId.AIR_IN_LINE)
    am.condition_cleared(1.0, AlarmId.AIR_IN_LINE)
    am.raise_alarm(2.0, AlarmId.AIR_IN_LINE)
    am.acknowledge_all(3.0)
    assert am.is_active(AlarmId.AIR_IN_LINE)


def test_driver_hard_limit_and_reset() -> None:
    faults: list[DriverFault] = []
    drv = MotorDriver(500.0, 0.5, on_fault=lambda f, _t: faults.append(f))
    assert drv.command(-200.0)
    assert not drv.command(600.0)
    assert faults == [DriverFault.HARD_LIMIT]
    assert not drv.command(100.0)  # latched
    drv.reset(1.0)
    assert drv.command(100.0)


def test_fault_enum_dispatch_covers_all_faults() -> None:
    assert {f.value for f in Fault} == {
        "occlusion",
        "air_bubble",
        "pressure_sensor_stuck",
        "motor_drift",
        "controller_hang",
        "corrupt_rate_command",
    }


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_demo_cli_scenarios(scenario: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert main([scenario]) == 0
    assert "final state" in capsys.readouterr().out


def test_demo_cli_unknown_scenario() -> None:
    assert main(["nope"]) == 2


def test_watchdog_fault_reports_driver_time() -> None:
    """The watchdog timestamps its own trip (the hung controller's clock is stale)."""
    seen: list[tuple[DriverFault, float]] = []
    drv = MotorDriver(500.0, 0.5, on_fault=lambda f, t: seen.append((f, t)))
    drv.kick(10.0)
    drv.tick(10.49)
    drv.tick(10.5)
    assert seen == [(DriverFault.WATCHDOG, 10.5)]
