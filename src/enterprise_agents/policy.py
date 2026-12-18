"""Deterministic policy gate.

Model output is advisory; this module is the control plane. Rules here are
plain code so they can be unit-tested, reviewed in pull requests and audited.
Thresholds are constructor parameters, not constants buried in prompts.
"""

from __future__ import annotations

from dataclasses import dataclass

from .models import ChangeRequest, DataClassification, Decision, Finding


@dataclass(frozen=True)
class PolicyConfig:
    approval_cost_threshold_eur: float = 10_000.0
    approval_risk_threshold: int = 60


@dataclass(frozen=True)
class PolicyOutcome:
    decision: Decision
    findings: tuple[Finding, ...]


class PolicyEngine:
    def __init__(self, config: PolicyConfig | None = None) -> None:
        self.config = config or PolicyConfig()

    def evaluate(self, request: ChangeRequest, risk_score: int) -> PolicyOutcome:
        findings: list[Finding] = []

        if (
            request.data_classification is DataClassification.RESTRICTED
            and request.external_sharing
        ):
            findings.append(
                Finding(
                    agent="policy",
                    severity="blocker",
                    message="Restricted data must not be shared externally.",
                    rule="POL-001",
                )
            )
        if request.contains_personal_data and not request.lawful_basis:
            findings.append(
                Finding(
                    agent="policy",
                    severity="blocker",
                    message="Personal data requires a recorded lawful basis.",
                    rule="POL-002",
                )
            )
        if any(problem for problem in request.validate()):
            findings.append(
                Finding(
                    agent="policy",
                    severity="blocker",
                    message="Request is incomplete: " + "; ".join(request.validate()),
                    rule="POL-003",
                )
            )
        if findings:
            return PolicyOutcome(Decision.BLOCKED, tuple(findings))

        needs_approval = (
            risk_score >= self.config.approval_risk_threshold
            or request.estimated_cost_eur >= self.config.approval_cost_threshold_eur
            or request.data_classification.sensitivity
            >= DataClassification.CONFIDENTIAL.sensitivity
            or request.contains_personal_data
        )
        if needs_approval:
            findings.append(
                Finding(
                    agent="policy",
                    severity="warning",
                    message="Human approval is required before execution.",
                    rule="POL-010",
                )
            )
            return PolicyOutcome(Decision.PENDING_APPROVAL, tuple(findings))

        findings.append(
            Finding(
                agent="policy",
                severity="info",
                message="Within automated approval limits.",
                rule="POL-020",
            )
        )
        return PolicyOutcome(Decision.APPROVED, tuple(findings))
