"""Tool qualification: the browser CAN fallback must match cantools bit for bit."""

from __future__ import annotations

import itertools

import cantools
import pytest

from pump import canlite
from pump.can_interface import dbc_text

FULL = cantools.database.load_string(dbc_text(), database_format="dbc")
LITE = canlite.Database(dbc_text())


def test_same_messages_and_signals() -> None:
    assert {m.name: m.frame_id for m in FULL.messages} == {m.name: m.frame_id for m in LITE.messages}
    for m in FULL.messages:
        lite = LITE.get_message_by_name(m.name)
        assert [s.name for s in m.signals] == [s.name for s in lite.signals]


@pytest.mark.parametrize("name", ["PUMP_CMD", "PUMP_STATUS", "PUMP_ALARM"])
def test_encode_decode_identical(name: str) -> None:
    full, lite = FULL.get_message_by_name(name), LITE.get_message_by_name(name)
    samples = {"Rate": [0, 1.0, 123.4, 500.0, 6553.5], "Pressure": [0, 30.1, 312.7], "VolumeInfused": [0, 42.3]}
    for combo in itertools.islice(itertools.product(*[samples.get(s.name, [0, 1]) for s in full.signals]), 200):
        values = {s.name: v for s, v in zip(full.signals, combo, strict=True)}
        values = {k: min(v, full.get_signal_by_name(k).maximum or v) for k, v in values.items()}
        data = full.encode(values)
        assert lite.encode(values) == data
        decoded = full.decode(data, decode_choices=False)
        assert lite.decode(data) == pytest.approx({k: float(v) for k, v in decoded.items()})


def test_virtual_bus_broadcast() -> None:
    a, b, c = canlite.VirtualBus("t"), canlite.VirtualBus("t"), canlite.VirtualBus("t")
    a.send(canlite.RawMessage(0x100, b"\x01"))
    assert b.recv() is not None and c.recv() is not None and a.recv() is None
    for node in (a, b, c):
        node.shutdown()


def test_bench_runs_on_lite_stack(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole bench works on the fallback stack (what the browser panel uses)."""
    import pump.can_interface as ci
    from pump.bench import SilBench
    from pump.controller import State

    monkeypatch.setattr(ci, "HAVE_CAN_LIBS", False)
    monkeypatch.setattr(ci.load_dbc, "__defaults__", (True,))
    with SilBench() as bench:
        assert bench.can_pump.lite
        c = bench.controller
        c.program(100.0, 50.0)
        c.prime()
        bench.run_until(lambda: c.primed, 10)
        c.start()
        bench.run(2)
        status = [f for f in bench.trace if f.name == "PUMP_STATUS"][-1]
        assert int(status.signals["State"]) == State.INFUSING
        assert status.signals["Rate"] == pytest.approx(100.0, rel=0.02)
