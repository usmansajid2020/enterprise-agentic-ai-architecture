# Orchestration core

`orchestration.py` runs pipelines of capability-routed steps over the
[agent registry](agent-registry.md). A step names what it needs
(`risk-assessment`, `planning`, …), not where the agent lives, so the
same pipeline works when an agent moves from a local callable to a
platform adapter later.

## Concepts

- **Step** — `PipelineStep(name, capability, agent_id=None,
  build_payload=None, requires_approval=False)`. Names are unique within
  a pipeline. `agent_id` pins a step to one registered agent, which must
  still declare the capability.
- **Routing** — without a pin, the orchestrator picks the first agent by
  id among those declaring the capability, and records every candidate
  on the step record so the choice is auditable. All steps are routed
  before any step runs: an unroutable later step fails the run up front
  instead of leaving earlier steps half-executed.
- **Handoff** — each step's output is stored in the run context under
  the step name. A step's `build_payload(context)` can shape its input
  from the original input and prior outputs; without one, the step
  receives the original pipeline input. Step records note which step
  they received from.
- **Policy gate** — an optional `gate(step, context)` callback returns
  `GateDecision.allow()`, `.require_approval(reason)` or
  `.block(reason)` before a step runs. A step can also set
  `requires_approval=True` unconditionally.
- **Human approval** — when approval is required, the `approve(step,
  context)` callback decides. With no approver configured the run stops
  as `pending_approval`; a rejection blocks the run. Approval never
  overrides a gate block.

## Run results

`Orchestrator.run(steps, payload)` returns a `RunResult` with a status
of `completed`, `failed`, `blocked` or `pending_approval`, one record
per step (routed agent, platform, status, duration, candidates, detail,
output) and the accumulated outputs. Steps after a failure, block or
pending approval are recorded as `skipped`, never silently dropped.
`result.to_dict()` is JSON-ready for a dashboard or log.

## Demo pipeline

`demo_steps()` expresses the change-request workflow as five routed
steps — intake, risk, compliance, planner, reviewer — and
`demo_orchestrator()` wires the deterministic `PolicyEngine` in as the
gate before the planner step, so blocked requests never reach planning
and approval-worthy ones wait for a human. The reviewer step's payload
is built from the planner's plan and the assessment findings: a worked
example of a handoff.

```bash
enterprise-agents orchestrate --demo
enterprise-agents orchestrate examples/requests/needs-approval.json          # exit 3
enterprise-agents orchestrate examples/requests/needs-approval.json --approve
enterprise-agents orchestrate examples/requests/blocked.json                 # exit 2
```

Exit codes: `0` completed, `1` a step failed, `2` blocked, `3` waiting
for approval.

## Limits, honestly

Execution is sequential and in process, with no persistence: a run that
stops for approval or fails cannot be resumed, it is re-run from the
start. Approval is a synchronous callback, not a queue with identities
and expiry. Only the local registry adapter exists today, so every
routed agent is a local callable; Foundry, Copilot Studio and SAP
adapters remain integration points, not working integrations. The
step/gate vocabulary is the part designed to survive those upgrades.
