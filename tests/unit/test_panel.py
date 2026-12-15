"""Unit tests for the interactive bench panel session (manual-test tooling)."""

from __future__ import annotations

import json

from pump.panel import PanelSession


def test_manual_session_occlusion_flow() -> None:
    s = PanelSession()
    assert json.loads(s.step(0.1))["power"] is False
    s.power(True)
    s.command("program", rate=100.0, vtbi=50.0)
    s.command("prime")
    s.step(4.0)
    s.command("start")
    snap = json.loads(s.step(5.0))
    assert snap["display"]["state"] == "INFUSING"
    assert abs(snap["display"]["rate"] - 100.0) < 2
    s.fault("occlusion_on")
    snap = json.loads(s.step(15.0))
    assert any(a["name"] == "OCCLUSION" for a in snap["alarms"])
    assert snap["display"]["state"] == "ALARM"
    s.command("silence")
    assert json.loads(s.step(0.2))["silenced"] is True
    s.fault("occlusion_off")
    s.step(15.0)
    s.command("acknowledge")
    snap = json.loads(s.step(0.3))
    assert snap["alarms"] == []
    assert snap["display"]["state"] == "PAUSED"
    for name, value in [
        ("air_bubble", 80.0),
        ("sensor_stuck", 0.0),
        ("sensor_ok", 0.0),
        ("motor_drift", 1.0),
        ("controller_hang", 0.2),
        ("corrupt_command", 900.0),
        ("reservoir", 100.0),
        ("nope", 0.0),
    ]:
        s.fault(name, value)
    s.power(False)
    s.command("start")  # ignored while off
    s.fault("air_bubble", 1.0)  # ignored while off
    log = json.loads(s.export_log())
    assert log["entries"][0]["text"].startswith("bench power ON")
    assert any("OCCLUSION" in e["text"] for e in log["entries"])
    assert log["entries"][-1]["text"] == "bench power OFF"
    s.power(True)
    assert json.loads(s.step(0.2))["t"] > log["session_time_s"]
    s.power(False)
