"""Virtual clock: simulated time makes timing requirements deterministic and fast to test."""

from __future__ import annotations


class VirtualClock:
    def __init__(self) -> None:
        self._now = 0.0

    @property
    def now(self) -> float:
        return self._now

    def advance(self, dt: float) -> None:
        if dt <= 0:
            raise ValueError("dt must be positive")
        # round to the microsecond to avoid floating-point drift over long runs
        self._now = round(self._now + dt, 6)
