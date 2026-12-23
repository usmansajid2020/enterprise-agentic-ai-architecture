"""Agent registry and adapter contract.

Agents live on different platforms — a local process today, Microsoft
Foundry, Copilot Studio, SAP or a plain HTTP/MCP endpoint tomorrow. The
registry gives orchestration code one contract for all of them: every
agent is described by an :class:`AgentDescriptor` and reached through an
adapter with ``invoke`` and ``health`` methods, so routing, policy and
dashboard code never needs platform-specific branches.

Only the local adapter is implemented here. It runs a Python callable in
process, needs no credentials, and backs the demo registry. Descriptors
may declare another platform, but registering one requires an adapter
that actually talks to that platform; nothing in this module makes a
network call or pretends to.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Mapping, Protocol, runtime_checkable

from .agents import ComplianceAgent, IntakeAgent, PlannerAgent, ReviewerAgent, RiskAgent
from .models import ChangeRequest, Finding

#: Platforms a descriptor may declare. Only ``local`` has an adapter in
#: this package; the rest are integration points for future adapters.
PLATFORMS = ("local", "microsoft-foundry", "copilot-studio", "sap", "http", "mcp")

_AGENT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


class RegistryError(ValueError):
    """Raised for registry misuse: duplicates, unknown agents, bad filters."""


class AdapterError(RuntimeError):
    """Raised when an adapter cannot complete an invocation."""


@dataclass(frozen=True)
class AgentDescriptor:
    """Platform-neutral description of one registered agent."""

    agent_id: str
    name: str
    platform: str
    capabilities: tuple[str, ...]
    description: str = ""
    version: str = "0.1.0"

    def __post_init__(self) -> None:
        if not isinstance(self.agent_id, str) or not _AGENT_ID.match(
            self.agent_id.strip()
        ):
            raise ValueError(
                "agent_id must be lowercase letters, digits, '-' or '_', "
                "starting with a letter or digit"
            )
        object.__setattr__(self, "agent_id", self.agent_id.strip())

        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name must be a non-empty string")
        object.__setattr__(self, "name", self.name.strip())

        if not isinstance(self.platform, str) or (
            self.platform.strip().lower() not in PLATFORMS
        ):
            raise ValueError(f"platform must be one of: {', '.join(PLATFORMS)}")
        object.__setattr__(self, "platform", self.platform.strip().lower())

        if isinstance(self.capabilities, str) or not isinstance(
            self.capabilities, (list, tuple)
        ):
            raise ValueError("capabilities must be a list of strings")
        capabilities: list[str] = []
        for item in self.capabilities:
            if not isinstance(item, str) or not item.strip():
                raise ValueError("capabilities must contain non-empty strings")
            normalised = item.strip().lower()
            if normalised not in capabilities:
                capabilities.append(normalised)
        if not capabilities:
            raise ValueError("capabilities must name at least one capability")
        object.__setattr__(self, "capabilities", tuple(capabilities))

        if not isinstance(self.description, str):
            raise ValueError("description must be a string")
        object.__setattr__(self, "description", self.description.strip())

        if not isinstance(self.version, str) or not self.version.strip():
            raise ValueError("version must be a non-empty string")
        object.__setattr__(self, "version", self.version.strip())

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> AgentDescriptor:
        """Build a descriptor from a decoded JSON object, strictly.

        Unknown fields are rejected rather than ignored, matching the
        request contract: a misspelled field should fail fast instead of
        silently dropping part of the agent's declared contract.
        """
        if not isinstance(payload, dict):
            raise ValueError("agent descriptor must be a JSON object")
        required = {"agent_id", "name", "platform", "capabilities"}
        optional = {"description", "version"}
        unknown = sorted(str(key) for key in payload.keys() - required - optional)
        if unknown:
            raise ValueError(f"agent descriptor has unknown fields: {', '.join(unknown)}")
        missing = sorted(required - payload.keys())
        if missing:
            raise ValueError(
                f"agent descriptor is missing required fields: {', '.join(missing)}"
            )
        return cls(
            agent_id=payload["agent_id"],
            name=payload["name"],
            platform=payload["platform"],
            capabilities=payload["capabilities"],
            description=payload.get("description", ""),
            version=payload.get("version", "0.1.0"),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["capabilities"] = list(self.capabilities)
        return data


@dataclass(frozen=True)
class AdapterHealth:
    agent_id: str
    status: str  # ok | unavailable
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@runtime_checkable
class AgentAdapter(Protocol):
    """The contract every platform adapter implements."""

    descriptor: AgentDescriptor

    def invoke(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        """Run the agent on a JSON-shaped payload and return a JSON object."""
        ...

    def health(self) -> AdapterHealth:
        """Report whether the agent can currently accept work."""
        ...


class LocalAgentAdapter:
    """Adapter for an agent that runs as a Python callable in process."""

    def __init__(
        self,
        descriptor: AgentDescriptor,
        handler: Callable[[dict[str, Any]], Mapping[str, Any]],
    ) -> None:
        if descriptor.platform != "local":
            raise ValueError(
                "LocalAgentAdapter only serves platform 'local'; "
                f"'{descriptor.agent_id}' declares '{descriptor.platform}', "
                "which needs an adapter for that platform"
            )
        if not callable(handler):
            raise ValueError("handler must be callable")
        self.descriptor = descriptor
        self._handler = handler

    def invoke(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, Mapping):
            raise AdapterError(
                f"agent '{self.descriptor.agent_id}' expects a JSON object payload"
            )
        try:
            result = self._handler(dict(payload))
        except AdapterError:
            raise
        except Exception as exc:
            raise AdapterError(
                f"agent '{self.descriptor.agent_id}' failed: {exc}"
            ) from exc
        if not isinstance(result, Mapping):
            raise AdapterError(
                f"agent '{self.descriptor.agent_id}' returned "
                f"{type(result).__name__}, expected a JSON object"
            )
        return dict(result)

    def health(self) -> AdapterHealth:
        return AdapterHealth(self.descriptor.agent_id, "ok", "in-process")


class AgentRegistry:
    """Holds adapters by agent_id and routes invocations to them."""

    def __init__(self) -> None:
        self._adapters: dict[str, AgentAdapter] = {}

    def __len__(self) -> int:
        return len(self._adapters)

    def __contains__(self, agent_id: object) -> bool:
        return agent_id in self._adapters

    def register(self, adapter: AgentAdapter) -> AgentDescriptor:
        descriptor = getattr(adapter, "descriptor", None)
        if not isinstance(descriptor, AgentDescriptor):
            raise RegistryError("adapter must expose an AgentDescriptor as 'descriptor'")
        if not callable(getattr(adapter, "invoke", None)) or not callable(
            getattr(adapter, "health", None)
        ):
            raise RegistryError(
                f"adapter for '{descriptor.agent_id}' must provide invoke() and health()"
            )
        if descriptor.agent_id in self._adapters:
            raise RegistryError(
                f"agent '{descriptor.agent_id}' is already registered; "
                "unregister it first if replacing it is intended"
            )
        self._adapters[descriptor.agent_id] = adapter
        return descriptor

    def unregister(self, agent_id: str) -> AgentDescriptor:
        adapter = self._adapters.pop(agent_id, None)
        if adapter is None:
            raise RegistryError(self._unknown_message(agent_id))
        return adapter.descriptor

    def get(self, agent_id: str) -> AgentAdapter:
        adapter = self._adapters.get(agent_id)
        if adapter is None:
            raise RegistryError(self._unknown_message(agent_id))
        return adapter

    def descriptors(
        self,
        platform: str | None = None,
        capability: str | None = None,
    ) -> list[AgentDescriptor]:
        """Registered descriptors, sorted by agent_id, optionally filtered."""
        if platform is not None and platform.strip().lower() not in PLATFORMS:
            raise RegistryError(f"platform must be one of: {', '.join(PLATFORMS)}")
        wanted_platform = platform.strip().lower() if platform else None
        wanted_capability = capability.strip().lower() if capability else None
        result = []
        for agent_id in sorted(self._adapters):
            descriptor = self._adapters[agent_id].descriptor
            if wanted_platform and descriptor.platform != wanted_platform:
                continue
            if wanted_capability and wanted_capability not in descriptor.capabilities:
                continue
            result.append(descriptor)
        return result

    def describe(
        self,
        platform: str | None = None,
        capability: str | None = None,
    ) -> list[dict[str, Any]]:
        """JSON-ready descriptor list, e.g. for a dashboard or CLI."""
        return [
            descriptor.to_dict()
            for descriptor in self.descriptors(platform=platform, capability=capability)
        ]

    def health(self) -> list[dict[str, Any]]:
        """Health of every agent; a failing check reports, never raises."""
        report = []
        for agent_id in sorted(self._adapters):
            try:
                report.append(self._adapters[agent_id].health().to_dict())
            except Exception as exc:  # one bad agent must not hide the rest
                report.append(
                    AdapterHealth(agent_id, "unavailable", str(exc)).to_dict()
                )
        return report

    def invoke(self, agent_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        return self.get(agent_id).invoke(payload)

    def _unknown_message(self, agent_id: str) -> str:
        if not self._adapters:
            return f"unknown agent '{agent_id}': the registry is empty"
        known = ", ".join(sorted(self._adapters))
        return f"unknown agent '{agent_id}'; registered agents: {known}"


def _assessment_handler(agent: Any) -> Callable[[dict[str, Any]], dict[str, Any]]:
    def handler(payload: dict[str, Any]) -> dict[str, Any]:
        return asdict(agent.run(ChangeRequest.from_dict(payload)))

    return handler


def _planner_handler(payload: dict[str, Any]) -> dict[str, Any]:
    return {"plan": PlannerAgent().run(ChangeRequest.from_dict(payload))}


def _reviewer_handler(payload: dict[str, Any]) -> dict[str, Any]:
    unknown = sorted(payload.keys() - {"plan", "findings"})
    if unknown:
        raise ValueError(f"reviewer payload has unknown fields: {', '.join(unknown)}")
    plan = payload.get("plan")
    if not isinstance(plan, list) or not all(isinstance(step, str) for step in plan):
        raise ValueError("reviewer payload 'plan' must be a list of strings")
    raw_findings = payload.get("findings", [])
    if not isinstance(raw_findings, list):
        raise ValueError("reviewer payload 'findings' must be a list")
    findings = []
    for item in raw_findings:
        if not isinstance(item, dict) or set(item) != {
            "agent",
            "severity",
            "message",
            "rule",
        }:
            raise ValueError(
                "each finding must be an object with agent, severity, message and rule"
            )
        findings.append(Finding(**item))
    return asdict(ReviewerAgent().run(plan, findings))


def demo_registry() -> AgentRegistry:
    """The five workflow agents behind the adapter contract, all local.

    Intake, risk, compliance and planner take a change-request object
    (the same shape as ``examples/requests/*.json``); reviewer takes
    ``{"plan": [...], "findings": [...]}``. No credentials, no network.
    """
    registry = AgentRegistry()
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="intake",
                name="Intake agent",
                platform="local",
                capabilities=("intake-validation",),
                description="Validates and normalises incoming change requests.",
            ),
            _assessment_handler(IntakeAgent()),
        )
    )
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="risk",
                name="Risk agent",
                platform="local",
                capabilities=("risk-assessment",),
                description="Scores operational and data risk from structured signals.",
            ),
            _assessment_handler(RiskAgent()),
        )
    )
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="compliance",
                name="Compliance agent",
                platform="local",
                capabilities=("compliance-check",),
                description="Checks regulatory and handling obligations.",
            ),
            _assessment_handler(ComplianceAgent()),
        )
    )
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="planner",
                name="Planner agent",
                platform="local",
                capabilities=("planning",),
                description="Turns an approved request into an execution plan.",
            ),
            _planner_handler,
        )
    )
    registry.register(
        LocalAgentAdapter(
            AgentDescriptor(
                agent_id="reviewer",
                name="Reviewer agent",
                platform="local",
                capabilities=("plan-review",),
                description="Final quality check over a plan and its findings.",
            ),
            _reviewer_handler,
        )
    )
    return registry
