# Agent registry and adapters

Orchestration code should not care where an agent runs. The registry is
the seam: every agent — local today, hosted on Microsoft Foundry, Copilot
Studio, SAP or a plain HTTP/MCP endpoint later — is described the same way
and reached through the same two methods.

## The contract

An **adapter** exposes:

- `descriptor` — an `AgentDescriptor`: `agent_id`, `name`, `platform`,
  `capabilities`, plus optional `description` and `version`.
- `invoke(payload)` — takes a JSON object, returns a JSON object.
- `health()` — returns an `AdapterHealth` (`ok` or `unavailable`).

The **registry** holds adapters by `agent_id`, refuses duplicates, lists
and filters descriptors by platform or capability, aggregates health
(a failing health check reports `unavailable` instead of raising, so one
bad agent cannot hide the rest), and routes `invoke` calls.

Descriptors validate strictly, like change requests: unknown fields,
unknown platforms and empty capability lists fail fast with a named
error. A descriptor is data, so it can be reviewed and versioned like the
Foundry agent definitions in `foundry.py`.

## What ships today

Only the **local adapter** is implemented. `LocalAgentAdapter` wraps a
Python callable, runs in process and needs no credentials. It refuses to
serve a descriptor that declares a remote platform: claiming to be a
Foundry or SAP agent while running locally would be a lie the registry
exists to prevent.

`demo_registry()` registers the five workflow agents behind the contract:

| Agent | Capability | Input |
| --- | --- | --- |
| `intake` | `intake-validation` | change-request object |
| `risk` | `risk-assessment` | change-request object |
| `compliance` | `compliance-check` | change-request object |
| `planner` | `planning` | change-request object |
| `reviewer` | `plan-review` | `{"plan": [...], "findings": [...]}` |

```bash
enterprise-agents agents list
enterprise-agents agents list --capability risk-assessment
enterprise-agents agents health
enterprise-agents agents invoke risk examples/requests/needs-approval.json
```

Or from Python:

```python
from enterprise_agents import demo_registry

registry = demo_registry()
print([agent["agent_id"] for agent in registry.describe()])
result = registry.invoke("risk", {...})  # a change-request object
```

## Registering your own agent

```python
from enterprise_agents import AgentDescriptor, AgentRegistry, LocalAgentAdapter

registry = AgentRegistry()
registry.register(
    LocalAgentAdapter(
        AgentDescriptor(
            agent_id="summariser",
            name="Summariser",
            platform="local",
            capabilities=("summarise",),
        ),
        lambda payload: {"summary": payload["text"][:200]},
    )
)
```

Handler failures surface as `AdapterError` naming the agent, and a
handler that returns something other than a JSON object is refused —
callers can rely on the shape without defensive checks.

## Platform adapters: status

Descriptors may already declare `microsoft-foundry`, `copilot-studio`,
`sap`, `http` or `mcp`, so routing and dashboard code can be written
against the full shape now. Adapters for those platforms are **not**
implemented yet and nothing in this package makes a network call. Each
future adapter must implement the same contract, validate its own
configuration before any billed call (as `FoundryConfig` already does),
and be labelled honestly until it is tested against a live endpoint.
