"""CAN interface on a python-can virtual bus, decoded with the DBC (the 'CANoe' layer).

The same code runs on real Vector hardware by changing the bus interface
(e.g. ``can.Bus(interface="vector", channel=0)``).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from importlib import resources
from typing import Any

try:  # full toolchain (CI, Codespaces)
    import can
    import cantools

    HAVE_CAN_LIBS = True
except ImportError:  # pragma: no cover - browser panel (Pyodide): qualified fallback
    HAVE_CAN_LIBS = False

from pump import canlite

ID_CMD = 0x100
ID_STATUS = 0x200
ID_ALARM = 0x300


class Command(IntEnum):
    NONE = 0
    PROGRAM = 1
    PRIME = 2
    START = 3
    PAUSE = 4
    RESUME = 5
    STOP = 6
    ACKNOWLEDGE = 7
    SILENCE = 8


def dbc_text() -> str:
    return resources.files("pump").joinpath("pump.dbc").read_text(encoding="utf-8")


def load_dbc(lite: bool = not HAVE_CAN_LIBS) -> Any:
    if lite:
        return canlite.Database(dbc_text())
    return cantools.database.load_string(dbc_text(), database_format="dbc")


@dataclass(frozen=True)
class Frame:
    """A decoded CAN frame stamped with simulated time."""

    time: float
    name: str
    signals: dict[str, float]


class CanNode:
    def __init__(self, channel: str, dbc: Any | None = None) -> None:
        self.db = dbc if dbc is not None else load_dbc()
        self.lite = not HAVE_CAN_LIBS
        self.bus: Any = (
            canlite.VirtualBus(channel)
            if self.lite
            else can.Bus(interface="virtual", channel=channel, receive_own_messages=False)
        )

    def send(self, name: str, **signals: float) -> None:
        msg = self.db.get_message_by_name(name)
        data = msg.encode({s.name: signals.get(s.name, 0) for s in msg.signals})
        frame = canlite.RawMessage if self.lite else can.Message
        self.bus.send(frame(arbitration_id=msg.frame_id, data=data, is_extended_id=False))

    def receive_all(self, now: float) -> list[Frame]:
        frames: list[Frame] = []
        while (raw := self.bus.recv(timeout=0)) is not None:
            msg = self.db.get_message_by_frame_id(raw.arbitration_id)
            decoded = msg.decode(raw.data, decode_choices=False)
            frames.append(Frame(now, msg.name, {k: float(v) for k, v in decoded.items()}))
        return frames

    def shutdown(self) -> None:
        self.bus.shutdown()
