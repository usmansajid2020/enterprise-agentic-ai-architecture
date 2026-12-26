# Changelog

## 0.5.0

- Add an orchestration core (`orchestration.py`): pipelines of
  capability-routed steps over the agent registry, with deterministic
  routing (candidates recorded per step), all steps routed before any
  run, handoffs via a run context and per-step payload builders, an
  optional policy gate (allow / require approval / block), human
  approval callbacks, and JSON-ready run results that record skipped
  steps instead of dropping them.
- Express the change-request workflow as a demo pipeline
  (`demo_steps()` / `demo_orchestrator()`) with the deterministic
  `PolicyEngine` gating the planner step, and expose it in the CLI:
  `enterprise-agents orchestrate <request.json> [--approve]`, exiting 0
  completed, 1 failed, 2 blocked, 3 pending approval.
- Document the contract and its limits (sequential, in process, no
  resume; local adapter only) in `docs/orchestration-core.md`.

## 0.4.0

- Add an agent registry and adapter contract (`registry.py`): validated
  `AgentDescriptor`s (platform, capabilities, strict JSON parsing), an
  `AgentRegistry` with duplicate protection, platform/capability
  filtering, aggregated health and routed invocation, and a
  `LocalAgentAdapter` for in-process agents. The local adapter refuses
  descriptors that declare a remote platform.
- Register the five workflow agents as local demo agents
  (`demo_registry()`) and expose them in the CLI:
  `enterprise-agents agents list|health|invoke`.
- Document the contract and the honest status of platform adapters in
  `docs/agent-registry.md`. No network calls are made; Foundry, Copilot
  Studio, SAP, HTTP and MCP adapters are not implemented yet.

## 0.3.0

- Validate `ChangeRequest` strictly at the input boundary: unknown fields,
  wrongly typed values, string-encoded booleans or costs, and negative or
  non-finite costs are rejected before any agent runs.
- Normalise request text, lawful basis and system names consistently for
  both JSON input and direct construction.
- Report invalid CLI input files as a concise error instead of a traceback.

Migration: remove any extra request fields and send booleans and costs with
their native JSON types. Previously ignored misspellings of control fields
now fail fast.
