"""Orchestration core: capability routing, handoffs and approval gates.

A pipeline is an ordered list of steps. Each step names a *capability*,
not a platform or a concrete agent, and the orchestrator routes it to a
registered agent that declares that capability (see ``registry.py``).
Step outputs accumulate in a run context, so a later step's payload can
be built from earlier results — that is the handoff. Before a step runs,
an optional policy gate can allow it, require human approval, or block
it outright; a step can also declare that it always needs approval.

Execution is sequential and in process. There is no persistence: a run
that stops for approval or fails cannot be resumed, it is re-run. That
keeps the contract small and testable; a durable runner can implement
the same step/gate vocabulary on top of a queue later.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .models import ChangeRequest, Decision
from .policy import PolicyEngine
from .registry import (
    AdapterError,
    AgentDescriptor,
    AgentRegistry,
    RegistryError,
    demo_registry,
)

_STEP_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class OrchestrationError(ValueError):
    """Raised for pipeline misuse: bad steps, unroutable capabilities."""


class GateAction(str, Enum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


@dataclass(frozen=True)
class GateDecision:
    action: GateAction
    reason: str = ""

    @classmethod
    def allow(cls, reason: str = "") -> GateDecision:
        return cls(GateAction.ALLOW, reason)

    @classmethod
    def require_approval(cls, reason: str = "") -> GateDecision:
        return cls(GateAction.REQUIRE_APPROVAL, reason)

    @classmethod
    def block(cls, reason: str = "") -> GateDecision:
        return cls(GateAction.BLOCK, reason)


@dataclass
class RunContext:
    """What steps can see: the original input and prior step outputs."""

    input: dict[str, Any]
    outputs: dict[str, dict[str, Any]] = field(default_factory=dict)


PayloadBuilder = Callable[[RunContext], Mapping[str, Any]]
GateCallback = Callable[["PipelineStep", RunContext], GateDecision]
ApprovalCallback = Callable[["PipelineStep", RunContext], bool]


@dataclass(frozen=True)
class PipelineStep:
    """One unit of work, routed by capability.

    ``agent_id`` pins the step to a specific registered agent (which must
    still declare the capability); without it, routing picks the first
    agent by id among those declaring the capability, deterministically.
    ``build_payload`` shapes this step's input from the run context; by
    default the step receives the original pipeline input.
    """

    name: str
    capability: str
    agent_id: str | None = None
    build_payload: PayloadBuilder | None = None
    requires_approval: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _STEP_NAME.match(self.name.strip()):
            raise ValueError(
                "step name must be lowercase letters, digits, '-' or '_', "
                "starting with a letter or digit"
            )
        object.__setattr__(self, "name", self.name.strip())
        if not isinstance(self.capability, str) or not self.capability.strip():
            raise ValueError("capability must be a non-empty string")
        object.__setattr__(self, "capability", self.capability.strip().lower())
        if self.agent_id is not None and (
            not isinstance(self.agent_id, str) or not self.agent_id.strip()
        ):
            raise ValueError("agent_id must be a non-empty string when given")
        if self.build_payload is not None and not callable(self.build_payload):
            raise ValueError("build_payload must be callable when given")


@dataclass
class StepRecord:
    name: str
    capability: str
    agent_id: str | None
    platform: str | None
    status: str  # completed | failed | blocked | pending_approval | skipped
    duration_ms: float = 0.0
    received_from: str | None = None
    candidates: tuple[str, ...] = ()
    detail: str = ""
    output: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["candidates"] = list(self.candidates)
        data["duration_ms"] = round(self.duration_ms, 3)
        return data


@dataclass
class RunResult:
    status: str  # completed | failed | blocked | pending_approval
    steps: tuple[StepRecord, ...]
    context: RunContext

    @property
    def outputs(self) -> dict[str, dict[str, Any]]:
        return self.context.outputs

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "steps": [step.to_dict() for step in self.steps],
            "outputs": self.context.outputs,
        }


class Orchestrator:
    """Runs pipelines against a registry, with an optional policy gate."""

    def __init__(
        self,
        registry: AgentRegistry,
        gate: GateCallback | None = None,
        approve: ApprovalCallback | None = None,
    ) -> None:
        self.registry = registry
        self.gate = gate
        self.approve = approve

    def resolve(self, step: PipelineStep) -> tuple[AgentDescriptor, tuple[str, ...]]:
        """Route a step to an agent; returns the choice and all candidates."""
        if step.agent_id is not None:
            try:
                descriptor = self.registry.get(step.agent_id).descriptor
            except RegistryError as exc:
                raise OrchestrationError(
                    f"step '{step.name}' is pinned to an unregistered agent: {exc}"
                ) from exc
            if step.capability not in descriptor.capabilities:
                raise OrchestrationError(
                    f"step '{step.name}' needs capability '{step.capability}' but agent "
                    f"'{descriptor.agent_id}' declares: {', '.join(descriptor.capabilities)}"
                )
            return descriptor, (descriptor.agent_id,)
        candidates = self.registry.descriptors(capability=step.capability)
        if not candidates:
            available = sorted(
                {cap for item in self.registry.descriptors() for cap in item.capabilities}
            )
            raise OrchestrationError(
                f"step '{step.name}' needs capability '{step.capability}' but no "
                f"registered agent declares it; available capabilities: "
                f"{', '.join(available) if available else '(registry is empty)'}"
            )
        return candidates[0], tuple(item.agent_id for item in candidates)

    def run(
        self, steps: Sequence[PipelineStep], payload: Mapping[str, Any]
    ) -> RunResult:
        if not steps:
            raise OrchestrationError("a pipeline needs at least one step")
        names = [step.name for step in steps]
        duplicates = sorted({name for name in names if names.count(name) > 1})
        if duplicates:
            raise OrchestrationError(
                f"step names must be unique; duplicated: {', '.join(duplicates)}"
            )
        if not isinstance(payload, Mapping):
            raise OrchestrationError("pipeline input must be a JSON object")
        # Route everything before running anything: a misconfigured later
        # step must not leave earlier steps half-executed.
        routed = [self.resolve(step) for step in steps]

        context = RunContext(input=dict(payload))
        records: list[StepRecord] = []
        status = "completed"
        previous_completed: str | None = None

        for step, (descriptor, candidates) in zip(steps, routed):
            record = StepRecord(
                name=step.name,
                capability=step.capability,
                agent_id=descriptor.agent_id,
                platform=descriptor.platform,
                status="skipped",
                received_from=previous_completed,
                candidates=candidates,
            )
            if status != "completed":
                records.append(record)
                continue

            decision = self.gate(step, context) if self.gate else GateDecision.allow()
            if decision.action is GateAction.BLOCK:
                record.status = "blocked"
                record.detail = decision.reason or "blocked by policy gate"
                status = "blocked"
                records.append(record)
                continue
            if decision.action is GateAction.REQUIRE_APPROVAL or step.requires_approval:
                reason = decision.reason or f"step '{step.name}' requires approval"
                if self.approve is None:
                    record.status = "pending_approval"
                    record.detail = reason
                    status = "pending_approval"
                    records.append(record)
                    continue
                if not self.approve(step, context):
                    record.status = "blocked"
                    record.detail = f"rejected by approver ({reason})"
                    status = "blocked"
                    records.append(record)
                    continue
                record.detail = f"approved by human reviewer ({reason})"

            started = time.perf_counter()
            try:
                step_payload = (
                    step.build_payload(context)
                    if step.build_payload is not None
                    else dict(context.input)
                )
                if not isinstance(step_payload, Mapping):
                    raise OrchestrationError(
                        f"step '{step.name}' payload builder returned "
                        f"{type(step_payload).__name__}, expected a JSON object"
                    )
                output = self.registry.invoke(descriptor.agent_id, step_payload)
            except (AdapterError, OrchestrationError) as exc:
                record.status = "failed"
                record.detail = str(exc)
                status = "failed"
            else:
                record.status = "completed"
                record.output = output
                context.outputs[step.name] = output
                previous_completed = step.name
            record.duration_ms = (time.perf_counter() - started) * 1000
            records.append(record)

        return RunResult(status=status, steps=tuple(records), context=context)


def _reviewer_payload(context: RunContext) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    for name in ("intake", "risk", "compliance"):
        findings.extend(context.outputs.get(name, {}).get("findings", []))
    return {"plan": context.outputs["planner"]["plan"], "findings": findings}


def demo_steps() -> tuple[PipelineStep, ...]:
    """The change-request pipeline, expressed as capability-routed steps."""
    return (
        PipelineStep("intake", "intake-validation"),
        PipelineStep("risk", "risk-assessment"),
        PipelineStep("compliance", "compliance-check"),
        PipelineStep("planner", "planning"),
        PipelineStep("reviewer", "plan-review", build_payload=_reviewer_payload),
    )


def demo_orchestrator(
    approve: ApprovalCallback | None = None,
    policy: PolicyEngine | None = None,
) -> Orchestrator:
    """Demo registry plus the deterministic policy gate before planning.

    The gate reuses ``PolicyEngine``: the planner step is blocked for
    policy violations, held for human approval when limits require it,
    and allowed otherwise. Assessment steps are never gated.
    """
    engine = policy or PolicyEngine()

    def gate(step: PipelineStep, context: RunContext) -> GateDecision:
        if step.name != "planner":
            return GateDecision.allow()
        request = ChangeRequest.from_dict(context.input)
        risk_score = max(
            int(context.outputs.get(name, {}).get("score", 0))
            for name in ("intake", "risk", "compliance")
        )
        outcome = engine.evaluate(request, risk_score)
        reasons = "; ".join(finding.message for finding in outcome.findings)
        if outcome.decision is Decision.BLOCKED:
            return GateDecision.block(reasons)
        if outcome.decision is Decision.PENDING_APPROVAL:
            return GateDecision.require_approval(reasons)
        return GateDecision.allow(reasons)

    return Orchestrator(demo_registry(), gate=gate, approve=approve)
