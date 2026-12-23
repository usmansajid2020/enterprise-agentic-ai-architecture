# Changelog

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
