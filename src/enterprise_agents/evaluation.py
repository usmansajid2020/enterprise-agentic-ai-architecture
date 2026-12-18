"""Offline evaluation harness.

Evaluation cases pin the expected decision for representative requests.
They run in CI on every change, so a policy or scoring edit that silently
changes who gets approved fails the build instead of reaching production.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .models import ChangeRequest, Decision
from .workflow import EnterpriseWorkflow


@dataclass
class EvalReport:
    total: int
    passed: int
    failures: list[dict[str, Any]]

    @property
    def accuracy(self) -> float:
        return self.passed / self.total if self.total else 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "passed": self.passed,
            "accuracy": round(self.accuracy, 4),
            "failures": self.failures,
        }


def load_cases(path: str | Path) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            cases.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}:{line_number} is not valid JSON") from exc
    if not cases:
        raise ValueError(f"no evaluation cases found in {path}")
    return cases


def evaluate_cases(cases: list[dict[str, Any]]) -> EvalReport:
    workflow = EnterpriseWorkflow()
    failures: list[dict[str, Any]] = []
    passed = 0
    for case in cases:
        expected = Decision(case["expected_decision"])
        request = ChangeRequest.from_dict(case["request"])
        result, _trace = workflow.run(request)
        if result.decision is expected:
            passed += 1
        else:
            failures.append(
                {
                    "case": case.get("name", request.request_id),
                    "expected": expected.value,
                    "actual": result.decision.value,
                    "risk_score": result.risk_score,
                }
            )
    return EvalReport(total=len(cases), passed=passed, failures=failures)
