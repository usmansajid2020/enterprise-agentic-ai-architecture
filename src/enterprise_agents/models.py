"""Typed domain models shared by every agent in the workflow.

The workflow exchanges these objects instead of free-form text so that each
step can be validated, traced and evaluated independently. In a hosted
deployment the same shapes become the JSON contracts between agents.
"""

from __future__ import annotations

import math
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

    def __post_init__(self) -> None:
        """Validate types and normalise values for every construction path.

        Completeness checks (for example, a title that is too short) remain
        in :meth:`validate`, so the workflow can return a blocked decision
        with findings instead of failing before the policy gate runs.
        """
        for name in ("request_id", "title", "description", "requester"):
            value = getattr(self, name)
            if not isinstance(value, str):
                raise ValueError(f"{name} must be a string")
            object.__setattr__(self, name, value.strip())

        classification = self.data_classification
        if isinstance(classification, str) and not isinstance(
            classification, DataClassification
        ):
            try:
                classification = DataClassification(classification.strip().lower())
            except ValueError as exc:
                allowed = ", ".join(item.value for item in DataClassification)
                raise ValueError(f"data_classification must be one of: {allowed}") from exc
            object.__setattr__(self, "data_classification", classification)
        elif not isinstance(classification, DataClassification):
            allowed = ", ".join(item.value for item in DataClassification)
            raise ValueError(f"data_classification must be one of: {allowed}")

        cost = self.estimated_cost_eur
        if isinstance(cost, bool) or not isinstance(cost, (int, float)):
            raise ValueError("estimated_cost_eur must be a number")
        cost = float(cost)
        if not math.isfinite(cost):
            raise ValueError("estimated_cost_eur must be finite")
        if cost < 0:
            raise ValueError("estimated_cost_eur must not be negative")
        object.__setattr__(self, "estimated_cost_eur", cost)

        for name in ("contains_personal_data", "external_sharing"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a boolean")

        if self.lawful_basis is not None:
            if not isinstance(self.lawful_basis, str):
                raise ValueError("lawful_basis must be a string or null")
            object.__setattr__(
                self, "lawful_basis", self.lawful_basis.strip() or None
            )

        if isinstance(self.systems, str) or not isinstance(self.systems, (list, tuple)):
            raise ValueError("systems must be a list of strings")
        systems: list[str] = []
        for item in self.systems:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("systems must contain non-empty strings")
            normalised = item.strip()
            if normalised not in systems:
                systems.append(normalised)
        object.__setattr__(self, "systems", tuple(systems))

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> ChangeRequest:
        """Build a request from a decoded JSON object.

        Unknown fields are rejected rather than ignored: a misspelled
        control field such as ``contains_personal_dat`` must fail fast
        instead of silently bypassing the policy checks that depend on it.
        """
        if not isinstance(payload, dict):
            raise ValueError("request must be a JSON object")
        required = {"request_id", "title", "description", "requester", "data_classification"}
        optional = {
            "estimated_cost_eur",
            "contains_personal_data",
            "lawful_basis",
            "external_sharing",
            "systems",
        }
        unknown = sorted(str(key) for key in payload.keys() - required - optional)
        if unknown:
            raise ValueError(f"request has unknown fields: {', '.join(unknown)}")
        missing = sorted(required - payload.keys())
        if missing:
            raise ValueError(f"request is missing required fields: {', '.join(missing)}")
        return cls(
            request_id=payload["request_id"],
            title=payload["title"],
            description=payload["description"],
            requester=payload["requester"],
            data_classification=payload["data_classification"],
            estimated_cost_eur=payload.get("estimated_cost_eur", 0.0),
            contains_personal_data=payload.get("contains_personal_data", False),
            lawful_basis=payload.get("lawful_basis"),
            external_sharing=payload.get("external_sharing", False),
            systems=payload.get("systems", []),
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
