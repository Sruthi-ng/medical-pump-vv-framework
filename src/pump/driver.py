"""Motor driver — the independent safety layer (SRS-106 hard limit, SRS-108 watchdog).

In a real pump this would be a separate safety microcontroller. It does not trust the
main controller: it enforces the hard rate limit and stops the motor if the controller
stops servicing the watchdog.
"""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum


class DriverFault(StrEnum):
    HARD_LIMIT = "hard_limit"
    WATCHDOG = "watchdog"


class MotorDriver:
    def __init__(
        self,
        hard_limit_mlh: float,
        watchdog_timeout_s: float,
        on_fault: Callable[[DriverFault, float], None] | None = None,
    ) -> None:
        self.hard_limit_mlh = hard_limit_mlh
        self.watchdog_timeout_s = watchdog_timeout_s
        self.on_fault = on_fault
        self.output_mlh = 0.0
        self.fault: DriverFault | None = None
        self._last_kick = 0.0

    def command(self, rate_mlh: float) -> bool:
        """Request a signed motor rate. Returns False if refused."""
        if self.fault is not None:
            self.output_mlh = 0.0
            return False
        if abs(rate_mlh) > self.hard_limit_mlh:
            self._trip(DriverFault.HARD_LIMIT, self._last_kick)
            return False
        self.output_mlh = rate_mlh
        return True

    def stop(self) -> None:
        self.output_mlh = 0.0

    def kick(self, now: float) -> None:
        self._last_kick = now

    def tick(self, now: float) -> None:
        if self.fault is None and now - self._last_kick >= self.watchdog_timeout_s:
            self._trip(DriverFault.WATCHDOG, now)

    def reset(self, now: float) -> None:
        """Clear a latched fault (only after the alarm is acknowledged)."""
        self.fault = None
        self._last_kick = now

    def _trip(self, fault: DriverFault, now: float) -> None:
        """Stop the motor and report the fault with the driver's own timestamp."""
        self.output_mlh = 0.0
        self.fault = fault
        if self.on_fault is not None:
            self.on_fault(fault, now)
