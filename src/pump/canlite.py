"""Minimal DBC codec and in-memory CAN bus — browser fallback for ``cantools`` / ``python-can``.

Used only where those libraries cannot load (the in-browser bench panel). Supports the subset
``pump.dbc`` uses: standard IDs, little-endian unsigned signals, factor/offset scaling.
Qualified against ``cantools`` by ``tests/unit/test_canlite_parity.py`` (identical encode/decode).
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field

_BO = re.compile(r"^BO_\s+(\d+)\s+(\w+)\s*:\s*(\d+)")
_SG = re.compile(r"^\s*SG_\s+(\w+)\s*:\s*(\d+)\|(\d+)@1\+\s*\(([-\d.eE]+),([-\d.eE]+)\)")


@dataclass
class Signal:
    name: str
    start: int
    length: int
    scale: float
    offset: float


@dataclass
class Message:
    frame_id: int
    name: str
    length: int
    signals: list[Signal] = field(default_factory=list)

    def encode(self, values: dict[str, float]) -> bytes:
        raw = 0
        for s in self.signals:
            value = int(round((float(values.get(s.name, 0)) - s.offset) / s.scale))
            value = max(0, min(value, (1 << s.length) - 1))
            raw |= value << s.start
        return raw.to_bytes(self.length, "little")

    def decode(self, data: bytes, decode_choices: bool = False) -> dict[str, float]:
        raw = int.from_bytes(bytes(data[: self.length]), "little")
        out: dict[str, float] = {}
        for s in self.signals:
            value = (raw >> s.start) & ((1 << s.length) - 1)
            scaled = value * s.scale + s.offset
            out[s.name] = int(scaled) if s.scale == 1 and s.offset == 0 else round(scaled, 6)
        return out


class Database:
    def __init__(self, text: str) -> None:
        self.messages: list[Message] = []
        current: Message | None = None
        for line in text.splitlines():
            if m := _BO.match(line):
                current = Message(int(m.group(1)), m.group(2), int(m.group(3)))
                self.messages.append(current)
            elif (m := _SG.match(line)) and current is not None:
                current.signals.append(
                    Signal(m.group(1), int(m.group(2)), int(m.group(3)), float(m.group(4)), float(m.group(5)))
                )
            elif not line.strip():
                current = None

    def get_message_by_name(self, name: str) -> Message:
        return next(m for m in self.messages if m.name == name)

    def get_message_by_frame_id(self, frame_id: int) -> Message:
        return next(m for m in self.messages if m.frame_id == frame_id)


@dataclass
class RawMessage:
    arbitration_id: int
    data: bytes
    is_extended_id: bool = False


class VirtualBus:
    """In-memory broadcast bus: every node on a channel receives frames sent by the others."""

    _channels: dict[str, list[VirtualBus]] = {}

    def __init__(self, channel: str) -> None:
        self.channel = channel
        self.queue: deque[RawMessage] = deque()
        VirtualBus._channels.setdefault(channel, []).append(self)

    def send(self, msg: RawMessage) -> None:
        for node in VirtualBus._channels[self.channel]:
            if node is not self:
                node.queue.append(msg)

    def recv(self, timeout: float = 0) -> RawMessage | None:
        return self.queue.popleft() if self.queue else None

    def shutdown(self) -> None:
        nodes = VirtualBus._channels.get(self.channel, [])
        if self in nodes:
            nodes.remove(self)
