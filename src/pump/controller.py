"""Pump controller — the device software under test.

State machine (SRS-007):

    IDLE --prime--> PRIMING --(done)--> IDLE --start--> INFUSING <--pause/resume--> PAUSED
      ^                                                   |  \\
      |                                       VTBI reached |   high-priority alarm
      +------------------- stop --------------- COMPLETE <-+    \\--> ALARM --(cleared+ack)--> PAUSED
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import IntEnum

from pump.alarms import AlarmEvent, AlarmId, AlarmManager
from pump.can_interface import ID_CMD, CanNode, Command
from pump.config import PumpConfig
from pump.driver import DriverFault, MotorDriver
from pump.plant import PumpPlant


class State(IntEnum):
    IDLE = 0
    PRIMING = 1
    INFUSING = 2
    PAUSED = 3
    ALARM = 4
    COMPLETE = 5


class Error(IntEnum):
    NONE = 0
    RATE_OUT_OF_RANGE = 1
    VTBI_OUT_OF_RANGE = 2
    INVALID_IN_STATE = 3
    NOT_PRIMED = 4
    CONFIRMATION_REQUIRED = 5
    ALARM_ACTIVE = 6
    NOT_PROGRAMMED = 7


@dataclass(frozen=True)
class Result:
    ok: bool
    error: Error = Error.NONE


OK = Result(True)


class PumpController:
    def __init__(
        self,
        plant: PumpPlant,
        driver: MotorDriver,
        alarms: AlarmManager,
        can_node: CanNode | None = None,
        config: PumpConfig | None = None,
    ) -> None:
        self.cfg = config or PumpConfig()
        self.plant = plant
        self.driver = driver
        self.alarms = alarms
        self.can = can_node
        self.driver.on_fault = self._on_driver_fault

        self.state = State.IDLE
        self.last_error = Error.NONE
        self.rate_mlh: float | None = None
        self.vtbi_ml: float | None = None
        self.confirmed = False
        self.primed = False
        self.volume_infused_ml = 0.0

        self.now = 0.0
        self._priming_until = 0.0
        self._paused_since: float | None = None
        self._pressure_window: deque[tuple[float, float]] = deque()
        self._filter_window: deque[tuple[float, float]] = deque()
        self._occlusion_since: float | None = None
        self._motor_dev_since: float | None = None
        self._backing_off = False
        self.filtered_pressure = 0.0
        self.measured_rate = 0.0
        self._status_counter = 0
        self._next_status = 0.0
        self._pending_alarm_frames: list[AlarmEvent] = []
        self.alarms.subscribe(self._pending_alarm_frames.append)

    # ================================================================ commands
    def _fail(self, error: Error) -> Result:
        self.last_error = error
        return Result(False, error)

    def _ok(self) -> Result:
        self.last_error = Error.NONE
        return OK

    def program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Result:
        """SRS-001, SRS-002, SRS-003, SRS-004."""
        if self.state not in (State.IDLE, State.PAUSED, State.COMPLETE):
            return self._fail(Error.INVALID_IN_STATE)
        steps = round(rate_mlh / self.cfg.rate_step_mlh, 6)
        if not self.cfg.rate_min_mlh <= rate_mlh <= self.cfg.rate_max_mlh or abs(steps - round(steps)) > 1e-6:
            return self._fail(Error.RATE_OUT_OF_RANGE)
        if not self.cfg.vtbi_min_ml <= vtbi_ml <= self.cfg.vtbi_max_ml:
            return self._fail(Error.VTBI_OUT_OF_RANGE)
        self.rate_mlh = rate_mlh
        self.vtbi_ml = vtbi_ml
        self.confirmed = confirm
        if self.state == State.COMPLETE:
            self.state = State.IDLE
            self.volume_infused_ml = 0.0
            self.alarms.condition_cleared(self.now, AlarmId.INFUSION_COMPLETE)
        return self._ok()

    def prime(self) -> Result:
        """SRS-008."""
        if self.state != State.IDLE:
            return self._fail(Error.INVALID_IN_STATE)
        self.state = State.PRIMING
        self._priming_until = self.now + self.cfg.priming_time_s
        return self._ok()

    def start(self) -> Result:
        """SRS-004, SRS-007, SRS-008."""
        if self.state != State.IDLE:
            return self._fail(Error.INVALID_IN_STATE)
        if self.rate_mlh is None or self.vtbi_ml is None:
            return self._fail(Error.NOT_PROGRAMMED)
        if not self.primed:
            return self._fail(Error.NOT_PRIMED)
        if self.rate_mlh > self.cfg.soft_limit_mlh and not self.confirmed:
            return self._fail(Error.CONFIRMATION_REQUIRED)
        if self.alarms.has_high:
            return self._fail(Error.ALARM_ACTIVE)
        self._enter_infusing()
        return self._ok()

    def pause(self) -> Result:
        if self.state != State.INFUSING:
            return self._fail(Error.INVALID_IN_STATE)
        self._stop_motor()
        self.state = State.PAUSED
        self._paused_since = self.now
        return self._ok()

    def resume(self) -> Result:
        if self.state != State.PAUSED:
            return self._fail(Error.INVALID_IN_STATE)
        if self.alarms.has_high:
            return self._fail(Error.ALARM_ACTIVE)
        self._leave_paused()
        self._enter_infusing()
        return self._ok()

    def stop(self) -> Result:
        self._stop_motor()
        if self.state == State.PAUSED:
            self._leave_paused()
        if self.state in (State.INFUSING, State.PAUSED, State.PRIMING):
            self.state = State.IDLE
            return self._ok()
        return self._fail(Error.INVALID_IN_STATE)

    def acknowledge(self) -> Result:
        """SRS-203: acknowledge alarms; latched ones clear once their condition is gone."""
        if self.driver.fault is not None:
            # driver faults are latched in the driver; acknowledging resets the driver
            alarm = AlarmId.WATCHDOG if self.driver.fault == DriverFault.WATCHDOG else AlarmId.MOTOR_FAULT
            self.driver.reset(self.now)
            self.alarms.condition_cleared(self.now, alarm)
        self.alarms.acknowledge_all(self.now)
        return self._ok()

    def silence(self) -> Result:
        """SRS-202."""
        self.alarms.silence(self.now)
        return self._ok()

    # ================================================================ cycle
    def tick(self, now: float) -> None:
        dt = now - self.now if now > self.now else self.cfg.tick_s
        self.now = now
        self._process_can()

        pressure = self.plant.read_pressure()
        self.measured_rate = self.plant.read_motor_rate()
        air_ul = self.plant.read_air_ul()
        reservoir = self.plant.read_reservoir()
        self._filter_pressure(pressure)

        if self.state == State.PRIMING and now >= self._priming_until:
            self._stop_motor()
            self.primed = True
            self.state = State.IDLE
        elif self.state == State.PRIMING:
            self.driver.command(self.cfg.priming_rate_mlh)

        if self.state == State.INFUSING:
            self.volume_infused_ml += max(self.measured_rate, 0.0) * dt / 3600.0
            self._check_vtbi()

        self._monitor_pressure(pressure)
        self._monitor_air(air_ul)
        self._monitor_motor(dt)
        self._monitor_reservoir(reservoir)
        self._monitor_pause()
        self._run_backoff()
        self._update_alarm_state()

        self.alarms.tick(now)
        self.driver.kick(now)
        self._send_can()

    # ================================================================ monitors
    def _filter_pressure(self, pressure: float) -> None:
        self._filter_window.append((self.now, pressure))
        while self._filter_window[0][0] <= self.now - self.cfg.occlusion_filter_s:
            self._filter_window.popleft()
        self.filtered_pressure = sum(p for _, p in self._filter_window) / len(self._filter_window)

    def _monitor_pressure(self, pressure: float) -> None:
        """SRS-101 / SRS-104: all pressure-based monitoring in one place (CR-001 refactor)."""
        self._monitor_occlusion()
        self._monitor_pressure_plausibility(pressure)  # restored: lost in the CR-001 refactor (#3)

    def _monitor_occlusion(self) -> None:
        """SRS-101: filtered pressure above limit for the debounce time -> alarm."""
        if self.filtered_pressure > self.cfg.occlusion_limit_mmhg and self.driver.output_mlh > 0:
            if self._occlusion_since is None:
                self._occlusion_since = self.now
            if self.now - self._occlusion_since >= self.cfg.occlusion_debounce_s:
                self.alarms.raise_alarm(self.now, AlarmId.OCCLUSION)
                self._backing_off = True
                self._occlusion_since = None
        elif self.driver.output_mlh > 0:
            self._occlusion_since = None
        if (
            self.alarms.is_active(AlarmId.OCCLUSION)
            and not self._backing_off
            and self.filtered_pressure < self.cfg.backoff_target_mmhg
        ):
            self.alarms.condition_cleared(self.now, AlarmId.OCCLUSION)

    def _run_backoff(self) -> None:
        """SRS-102: reverse the motor until the line pressure is relieved."""
        if not self._backing_off:
            return
        if self.filtered_pressure < self.cfg.backoff_target_mmhg:
            self._backing_off = False
            self._stop_motor()
        else:
            self.driver.command(-self.cfg.backoff_rate_mlh)

    def _monitor_air(self, air_ul: float) -> None:
        """SRS-103."""
        if air_ul >= self.cfg.air_alarm_ul:
            self.alarms.raise_alarm(self.now, AlarmId.AIR_IN_LINE)
        elif self.alarms.is_active(AlarmId.AIR_IN_LINE) and self.driver.output_mlh == 0:
            # bubble has been handled (motor stopped); condition no longer present
            self.alarms.condition_cleared(self.now, AlarmId.AIR_IN_LINE)

    def _monitor_pressure_plausibility(self, pressure: float) -> None:
        """SRS-104: a live sensor always shows some variation while the motor runs."""
        if self.driver.output_mlh <= 0:
            self._pressure_window.clear()
            if self.driver.output_mlh == 0:
                # condition is re-evaluated when the motor runs again
                self.alarms.condition_cleared(self.now, AlarmId.PRESSURE_SENSOR_FAULT)
            return
        self._pressure_window.append((self.now, pressure))
        while self._pressure_window[0][0] < self.now - self.cfg.stuck_window_s:
            self._pressure_window.popleft()
        span = self._pressure_window[-1][0] - self._pressure_window[0][0]
        values = [p for _, p in self._pressure_window]
        if span >= self.cfg.stuck_window_s - 1e-9 and max(values) - min(values) < self.cfg.stuck_min_variation_mmhg:
            self.alarms.raise_alarm(self.now, AlarmId.PRESSURE_SENSOR_FAULT)

    def _monitor_motor(self, dt: float) -> None:
        """SRS-105."""
        commanded = self.driver.output_mlh
        if commanded <= 0 or self._backing_off:
            self._motor_dev_since = None
            if commanded == 0 and self.driver.fault is None:
                self.alarms.condition_cleared(self.now, AlarmId.MOTOR_FAULT)
            return
        if abs(self.measured_rate - commanded) > self.cfg.motor_tolerance * commanded:
            if self._motor_dev_since is None:
                self._motor_dev_since = self.now
            if self.now - self._motor_dev_since > self.cfg.motor_fault_time_s:
                self.alarms.raise_alarm(self.now, AlarmId.MOTOR_FAULT)
        else:
            self._motor_dev_since = None

    def _monitor_reservoir(self, reservoir_ml: float) -> None:
        """SRS-107."""
        if reservoir_ml < self.cfg.reservoir_empty_ml:
            self.alarms.raise_alarm(self.now, AlarmId.RESERVOIR_EMPTY)
        else:
            self.alarms.condition_cleared(self.now, AlarmId.RESERVOIR_EMPTY)
        if reservoir_ml < self.cfg.reservoir_low_ml:
            self.alarms.raise_alarm(self.now, AlarmId.RESERVOIR_LOW)
        else:
            self.alarms.condition_cleared(self.now, AlarmId.RESERVOIR_LOW)

    def _monitor_pause(self) -> None:
        """SRS-206."""
        if (
            self.state == State.PAUSED
            and self._paused_since is not None
            and self.now - self._paused_since > self.cfg.pause_reminder_s
        ):
            self.alarms.raise_alarm(self.now, AlarmId.PAUSE_REMINDER)

    def _check_vtbi(self) -> None:
        """SRS-009."""
        if self.vtbi_ml is not None and self.volume_infused_ml >= self.vtbi_ml:
            self._stop_motor()
            self.state = State.COMPLETE
            self.alarms.raise_alarm(self.now, AlarmId.INFUSION_COMPLETE)

    # ================================================================ helpers
    def _update_alarm_state(self) -> None:
        """Any high-priority alarm stops the motor and enters ALARM; leaves to PAUSED when cleared."""
        if self.alarms.has_high:
            if self.state in (State.INFUSING, State.PAUSED, State.PRIMING):
                if self.state == State.PAUSED:
                    self._leave_paused()
                self.state = State.ALARM
            if self.state == State.ALARM and not self._backing_off:
                self._stop_motor()
        elif self.state == State.ALARM:
            self.state = State.PAUSED
            self._paused_since = self.now

    def _on_driver_fault(self, fault: DriverFault, at: float) -> None:
        alarm = AlarmId.WATCHDOG if fault == DriverFault.WATCHDOG else AlarmId.MOTOR_FAULT
        self.alarms.raise_alarm(max(at, self.now), alarm)

    def _enter_infusing(self) -> None:
        assert self.rate_mlh is not None
        self.state = State.INFUSING
        self.driver.command(self.rate_mlh)

    def _leave_paused(self) -> None:
        self._paused_since = None
        self.alarms.condition_cleared(self.now, AlarmId.PAUSE_REMINDER)

    def _stop_motor(self) -> None:
        self.driver.stop()

    # ================================================================ CAN
    def _process_can(self) -> None:
        if self.can is None:
            return
        for frame in self.can.receive_all(self.now):
            if self.can.db.get_message_by_name(frame.name).frame_id != ID_CMD:
                continue
            s = frame.signals
            cmd = Command(int(s["Command"]))
            if cmd == Command.PROGRAM:
                self.program(round(s["Rate"], 1), s["Vtbi"], bool(s["Confirm"]))
            elif cmd == Command.PRIME:
                self.prime()
            elif cmd == Command.START:
                self.start()
            elif cmd == Command.PAUSE:
                self.pause()
            elif cmd == Command.RESUME:
                self.resume()
            elif cmd == Command.STOP:
                self.stop()
            elif cmd == Command.ACKNOWLEDGE:
                self.acknowledge()
            elif cmd == Command.SILENCE:
                self.silence()

    def _send_can(self) -> None:
        if self.can is None:
            self._pending_alarm_frames.clear()
            return
        for event in self._pending_alarm_frames:
            if event.alarm is None or event.priority is None:
                continue
            active = self.alarms.is_active(event.alarm)
            self.can.send(
                "PUMP_ALARM",
                AlarmId=int(event.alarm),
                Priority=int(event.priority),
                Active=int(active),
                Silenced=int(self.alarms.silenced),
            )
        self._pending_alarm_frames.clear()
        if self.now + 1e-9 >= self._next_status:
            self._next_status = round(self._next_status + self.cfg.status_period_s, 6)
            self._status_counter = (self._status_counter + 1) % 256
            self.can.send(
                "PUMP_STATUS",
                State=int(self.state),
                LastError=int(self.last_error),
                Rate=round(max(self.measured_rate, 0.0), 1),
                VolumeInfused=round(min(self.volume_infused_ml, 6553.5), 1),
                Pressure=round(min(max(self.filtered_pressure, 0.0), 6553.5), 1),
                Counter=self._status_counter,
            )
