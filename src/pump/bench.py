"""SIL bench — wires the device under test to the plant model, CAN bus and fault injector.

This is the software equivalent of a HIL rack: the controller runs against a simulated
plant, a tester node observes the CAN bus, and faults can be injected at any time.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

from pump.alarms import AlarmEvent, AlarmManager
from pump.can_interface import CanNode, Command, Frame, load_dbc
from pump.clock import VirtualClock
from pump.config import PumpConfig
from pump.controller import PumpController
from pump.driver import MotorDriver
from pump.faults import FaultInjector
from pump.plant import PumpPlant


class SilBench:
    def __init__(
        self,
        config: PumpConfig | None = None,
        reservoir_ml: float = 250.0,
        seed: int = 42,
        notifier: Callable[[AlarmEvent], None] | None = None,
    ) -> None:
        self.cfg = config or PumpConfig()
        self.clock = VirtualClock()
        self.plant = PumpPlant(reservoir_ml=reservoir_ml, seed=seed)
        self.driver = MotorDriver(self.cfg.hard_limit_mlh, self.cfg.watchdog_timeout_s)
        self.alarms = AlarmManager(self.cfg.silence_max_s)
        channel = f"pump-{uuid.uuid4().hex[:8]}"
        dbc = load_dbc()
        self.can_pump = CanNode(channel, dbc)
        self.can_tester = CanNode(channel, dbc)
        self.controller = PumpController(self.plant, self.driver, self.alarms, self.can_pump, self.cfg)
        if notifier is not None:
            self.alarms.subscribe(notifier)
        self.faults = FaultInjector(self)
        self.hang_until = 0.0
        self.trace: list[Frame] = []  # CAN trace as seen by the tester node

    # ----------------------------------------------------------------- stepping
    def step(self) -> None:
        dt = self.cfg.tick_s
        self.clock.advance(dt)
        now = self.clock.now
        self.plant.step(dt, self.driver.output_mlh)
        self.driver.tick(now)
        if now >= self.hang_until:
            self.controller.tick(now)
        self.trace.extend(self.can_tester.receive_all(now))

    def run(self, seconds: float) -> None:
        for _ in range(round(seconds / self.cfg.tick_s)):
            self.step()

    def run_until(self, condition: Callable[[], bool], timeout_s: float) -> float | None:
        """Step until ``condition`` is true. Returns elapsed time, or None on timeout."""
        start = self.clock.now
        for _ in range(round(timeout_s / self.cfg.tick_s)):
            self.step()
            if condition():
                return round(self.clock.now - start, 6)
        return None

    # ----------------------------------------------------------------- tester
    def send_command(self, command: Command, **signals: Any) -> None:
        self.can_tester.send("PUMP_CMD", Command=int(command), **signals)

    def close(self) -> None:
        self.can_pump.shutdown()
        self.can_tester.shutdown()

    def __enter__(self) -> SilBench:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
