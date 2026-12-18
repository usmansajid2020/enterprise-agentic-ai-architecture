"""Microsoft Foundry configuration helpers.

This module validates configuration and builds agent definitions locally.
It performs no network calls: connecting to a live Foundry project is done
with the Azure SDKs and managed identity in the deployment environment
(see ``docs/azure-foundry-deployment.md``). Keeping configuration explicit
and validated here means misconfiguration fails fast, before any model call
is billed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping
from urllib.parse import urlparse

ALLOWED_ENDPOINT_SUFFIXES = (".services.ai.azure.com", ".openai.azure.com")


@dataclass(frozen=True)
class FoundryConfig:
    project_endpoint: str
    model_deployment: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> FoundryConfig:
        source = env if env is not None else os.environ
        endpoint = source.get("AZURE_AI_PROJECT_ENDPOINT", "").strip()
        deployment = source.get("AZURE_AI_MODEL_DEPLOYMENT", "").strip()
        if not endpoint:
            raise ValueError("AZURE_AI_PROJECT_ENDPOINT is not set")
        if not deployment:
            raise ValueError("AZURE_AI_MODEL_DEPLOYMENT is not set")
        parsed = urlparse(endpoint)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("project endpoint must be an https URL")
        if not parsed.hostname.endswith(ALLOWED_ENDPOINT_SUFFIXES):
            raise ValueError(
                "project endpoint host must end with one of: "
                + ", ".join(ALLOWED_ENDPOINT_SUFFIXES)
            )
        return cls(project_endpoint=endpoint.rstrip("/"), model_deployment=deployment)


def agent_definition(
    name: str,
    instructions: str,
    tools: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build a reviewable agent definition.

    Definitions are data: they can be diffed in pull requests, versioned and
    evaluated before deployment, instead of living only in a portal.
    """
    if not name.replace("-", "").replace("_", "").isalnum():
        raise ValueError("agent name must be alphanumeric, '-' or '_'")
    if len(instructions.strip()) < 40:
        raise ValueError("instructions are too short to constrain behaviour")
    return {
        "name": name,
        "instructions": instructions.strip(),
        "tools": tools or [],
        "metadata": {"managed_by": "enterprise-agentic-ai-architecture"},
    }
