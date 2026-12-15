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
    """PUMP_STATUS is broadcast every 100 ms ±10 ms with all signals present."""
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
    """The rolling counter increments by one per frame (detects lost frames)."""
    counters = [int(f.signals["Counter"]) for f in infusing.frames("PUMP_STATUS")][-30:]
    assert all((b - a) % 256 == 1 for a, b in zip(counters, counters[1:], strict=False))


@pytest.mark.req("SRS-204")
@pytest.mark.tc("TC-204-01")
def test_alarm_frame_on_raise_and_clear(infusing: BenchAdapter) -> None:
    """PUMP_ALARM is sent within 100 ms of an alarm being raised and of it being cleared."""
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
        queue_arn = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["QueueArn"])["Attributes"][
            "QueueArn"
        ]
        sns.subscribe(TopicArn=topic, Protocol="sqs", Endpoint=queue_arn)
        yield sns, topic, queue_url


def _received(queue_url: str) -> list[dict[str, Any]]:
    sqs = boto3.client("sqs", region_name="eu-central-1")
    msgs = sqs.receive_message(QueueUrl=queue_url, MaxNumberOfMessages=10).get("Messages", [])
    return [json.loads(json.loads(m["Body"])["Message"]) for m in msgs]


@pytest.mark.req("SRS-205")
@pytest.mark.tc("TC-205-01")
def test_high_alarm_published_to_sns(sns_queue: tuple[Any, str, str]) -> None:
    """A high-priority alarm reaches the nurse-station queue via SNS with all fields."""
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
    """Medium-priority alarms are not sent to the remote service."""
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
