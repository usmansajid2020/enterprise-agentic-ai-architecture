"""Enterprise multi-agent workflow reference implementation."""

from .models import ChangeRequest, Decision, WorkflowResult
from .orchestration import (
    GateDecision,
    OrchestrationError,
    Orchestrator,
    PipelineStep,
    demo_orchestrator,
    demo_steps,
)
from .policy import PolicyConfig, PolicyEngine
from .registry import AgentDescriptor, AgentRegistry, LocalAgentAdapter, demo_registry
from .workflow import EnterpriseWorkflow

__all__ = [
    "AgentDescriptor",
    "AgentRegistry",
    "ChangeRequest",
    "Decision",
    "EnterpriseWorkflow",
    "GateDecision",
    "LocalAgentAdapter",
    "OrchestrationError",
    "Orchestrator",
    "PipelineStep",
    "PolicyConfig",
    "PolicyEngine",
    "WorkflowResult",
    "demo_orchestrator",
    "demo_registry",
    "demo_steps",
]

__version__ = "0.5.0"
