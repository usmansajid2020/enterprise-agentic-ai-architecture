# ADR 0001: Deterministic policy gate outside the model

Status: accepted

## Context

Approval decisions carry compliance, cost and safety consequences.
Encoding them only in agent instructions makes them untestable, hard to
audit and vulnerable to prompt-level manipulation.

## Decision

Agents produce typed, advisory findings. A deterministic policy engine in
code makes approve / route-to-human / block decisions from structured
signals, with stable rule references and unit tests.

## Consequences

- Policy changes are reviewed, tested code changes with evaluation cases.
- Model or instruction changes cannot silently widen approval limits.
- The gate must stay cheap and synchronous; rich judgement stays with
  agents and humans, enforcement stays with code.
