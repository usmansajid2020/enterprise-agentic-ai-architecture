"""Typed domain models shared by every agent in the workflow.

The workflow exchanges these objects instead of free-form text so that each
step can be validated, traced and evaluated independently. In a hosted
deployment the same shapes become the JSON contracts between agents.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class DataClassification(str, Enum):
    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"

    @property
    def sensitivity(self) -> int:
        return {
            DataClassification.PUBLIC: 0,
            DataClassification.INTERNAL: 1,
            DataClassification.CONFIDENTIAL: 2,
            DataClassification.RESTRICTED: 3,
        }[self]


class Decision(str, Enum):
    APPROVED = "approved"
    PENDING_APPROVAL = "pending_approval"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class ChangeRequest:
    """A unit of enterprise work submitted to the agent workflow."""

    request_id: str
    title: str
    description: str
    requester: str
    data_classification: DataClassification
    estimated_cost_eur: float = 0.0
    contains_personal_data: bool = False
    lawful_basis: str | None = None
    external_sharing: bool = False
    systems: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ChangeRequest:
        required = {"request_id", "title", "description", "requester", "data_classification"}
        missing = sorted(required - payload.keys())
        if missing:
            raise ValueError(f"request is missing required fields: {', '.join(missing)}")
        try:
            classification = DataClassification(str(payload["data_classification"]).lower())
        except ValueError as exc:
            allowed = ", ".join(item.value for item in DataClassification)
            raise ValueError(f"data_classification must be one of: {allowed}") from exc
        cost = float(payload.get("estimated_cost_eur", 0.0))
        if cost < 0:
            raise ValueError("estimated_cost_eur must not be negative")
        systems = payload.get("systems", [])
        if not isinstance(systems, list) or not all(isinstance(item, str) for item in systems):
            raise ValueError("systems must be a list of strings")
        return cls(
            request_id=str(payload["request_id"]).strip(),
            title=str(payload["title"]).strip(),
            description=str(payload["description"]).strip(),
            requester=str(payload["requester"]).strip(),
            data_classification=classification,
            estimated_cost_eur=cost,
            contains_personal_data=bool(payload.get("contains_personal_data", False)),
            lawful_basis=payload.get("lawful_basis"),
            external_sharing=bool(payload.get("external_sharing", False)),
            systems=tuple(systems),
        )

    def validate(self) -> list[str]:
        problems: list[str] = []
        if not self.request_id:
            problems.append("request_id is empty")
        if len(self.title) < 8:
            problems.append("title is too short to review")
        if len(self.description) < 20:
            problems.append("description needs at least 20 characters of context")
        if not self.requester:
            problems.append("requester is empty")
        return problems

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["data_classification"] = self.data_classification.value
        data["systems"] = list(self.systems)
        return data


@dataclass(frozen=True)
class Finding:
    agent: str
    severity: str  # info | warning | blocker
    message: str
    rule: str


@dataclass
class Assessment:
    agent: str
    score: int  # 0 (no concern) .. 100 (maximum concern)
    findings: list[Finding] = field(default_factory=list)


@dataclass
class WorkflowResult:
    request_id: str
    decision: Decision
    risk_score: int
    summary: str
    plan: list[str]
    findings: list[Finding]
    trace_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "decision": self.decision.value,
            "risk_score": self.risk_score,
            "summary": self.summary,
            "plan": self.plan,
            "findings": [asdict(finding) for finding in self.findings],
            "trace_id": self.trace_id,
        }
