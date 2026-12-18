"""Specialist agents.

Each agent has one responsibility, a typed input and a typed output. The
implementations here are deterministic so the reference workflow runs
offline and its behaviour can be regression-tested. In a hosted deployment
each class is replaced by a model-backed agent (see
``docs/azure-foundry-deployment.md``) while keeping the same contracts, the
same policy gate and the same trace shape.
"""

from __future__ import annotations

from .models import Assessment, ChangeRequest, Finding

SENSITIVE_KEYWORDS = ("password", "secret", "token", "salary", "medical", "biometric")


class IntakeAgent:
    """Normalises and completeness-checks incoming work."""

    name = "intake"

    def run(self, request: ChangeRequest) -> Assessment:
        problems = request.validate()
        findings = [
            Finding(self.name, "blocker", problem, "INTAKE-001") for problem in problems
        ]
        if not request.systems:
            findings.append(
                Finding(
                    self.name,
                    "warning",
                    "No target systems named; impact analysis will be shallow.",
                    "INTAKE-002",
                )
            )
        return Assessment(self.name, score=25 * len(problems), findings=findings)


class RiskAgent:
    """Scores operational and data risk from structured signals."""

    name = "risk"

    def run(self, request: ChangeRequest) -> Assessment:
        score = request.data_classification.sensitivity * 15
        findings: list[Finding] = []
        if request.external_sharing:
            score += 20
            findings.append(
                Finding(self.name, "warning", "Data leaves the organisation.", "RISK-001")
            )
        if request.contains_personal_data:
            score += 15
            findings.append(
                Finding(self.name, "warning", "Personal data is in scope.", "RISK-002")
            )
        if request.estimated_cost_eur >= 50_000:
            score += 15
            findings.append(
                Finding(self.name, "warning", "High estimated cost.", "RISK-003")
            )
        elif request.estimated_cost_eur >= 10_000:
            score += 8
        if len(request.systems) >= 4:
            score += 10
            findings.append(
                Finding(
                    self.name,
                    "warning",
                    "Change spans four or more systems.",
                    "RISK-004",
                )
            )
        text = f"{request.title} {request.description}".lower()
        hits = [word for word in SENSITIVE_KEYWORDS if word in text]
        if hits:
            score += 10
            findings.append(
                Finding(
                    self.name,
                    "warning",
                    "Sensitive terms present: " + ", ".join(sorted(hits)),
                    "RISK-005",
                )
            )
        return Assessment(self.name, score=min(score, 100), findings=findings)


class ComplianceAgent:
    """Checks regulatory and handling obligations."""

    name = "compliance"

    def run(self, request: ChangeRequest) -> Assessment:
        findings: list[Finding] = []
        score = 0
        if request.contains_personal_data and not request.lawful_basis:
            score += 50
            findings.append(
                Finding(
                    self.name,
                    "blocker",
                    "No lawful basis recorded for personal data.",
                    "COMP-001",
                )
            )
        if request.external_sharing and request.data_classification.sensitivity >= 2:
            score += 30
            findings.append(
                Finding(
                    self.name,
                    "warning",
                    "Confidential-or-above data shared externally needs a "
                    "data-processing agreement check.",
                    "COMP-002",
                )
            )
        if request.contains_personal_data and request.lawful_basis:
            findings.append(
                Finding(
                    self.name,
                    "info",
                    f"Lawful basis recorded: {request.lawful_basis}.",
                    "COMP-003",
                )
            )
        return Assessment(self.name, score=min(score, 100), findings=findings)


class PlannerAgent:
    """Turns an approved request into an auditable execution plan."""

    name = "planner"

    def run(self, request: ChangeRequest) -> list[str]:
        systems = ", ".join(request.systems) if request.systems else "named systems TBD"
        plan = [
            f"Confirm scope and owner for '{request.title}' ({request.request_id}).",
            f"Snapshot current state of: {systems}.",
            "Apply the change in a non-production environment first.",
            "Run smoke tests and compare outputs against the pre-change snapshot.",
            "Promote with a recorded rollback point and on-call owner.",
        ]
        if request.contains_personal_data:
            plan.insert(2, "Verify retention and deletion handling for personal data.")
        if request.external_sharing:
            plan.insert(2, "Confirm external recipient and transfer mechanism.")
        return plan


class ReviewerAgent:
    """Final quality check over the assembled result."""

    name = "reviewer"

    def run(self, plan: list[str], findings: list[Finding]) -> Assessment:
        issues: list[Finding] = []
        if len(plan) < 4:
            issues.append(
                Finding(self.name, "warning", "Execution plan looks thin.", "REV-001")
            )
        if any(f.severity == "blocker" for f in findings):
            issues.append(
                Finding(
                    self.name,
                    "info",
                    "Blockers present; plan must not execute.",
                    "REV-002",
                )
            )
        return Assessment(self.name, score=20 * len(issues), findings=issues)
