# Governance & security

## Identity

- Use Microsoft Entra ID with **managed identities** per workload; no API
  keys in code, prompts or repository files.
- Give each agent its own identity and least-privilege role assignments.
  The planner does not need the compliance agent's data access.
- Human approvers authenticate as themselves; approvals record who, when
  and what risk summary they saw.

## Data handling

- Classify data at intake (`public` → `restricted`) and let the policy
  gate enforce handling rules from that classification.
- Personal data requires a recorded lawful basis before processing;
  missing basis is a hard block (`POL-002`), not a warning.
- Restricted data is never shared externally (`POL-001`).
- Traces exclude request payloads by design. If you add payload logging,
  treat the telemetry store as a personal-data system: retention, access
  control and deletion included.

## Policy design

- Rules are code with stable references, unit tests and evaluation cases.
  Changing a threshold is a reviewed pull request, not a prompt edit.
- Separate **blocking** rules (never proceed) from **routing** rules
  (a human decides) from **advisory** findings (recorded, non-blocking).
- Tune thresholds from evaluation data and incident reviews; record the
  reasoning in an ADR when a threshold changes materially.

## Prompt and tool safety (hosted agents)

- Treat retrieved content and tool output as untrusted input; never let it
  override system instructions or policy.
- Allow-list tools per agent; validate tool arguments against schemas
  before execution; require approval for write/destructive tools.
- Keep secrets in Key Vault and inject them at runtime; rotate on a
  schedule and on personnel change.

## Audit

Persist, per request: input hash, classification, findings with rule
references, decision, approver identity (if any), model/deployment versions
and trace id. That record — not the chat transcript — is what an auditor
needs.

## Pre-production checklist

- [ ] Threat model reviewed (prompt injection, data exfiltration, tool abuse)
- [ ] Evaluation dataset covers blocking, routing and approval paths
- [ ] Red-team / adversarial cases added to the dataset
- [ ] Retention and deletion defined for requests, traces and approvals
- [ ] Cost guardrails: per-request token budget, alerting on spend
- [ ] Rollback plan for agent/model version changes
