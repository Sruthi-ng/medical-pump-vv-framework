"""Design parameters. Each value is traceable to the requirement it implements."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class PumpConfig:
    # SRS-001 / SRS-002 / SRS-003 — programming limits
    rate_min_mlh: float = 1.0
    rate_max_mlh: float = 500.0
    rate_step_mlh: float = 0.1
    vtbi_min_ml: float = 1.0
    vtbi_max_ml: float = 1000.0
    # SRS-004 — soft limit requiring confirmation
    soft_limit_mlh: float = 300.0
    # SRS-106 — independent hard limit in the motor driver
    hard_limit_mlh: float = 500.0
    # SRS-101 — occlusion detection
    occlusion_limit_mmhg: float = 300.0
    occlusion_filter_s: float = 1.0
    occlusion_debounce_s: float = 1.0  # CR-001: was 3.0 s, tightened for the 3.0 s alarm limit
    # SRS-102 — pressure relief (back-off)
    backoff_target_mmhg: float = 100.0
    backoff_rate_mlh: float = 100.0
    # SRS-103 — air-in-line
    air_alarm_ul: float = 40.0  # SRS-103 (was 50.0, see work item #4)
    # SRS-104 — pressure plausibility
    stuck_window_s: float = 10.0
    stuck_min_variation_mmhg: float = 0.2
    # SRS-105 — motor rate monitoring
    motor_tolerance: float = 0.10
    motor_fault_time_s: float = 5.0
    # SRS-107 — reservoir monitoring
    reservoir_low_ml: float = 10.0
    reservoir_empty_ml: float = 1.0
    # SRS-108 — watchdog
    watchdog_timeout_s: float = 0.5
    # SRS-202 / SRS-206 — alarm timers
    silence_max_s: float = 120.0
    pause_reminder_s: float = 120.0
    # SRS-008 — priming
    priming_time_s: float = 3.0
    priming_rate_mlh: float = 300.0
    # SRS-010 — CAN status period
    status_period_s: float = 0.1
    # simulation tick
    tick_s: float = 0.01
