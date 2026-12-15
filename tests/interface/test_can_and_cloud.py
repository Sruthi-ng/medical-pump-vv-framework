"""Interface tests — CAN bus (DBC) and remote alarm notification (AWS SNS via moto)."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from moto import mock_aws

from pump.alarms import AlarmId, Priority
from pump.notifier import SnsNotifier
from tests.adapters.base import BenchAdapter
from tests.adapters.sil import SilAdapter
from tests.conftest import start_infusion


@pytest.mark.req("SRS-010")
@pytest.mark.tc("TC-010-01")
def test_status_frame_period(infusing: BenchAdapter) -> None:
    """PUMP_STATUS is broadcast every 100 ms ±10 ms with all signals present.

    Description:
    SRS-010: verify the cycle time and content of the PUMP_STATUS frame (ID 0x200).

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Frame = PUMP_STATUS (0x200), DLC 8
    - Cycle time = 100 ms

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. Record all PUMP_STATUS frames for 5 s on the tester node | ≥ 49 frames received
    7. Calculate the time between consecutive frames | Every gap = 100 ms ±10 ms
    8. Decode the latest frame with pump.dbc | Signals State, LastError, Rate, VolumeInfused, Pressure, Counter present; Rate = 100.0 mL/h ±2 %
    """
    t0 = infusing.now
    infusing.run(5)
    times = [f.time for f in infusing.frames("PUMP_STATUS") if f.time > t0]
    gaps = [b - a for a, b in zip(times, times[1:], strict=False)]
    assert len(times) >= 49
    assert all(0.09 <= g <= 0.11 for g in gaps)
    status = infusing.status()
    assert set(status) >= {"State", "Rate", "VolumeInfused", "Pressure", "Counter"}
    assert status["Rate"] == pytest.approx(100.0, rel=0.02)


@pytest.mark.req("SRS-010")
@pytest.mark.tc("TC-010-02")
def test_status_counter_increments(infusing: BenchAdapter) -> None:
    """The rolling counter increments by one per frame (detects lost frames).

    Description:
    SRS-010: verify the rolling counter of PUMP_STATUS, used to detect lost frames.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Signal = PUMP_STATUS.Counter (8 bit)

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. Decode PUMP_STATUS.Counter of the last 30 frames | Each value = previous + 1 (mod 256); no gaps, no repeats
    """
    counters = [int(f.signals["Counter"]) for f in infusing.frames("PUMP_STATUS")][-30:]
    assert all((b - a) % 256 == 1 for a, b in zip(counters, counters[1:], strict=False))


@pytest.mark.req("SRS-204")
@pytest.mark.tc("TC-204-01")
def test_alarm_frame_on_raise_and_clear(infusing: BenchAdapter) -> None:
    """PUMP_ALARM is sent within 100 ms of an alarm being raised and of it being cleared.

    Description:
    SRS-204: verify that PUMP_ALARM (ID 0x300) is sent within 100 ms when an alarm is raised and when it is cleared.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF

    Test data:
    - Frame = PUMP_ALARM (0x300)
    - Latency limit = 100 ms

    Steps:
    1. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    2. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    3. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    4. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    5. Let the pump run 10 s to reach steady state | PUMP_STATUS.Rate = 100.0 mL/h ±5 %; PUMP_STATUS.Pressure ≈ 30 mmHg; no PUMP_ALARM
    6. FIU: inject a 100 µL air bubble; start timer | —
    7. Wait for PUMP_ALARM with Active = 1 | Received ≤ 100 ms; AlarmId = 2 (AIR_IN_LINE), Priority = 3 (HIGH), Active = 1
    8. Send PUMP_CMD.Command = 7 (ACKNOWLEDGE); start timer | —
    9. Wait for PUMP_ALARM with Active = 0 | Received ≤ 100 ms; AlarmId = 2, Active = 0
    """
    t_inject = infusing.now
    infusing.inject("air_bubble", volume_ul=100.0)
    infusing.run(0.5)
    raised = [f for f in infusing.frames("PUMP_ALARM") if f.time > t_inject and f.signals["Active"] == 1]
    assert raised and raised[0].time - t_inject <= 0.1
    assert int(raised[0].signals["AlarmId"]) == AlarmId.AIR_IN_LINE
    assert int(raised[0].signals["Priority"]) == Priority.HIGH

    t_ack = infusing.now
    infusing.command("acknowledge")
    cleared = [f for f in infusing.frames("PUMP_ALARM") if f.time >= t_ack and f.signals["Active"] == 0]
    assert cleared and cleared[0].time - t_ack <= 0.1


@pytest.fixture
def sns_queue() -> Iterator[tuple[Any, str, str]]:
    """An SNS topic subscribed by an SQS queue, inside the moto AWS emulator (no real AWS)."""
    with mock_aws():
        sns = boto3.client("sns", region_name="eu-central-1")
        sqs = boto3.client("sqs", region_name="eu-central-1")
        topic = sns.create_topic(Name="pump-alarms")["TopicArn"]
        queue_url = sqs.create_queue(QueueName="nurse-station")["QueueUrl"]
        queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn)
        yield sns, topic, queue_url


def _received(queue_url: str) -> list[dict[str, Any]]:
    sqs = boto3.client("sqs", region_name="eu-central-1")
    msgs = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(json.loads(m["Body"])["Message"]) for m in msgs]


@pytest.mark.req("SRS-205")
@pytest.mark.tc("TC-205-01")
def test_high_alarm_published_to_sns(sns_queue: tuple[Any, str, str]) -> None:
    """A high-priority alarm reaches the nurse-station queue via SNS with all fields.

    Description:
    SRS-205: verify that a high-priority alarm is forwarded to the remote notification service (AWS SNS) and reaches a subscribed nurse-station queue.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF
    - Remote notification: AWS SNS emulated with moto (no account, no cost)

    Test data:
    - Region = eu-central-1 (emulated, no real AWS)
    - Device ID = PUMP-SIM-001

    Steps:
    1. Create SNS topic 'pump-alarms' and SQS queue 'nurse-station' in the moto AWS emulator; subscribe the queue | Subscription confirmed
    2. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    3. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    4. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    5. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    6. FIU: inject a 100 µL air bubble | AIR_IN_LINE (HIGH) raised
    7. Read messages from the 'nurse-station' queue | Exactly 1 message: alarm = AIR_IN_LINE, priority = HIGH, device_id = PUMP-SIM-001, timestamp_s present
    """
    sns, topic, queue_url = sns_queue
    dut = SilAdapter(notifier=SnsNotifier(sns, topic, device_id="PUMP-SIM-001"))
    try:
        start_infusion(dut)
        dut.inject("air_bubble", volume_ul=100.0)
        dut.run(0.5)
    finally:
        dut.close()
    messages = _received(queue_url)
    assert len(messages) == 1
    assert messages[0]["alarm"] == "AIR_IN_LINE"
    assert messages[0]["priority"] == "HIGH"
    assert messages[0]["device_id"] == "PUMP-SIM-001"
    assert "timestamp_s" in messages[0]


@pytest.mark.req("SRS-205")
@pytest.mark.tc("TC-205-02")
def test_medium_alarm_not_published(sns_queue: tuple[Any, str, str]) -> None:
    """Medium-priority alarms are not sent to the remote service.

    Description:
    SRS-205: verify that medium-priority alarms are not forwarded to the remote service.

    Preconditions:
    - SIL bench: pump controller software under test, plant model, CAN tester node using pump.dbc
    - Instruments: PT1 reference line-pressure transducer, SC1 gravimetric scale at the patient end, MD1 motor drive monitor (mL/h, negative = reverse)
    - Reservoir filled with 250 mL; downstream line open; no fault inserted; bench power OFF
    - Remote notification: AWS SNS emulated with moto (no account, no cost)

    Test data:
    - Reminder time = 120 s

    Steps:
    1. Create SNS topic and SQS queue in the moto AWS emulator; subscribe the queue | Subscription confirmed
    2. Switch bench power ON (KL30) and start the CAN trace on the tester node | PUMP_STATUS received every 100 ms; PUMP_STATUS.State = 0 (IDLE); no PUMP_ALARM with Active = 1
    3. Send PUMP_CMD: Command = 1 (PROGRAM), Rate = 100.0 mL/h, Vtbi = 500 mL, Confirm = 0 | Next PUMP_STATUS: LastError = 0 (NONE); State = 0 (IDLE)
    4. Send PUMP_CMD.Command = 2 (PRIME) and wait 3.0 s | PUMP_STATUS.State = 1 (PRIMING), back to State = 0 (IDLE) after 3.0 s ±0.1 s
    5. Send PUMP_CMD.Command = 3 (START) | PUMP_STATUS.State = 2 (INFUSING); MD1 motor output rises to 100.0 mL/h
    6. Send PUMP_CMD.Command = 4 (PAUSE); wait 125 s | PAUSE_REMINDER (MEDIUM) Active = 1
    7. Read messages from the 'nurse-station' queue | Queue empty
    """
    sns, topic, queue_url = sns_queue
    dut = SilAdapter(notifier=SnsNotifier(sns, topic))
    try:
        start_infusion(dut)
        dut.command("pause")
        dut.run(125)
        assert AlarmId.PAUSE_REMINDER in dut.active_alarms()
    finally:
        dut.close()
    assert _received(queue_url) == []
