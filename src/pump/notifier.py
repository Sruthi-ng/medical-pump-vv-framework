"""Remote alarm notification via AWS SNS (SRS-205).

Tests run this against ``moto`` (an in-process AWS emulator), so no AWS account,
credentials or cost are involved. In production the same code publishes to real SNS.
"""

from __future__ import annotations

import json
from typing import Any

from pump.alarms import AlarmEvent, EventKind, Priority


class SnsNotifier:
    def __init__(self, sns_client: Any, topic_arn: str, device_id: str = "PUMP-SIM-001") -> None:
        self.client = sns_client
        self.topic_arn = topic_arn
        self.device_id = device_id

    def __call__(self, event: AlarmEvent) -> None:
        if event.kind != EventKind.RAISED or event.priority != Priority.HIGH or event.alarm is None:
            return
        payload = {
            "device_id": self.device_id,
            "alarm": event.alarm.name,
            "priority": event.priority.name,
            "timestamp_s": event.time,
        }
        self.client.publish(
            TopicArn=self.topic_arn,
            Subject=f"[HIGH] {event.alarm.name} on {self.device_id}",
            Message=json.dumps(payload),
        )
