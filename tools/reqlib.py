"""Shared loader for requirements and hazards (requirements-as-code)."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
REQ_DIR = ROOT / "requirements"
SRS_FILE = REQ_DIR / "srs.yaml"
HAZ_FILE = REQ_DIR / "hazards.yaml"
SYS_FILE = REQ_DIR / "sys.yaml"
BASELINE_FILE = REQ_DIR / "verification_baseline.yaml"


def risk_level(severity: int, probability: int) -> str:
    score = severity * probability
    if score <= 4:
        return "LOW"
    if score <= 9:
        return "MEDIUM"
    return "HIGH"


@dataclass
class Requirement:
    id: str
    title: str
    text: str
    type: str
    priority: str
    verification: str
    owner: str
    status: str
    hazards: list[str] = field(default_factory=list)
    parent: str = ""
    change_request: str = ""

    @property
    def is_active(self) -> bool:
        return self.status != "obsolete"

    @property
    def is_safety(self) -> bool:
        return self.type == "safety" or bool(self.hazards)

    @property
    def content_hash(self) -> str:
        """Hash of the verifiable content. A change makes linked tests 'suspect'."""
        return hashlib.sha256(f"{self.title}\n{self.text}".encode()).hexdigest()[:12]


@dataclass
class Hazard:
    id: str
    title: str
    hazardous_situation: str
    causes: list[str]
    harm: str
    initial: dict[str, int]
    residual: dict[str, int]
    controls: list[str]
    benefit_risk: str = ""

    @property
    def initial_risk(self) -> str:
        return risk_level(self.initial["severity"], self.initial["probability"])

    @property
    def residual_risk(self) -> str:
        return risk_level(self.residual["severity"], self.residual["probability"])


def _load(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a mapping")
    return data


def load_requirements(path: Path = SRS_FILE) -> list[Requirement]:
    return [Requirement(**r) for r in _load(path)["requirements"]]


@dataclass
class SystemRequirement:
    id: str
    title: str
    text: str
    status: str


def load_system_requirements(path: Path = SYS_FILE) -> list[SystemRequirement]:
    return [SystemRequirement(**r) for r in _load(path)["requirements"]]


def load_hazards(path: Path = HAZ_FILE) -> list[Hazard]:
    return [Hazard(**h) for h in _load(path)["hazards"]]


def load_baseline(path: Path = BASELINE_FILE) -> dict[str, str]:
    """Requirement ID -> content hash at the time its tests were last reviewed."""
    if not path.exists():
        return {}
    data = _load(path)
    return {str(k): str(v) for k, v in (data.get("reviewed") or {}).items()}
