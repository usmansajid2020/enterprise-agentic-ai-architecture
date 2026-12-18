# ADR 0002: Offline-first reference implementation

Status: accepted

## Context

A reference architecture that needs cloud credentials to demonstrate its
controls will not be run, tested or trusted. Model-backed behaviour also
makes regression tests flaky and expensive.

## Decision

Ship a dependency-free local implementation with deterministic agents that
honour the same contracts, policy gate, tracing and evaluation as the
hosted design. Cloud mapping is documented, and configuration validation
for Foundry is included, but no network calls are made locally.

## Consequences

- Anyone can clone, run and test the workflow in seconds.
- Evaluation results are reproducible in CI.
- The local agents demonstrate control flow, not model quality; hosted
  evaluation remains necessary before production use.
