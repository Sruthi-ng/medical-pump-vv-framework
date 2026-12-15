"""Alarm manager — priorities, latching, silence and re-escalation.

Modelled on IEC 60601-1-8 (alarm systems) and IEC 60601-2-24 (infusion pumps).
Implements SRS-201, SRS-202, SRS-203.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import IntEnum, StrEnum


class Priority(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class AlarmId(IntEnum):
    OCCLUSION = 1
    AIR_IN_LINE = 2
    PRESSURE_SENSOR_FAULT = 3
    MOTOR_FAULT = 4
    RESERVOIR_EMPTY = 5
    WATCHDOG = 6
    RESERVOIR_LOW = 10
    PAUSE_REMINDER = 11
    INFUSION_COMPLETE = 20


PRIORITY: dict[AlarmId, Priority] = {
    AlarmId.OCCLUSION: Priority.HIGH,
    AlarmId.AIR_IN_LINE: Priority.HIGH,
    AlarmId.PRESSURE_SENSOR_FAULT: Priority.HIGH,
    AlarmId.MOTOR_FAULT: Priority.HIGH,
    AlarmId.RESERVOIR_EMPTY: Priority.HIGH,
    AlarmId.WATCHDOG: Priority.HIGH,
    AlarmId.RESERVOIR_LOW: Priority.MEDIUM,
    AlarmId.PAUSE_REMINDER: Priority.MEDIUM,
    AlarmId.INFUSION_COMPLETE: Priority.LOW,
}


class EventKind(StrEnum):
    RAISED = "raised"
    CONDITION_CLEARED = "condition_cleared"
    ACKNOWLEDGED = "acknowledged"
    CLEARED = "cleared"
    SILENCED = "silenced"
    REANNUNCIATED = "reannunciated"


@dataclass
class Alarm:
    id: AlarmId
    priority: Priority
    raised_at: float
    condition_active: bool = True
    acknowledged: bool = False


@dataclass(frozen=True)
class AlarmEvent:
    time: float
    kind: EventKind
    alarm: AlarmId | None
    priority: Priority | None


Listener = Callable[[AlarmEvent], None]


class AlarmManager:
    def __init__(self, silence_max_s: float = 120.0) -> None:
        self.silence_max_s = silence_max_s
        self._active: dict[AlarmId, Alarm] = {}
        self._silenced_until: float | None = None
        self.events: list[AlarmEvent] = []
        self._listeners: list[Listener] = []

    def subscribe(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def _emit(self, now: float, kind: EventKind, alarm: AlarmId | None) -> None:
        event = AlarmEvent(now, kind, alarm, PRIORITY[alarm] if alarm is not None else None)
        self.events.append(event)
        for listener in self._listeners:
            listener(event)

    # ------------------------------------------------------------- conditions
    def raise_alarm(self, now: float, alarm_id: AlarmId) -> None:
        existing = self._active.get(alarm_id)
        if existing is not None:
            if not existing.condition_active:
                existing.condition_active = True
                existing.acknowledged = False
            return
        self._active[alarm_id] = Alarm(alarm_id, PRIORITY[alarm_id], now)
        self._emit(now, EventKind.RAISED, alarm_id)

    def condition_cleared(self, now: float, alarm_id: AlarmId) -> None:
        alarm = self._active.get(alarm_id)
        if alarm is None or not alarm.condition_active:
            return
        alarm.condition_active = False
        self._emit(now, EventKind.CONDITION_CLEARED, alarm_id)
        # SRS-203: only high-priority alarms latch until acknowledged
        if alarm.priority != Priority.HIGH or alarm.acknowledged:
            self._remove(now, alarm_id)

    def acknowledge_all(self, now: float) -> None:
        for alarm in list(self._active.values()):
            if not alarm.acknowledged:
                alarm.acknowledged = True
                self._emit(now, EventKind.ACKNOWLEDGED, alarm.id)
            if not alarm.condition_active:
                self._remove(now, alarm.id)

    def _remove(self, now: float, alarm_id: AlarmId) -> None:
        del self._active[alarm_id]
        self._emit(now, EventKind.CLEARED, alarm_id)
        if not self._active:
            self._silenced_until = None

    # ------------------------------------------------------------- silence
    def silence(self, now: float) -> None:
        if self._active:
            self._silenced_until = now + self.silence_max_s
            self._emit(now, EventKind.SILENCED, None)

    def tick(self, now: float) -> None:
        if self._silenced_until is not None and now >= self._silenced_until:
            self._silenced_until = None
            if self._active:
                self._emit(now, EventKind.REANNUNCIATED, None)

    # ------------------------------------------------------------- queries
    @property
    def active(self) -> list[Alarm]:
        return sorted(self._active.values(), key=lambda a: (-a.priority, a.raised_at))

    def is_active(self, alarm_id: AlarmId) -> bool:
        return alarm_id in self._active

    def highest(self) -> Alarm | None:
        return self.active[0] if self._active else None

    @property
    def has_high(self) -> bool:
        return any(a.priority == Priority.HIGH for a in self._active.values())

    @property
    def audible(self) -> bool:
        return bool(self._active) and self._silenced_until is None

    @property
    def silenced(self) -> bool:
        return self._silenced_until is not None
