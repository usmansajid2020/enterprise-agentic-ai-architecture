# Architecture

## Purpose

Process enterprise change requests through specialist agents while keeping
approval decisions deterministic, auditable and testable. The reference
scenario is change governance; the same shape fits claims triage, document
review, procurement intake and other assess-then-act workflows.

## Components

| Component | Responsibility | May it decide? |
| --- | --- | --- |
| Intake agent | Validate and normalise the request | No — reports problems |
| Risk agent | Score operational/data risk from structured signals | No — advisory score |
| Compliance agent | Check handling obligations (lawful basis, transfers) | No — advisory findings |
| Policy gate | Apply approval/blocking rules | **Yes — only component that decides** |
| Human approver | Approve or reject routed work | Yes, when routed |
| Planner agent | Produce an execution plan for approved work | No |
| Reviewer agent | Quality-check the assembled result | No |
| Tracing | Record spans, decisions, timings | n/a |
| Evaluation harness | Pin expected decisions; gate changes in CI | n/a |

## Data flow

```mermaid
sequenceDiagram
    participant App as Business application
    participant In as Intake
    participant Risk as Risk agent
    participant Comp as Compliance agent
    participant Pol as Policy gate
    participant Human as Human approver
    participant Plan as Planner + Reviewer

    App->>In: ChangeRequest (typed)
    In-->>App: findings if incomplete
    par concurrent assessment
        In->>Risk: request
        In->>Comp: request
    end
    Risk-->>Pol: score + findings
    Comp-->>Pol: score + findings
    alt blocked by rule
        Pol-->>App: blocked + rule references
    else approval required
        Pol->>Human: request + risk summary
        Human-->>Pol: approve / reject
    end
    Pol->>Plan: approved request
    Plan-->>App: execution plan + findings + trace id
```

## Contracts

`ChangeRequest` is the only input shape. Required fields are validated at
the boundary; unknown fields, unknown data classifications, wrongly typed
values and negative or non-finite costs are rejected before any agent runs.
Rejecting unknown fields prevents a misspelled control field from silently
bypassing the policy checks that depend on it. Findings always carry the
producing agent, a severity and a stable rule reference (`POL-001`,
`RISK-002`, …) so audit logs and evaluation failures point at exact rules.

## Failure behaviour

- Invalid input fails fast with a `ValueError` naming the problem.
- A blocked request returns findings and **no plan**; planning code is
  unreachable for blocked work.
- Tracing records errors and re-raises; it never swallows failures.
- Concurrent assessments merge in a fixed order, so identical inputs give
  identical outputs — a prerequisite for meaningful evaluation.

## Scaling notes

- Agents are stateless; scale horizontally behind a queue or API.
- Keep the policy gate synchronous and cheap; it is on every request path.
- Model-backed agents add latency and cost per call. Cache intake results
  by request hash, and reserve larger models for planning/review.
- Persist workflow state (request, findings, decision, approver) in your
  system of record; traces are telemetry, not the audit store.
