"""Enterprise multi-agent workflow reference implementation."""

from .models import ChangeRequest, Decision, WorkflowResult
from .policy import PolicyConfig, PolicyEngine
from .registry import AgentDescriptor, AgentRegistry, LocalAgentAdapter, demo_registry
from .workflow import EnterpriseWorkflow

__all__ = [
    "AgentDescriptor",
    "AgentRegistry",
    "ChangeRequest",
    "Decision",
    "EnterpriseWorkflow",
    "LocalAgentAdapter",
    "PolicyConfig",
    "PolicyEngine",
    "WorkflowResult",
    "demo_registry",
]

__version__ = "0.4.0"
