# Enterprise Agentic AI Architecture

A reference architecture and runnable multi-agent workflow for enterprise AI
on **Microsoft Azure / Microsoft Foundry** — with the parts that usually get
skipped: a deterministic policy gate, human approval, structured tracing,
and an evaluation dataset that runs in CI.

The local implementation is dependency-free Python, so the workflow,
controls and tests run anywhere in seconds. The same contracts map onto
Foundry-hosted agents for production (see
[Azure / Foundry deployment](docs/azure-foundry-deployment.md)).

## Why this shape

Most multi-agent demos put orchestration, permissions and business rules
inside prompts. That makes behaviour hard to test, audit or change safely.
This reference takes the opposite approach:

- **Agents advise, code decides.** Specialist agents produce typed findings;
  a deterministic policy engine makes the approval decision.
- **Contracts, not transcripts.** Agents exchange validated data objects,
  so each step can be unit-tested and evaluated on its own.
- **Humans where it matters.** Cost, data sensitivity and personal data
  route work to a human approver instead of an autonomous yes.
- **Traces without payloads.** Telemetry records identifiers, decisions and
  timings — not request content — so observability does not become a data
  leak.
- **Evaluation as a gate.** Expected decisions for representative requests
  are pinned in `evals/cases.jsonl` and checked on every change.

## Architecture

```mermaid
flowchart LR
    U[Requester] --> IN[Intake agent<br/>validate + normalise]
    IN --> R[Risk agent]
    IN --> C[Compliance agent]
    R --> P{Policy gate<br/>deterministic rules}
    C --> P
    P -->|blocked| X[Blocked<br/>with rule references]
    P -->|needs approval| H[Human approver]
    H -->|reject| X
    H -->|approve| PL[Planner agent]
    P -->|within limits| PL
    PL --> RV[Reviewer agent]
    RV --> OUT[Execution plan<br/>+ findings + trace id]

    subgraph Cross-cutting
        T[Structured tracing<br/>OpenTelemetry-shaped]
        E[Evaluation dataset<br/>CI gate]
        G[Governance<br/>identity, data, audit]
    end
    IN -.-> T
    P -.-> T
    OUT -.-> T
```

In Azure, the agents run as Foundry agents (or Microsoft Agent Framework
workflows hosted in Foundry), identity comes from Microsoft Entra ID with
managed identities, secrets live in Key Vault, and traces land in
Application Insights. The policy gate, contracts and evaluation dataset do
not change.

```mermaid
flowchart TB
    subgraph Azure subscription
        subgraph Foundry project
            A1[Intake agent]
            A2[Risk agent]
            A3[Compliance agent]
            A4[Planner agent]
            A5[Reviewer agent]
        end
        MI[Managed identity]
        KV[Key Vault]
        AI[Application Insights]
        LA[Log Analytics]
        POL[Policy gate service]
    end
    APP[Business application] --> A1
    A1 --> A2 & A3 --> POL --> A4 --> A5 --> APP
    MI -.-> A1 & POL
    KV -.-> POL
    A1 & A2 & A3 & A4 & A5 -. traces .-> AI --> LA
```

## Quick start

Requires Python 3.11+. No third-party packages for the local workflow.

```bash
git clone https://github.com/usmansajid2020/enterprise-agentic-ai-architecture.git
cd enterprise-agentic-ai-architecture
python -m venv .venv && source .venv/bin/activate
pip install -e .

enterprise-agents run --demo
enterprise-agents run examples/requests/needs-approval.json --approve
enterprise-agents run examples/requests/blocked.json        # exits 2: blocked
enterprise-agents evaluate evals/cases.jsonl
enterprise-agents agents list
enterprise-agents agents invoke risk examples/requests/needs-approval.json
enterprise-agents orchestrate examples/requests/needs-approval.json --approve
enterprise-agents dashboard            # http://127.0.0.1:8765/ (demo data)
```

Without installing:

```bash
PYTHONPATH=src python -m enterprise_agents.cli run --demo
PYTHONPATH=src python -m unittest discover -s tests
```

### What the demo shows

| Example | Decision | Why |
| --- | --- | --- |
| `low-risk.json` | `approved` | Public data, low cost, within automated limits |
| `needs-approval.json` | `pending_approval` → `approved` with `--approve` | Confidential data + personal data |
| `blocked.json` | `blocked` | Restricted data must not be shared externally (rule `POL-001`) |

Add `--trace trace.jsonl` to any run to inspect the span events.

### Agent registry

Every agent sits behind one adapter contract — a validated descriptor
(`agent_id`, platform, capabilities) plus `invoke` and `health` — so
orchestration code does not branch on where an agent runs. The five
workflow agents are registered as local demo agents; list, filter,
health-check and invoke them from the CLI (`agents list|health|invoke`)
or via `demo_registry()` in Python. Only the local adapter is
implemented: descriptors may declare Foundry, Copilot Studio, SAP, HTTP
or MCP, but those adapters do not exist yet and nothing here makes a
network call. See [Agent registry and adapters](docs/agent-registry.md).

### Orchestration core

Pipelines are ordered steps that name a *capability*, not an agent or a
platform: the orchestrator routes each step to a registered agent,
hands prior outputs to later steps, and consults a policy gate (allow /
require human approval / block) before a step runs. All steps are routed
before any run, so a misconfigured pipeline fails up front. The demo
pipeline runs intake → risk → compliance → planner → reviewer through
the registry with the deterministic policy gate before planning:
`enterprise-agents orchestrate <request.json> [--approve]` (exit 0
completed, 2 blocked, 3 waiting for approval). Execution is sequential
and in process with no resume; see
[Orchestration core](docs/orchestration-core.md).

### Dashboard

One read-only view over the registry and pipeline runs — agents and
their health, runs, step traces (routing, handoffs, durations) and
every step waiting for a human decision, with the gate's reason.
`enterprise-agents dashboard` serves it locally with demo data (the
five local agents over a completed, a pending-approval and a blocked
sample run); `--json` prints the versioned state and `--output FILE`
writes a standalone HTML page. Approvals are shown, not taken, and
step outputs and request payloads are never displayed. See
[Orchestration dashboard](docs/dashboard.md).

### Request contract

Request JSON is validated strictly before any agent runs. Unknown fields,
string-encoded booleans or costs, non-finite costs, and non-string text or
lawful-basis values are rejected with a named error. This is deliberate: a
misspelled control field such as `contains_personal_dat` fails fast instead
of being ignored while the remaining request is assessed as if personal data
were absent. System names are trimmed and de-duplicated; a blank lawful
basis is treated as missing.

## Repository layout

```text
src/enterprise_agents/
  models.py       Typed contracts exchanged between agents
  agents.py       Intake, risk, compliance, planner, reviewer agents
  policy.py       Deterministic policy gate (the control plane)
  workflow.py     Sequential + concurrent orchestration, human approval
  registry.py     Agent registry, adapter contract, local demo agents
  orchestration.py Capability routing, handoffs, policy gate, approval
  dashboard.py    Agents/runs/traces/approvals state, HTML page, local server
  tracing.py      OpenTelemetry-shaped structured traces
  evaluation.py   Offline evaluation harness
  foundry.py      Foundry configuration validation + agent definitions
  cli.py          enterprise-agents command
examples/         Sample requests for each decision path
evals/            Evaluation dataset (expected decisions)
tests/            Unit tests (standard library only)
docs/             Architecture, patterns, governance, observability, Azure
infra/            Bicep for supporting Azure resources
```

## Documentation

- [Architecture](docs/architecture.md) — components, contracts, data flow
- [Agent registry and adapters](docs/agent-registry.md) — one contract
  for agents on any platform; local adapter and demo registry today
- [Orchestration core](docs/orchestration-core.md) — capability-routed
  pipelines, handoffs, policy gate and human approval over the registry
- [Orchestration dashboard](docs/dashboard.md) — agents, runs, traces
  and pending approvals in one read-only view; demo mode, JSON, HTML
- [Orchestration patterns](docs/orchestration-patterns.md) — sequential,
  concurrent, handoff, group chat, manager-led; when to use each
- [Governance & security](docs/governance-security.md) — identity, data
  handling, policy design, audit
- [Observability & evaluation](docs/observability-evaluation.md) — tracing,
  metrics, evaluation datasets, release gates
- [Azure / Foundry deployment](docs/azure-foundry-deployment.md) — mapping
  this reference onto Microsoft Foundry, step by step
- [Architecture decisions](docs/adr/) — why the control plane is code

## Design principles

1. **Start with one agent.** Add agents when responsibilities, tools or
   permissions genuinely differ — not for diagram symmetry.
2. **Least privilege per agent.** Each agent gets only the tools and data
   its job needs; the planner never needs raw personal data.
3. **Deterministic controls.** Anything with compliance, cost or safety
   consequences is enforced in tested code, never only in instructions.
4. **Evaluate before you scale.** A small, honest evaluation dataset beats
   a large demo. Grow it from real failures.
5. **Trace everything, store little.** Full decision lineage, minimal
   payload retention.

## Status and limits

This is a reference implementation. The local agents are deterministic
stand-ins that keep the contracts, policy gate and tracing honest offline;
they do not call a model, and the agent registry ships only a local
adapter — Foundry, Copilot Studio and SAP adapters are integration
points, not working integrations. Production use means swapping each agent for a
Foundry-hosted equivalent, connecting identity and telemetry as described
in the deployment guide, and replacing the sample policy thresholds with
your organisation's own. Nothing here deploys to Azure by itself, and the
Bicep template provisions supporting resources only — review it against
your landing-zone standards before use.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Security reports:
[SECURITY.md](SECURITY.md).

## Licence

MIT — see [LICENSE](LICENSE).
