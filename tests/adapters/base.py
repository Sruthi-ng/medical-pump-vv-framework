"""Test bench adapter interface.

Tests talk ONLY to this interface, never to the simulator directly. That is what makes the
suite portable: the same tests run on the SIL bench today and on a HIL rig tomorrow by
swapping the adapter (see ``hil.py``).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Any

from pump.alarms import AlarmId
from pump.can_interface import Frame
from pump.controller import Error, State


class BenchAdapter(ABC):
    # ---------------------------------------------------------- time
    @property
    @abstractmethod
    def now(self) -> float: ...

    @abstractmethod
    def run(self, seconds: float) -> None: ...

    @abstractmethod
    def run_until(self, condition: Callable[[], bool], timeout_s: float) -> float | None: ...

    # ---------------------------------------------------------- commands (CAN PUMP_CMD)
    @abstractmethod
    def program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Error: ...

    @abstractmethod
    def command(self, name: str) -> Error: ...

    @abstractmethod
    def ui_program(self, rate_mlh: float, vtbi_ml: float, confirm: bool = False) -> Error:
        """Program via the user interface (finer resolution than the CAN frame)."""

    # ---------------------------------------------------------- observation (CAN)
    @abstractmethod
    def status(self) -> dict[str, float]: ...

    @abstractmethod
    def sync(self) -> None:
        """Wait for the next cyclic status frame (state is reported every 100 ms)."""

    @property
    def state(self) -> State:
        return State(int(self.status()["State"]))

    @abstractmethod
    def frames(self, name: str | None = None) -> list[Frame]: ...

    @abstractmethod
    def active_alarms(self) -> set[AlarmId]: ...

    @abstractmethod
    def highest_alarm(self) -> AlarmId | None: ...

    @abstractmethod
    def audible(self) -> bool: ...

    # ---------------------------------------------------------- measurement equipment
    @abstractmethod
    def measure_delivered_ml(self) -> float:
        """Gravimetric scale at the patient end of the line."""

    @abstractmethod
    def measure_pressure(self) -> float:
        """Reference pressure transducer (independent of the pump's own sensor)."""

    @abstractmethod
    def motor_output(self) -> float:
        """Motor drive output (current probe on a real rig)."""

    @abstractmethod
    def set_reservoir(self, volume_ml: float) -> None: ...

    # ---------------------------------------------------------- fault insertion
    @abstractmethod
    def inject(self, fault: str, **kwargs: Any) -> None: ...

    @abstractmethod
    def close(self) -> None: ...
