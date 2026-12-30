"""Enterprise multi-agent workflow reference implementation."""

from .dashboard import (
    DashboardRun,
    build_dashboard_state,
    demo_dashboard_state,
    render_dashboard_html,
)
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
    "DashboardRun",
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
    "build_dashboard_state",
    "demo_dashboard_state",
    "demo_orchestrator",
    "demo_registry",
    "demo_steps",
    "render_dashboard_html",
]

__version__ = "0.6.0"
