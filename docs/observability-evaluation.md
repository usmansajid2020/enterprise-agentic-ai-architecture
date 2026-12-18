# Observability & evaluation

## Tracing

Every run emits structured spans (`workflow`, `agent.intake`,
`agents.concurrent`, `policy.gate`, `human.approval`, `agent.planner`,
`agent.reviewer`) with a shared trace id, durations and decision attributes.
Locally they are JSONL; in Azure they map to OpenTelemetry spans in
Application Insights, where Foundry surfaces agent traces, token usage,
tool calls and errors.

Record: identifiers, classifications, scores, decisions, rule references,
model/deployment names, token counts, latency.
Do not record by default: request text, personal data, secrets.

## Metrics that matter

| Metric | Why |
| --- | --- |
| Decision mix (approved / pending / blocked) | Detects policy or input drift |
| Human approval rate and override rate | Shows whether routing thresholds fit reality |
| Latency per agent (p50/p95) | Finds the slow step before users do |
| Token cost per request | Keeps unit economics honest |
| Evaluation accuracy on the pinned dataset | Release gate |
| Blocked-rule frequency | Spots upstream data-quality problems |

## Evaluation

`evals/cases.jsonl` pins expected decisions for representative requests.
Run it locally or in CI:

```bash
enterprise-agents evaluate evals/cases.jsonl
```

Grow the dataset from production: every surprising decision, incident or
policy change becomes a case. For model-backed agents, extend the same
harness with output-quality criteria (groundedness, task completion,
tool-call accuracy) and score sampled live traffic, not only offline cases.
Keep a held-out set that prompt/model tuning never sees.

## Release gates

1. Unit tests pass.
2. Evaluation dataset passes with no regressions.
3. New behaviour ships with new cases proving it.
4. Agent/model version changes are canaried with trace comparison before
   full rollout.
