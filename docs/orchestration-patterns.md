# Orchestration patterns

Choose by information flow and control requirements, not by fashion. This
repository implements **sequential + concurrent + human-in-the-loop**; the
other patterns are documented so the trade-offs are explicit.

| Pattern | Shape | Use when | Watch out for |
| --- | --- | --- | --- |
| Sequential | A → B → C | Each step builds on the last (draft → review → publish) | Latency adds up; one weak step poisons the chain |
| Concurrent | A, B, C in parallel → merge | Independent assessments (risk, compliance, cost) | Merge logic must be deterministic and tested |
| Handoff | Agents transfer control by context | Triage/routing, specialist escalation | Loops; unclear ownership of the final answer |
| Group chat | Shared conversation, dynamic turns | Open-ended collaboration, negotiation | Cost, drift, hard to evaluate; cap turns |
| Manager-led (magentic) | A manager plans and delegates | Complex, decomposable tasks with unknown steps | Manager becomes a single point of failure; needs strong evaluation |
| Human-in-the-loop | Workflow pauses for a person | Cost, safety, legal or irreversible actions | Queue design: timeouts, delegation, audit of who approved |

## Guidance

- **Default to sequential.** It is the easiest pattern to test, trace and
  explain to auditors.
- **Parallelise assessments, not decisions.** Independent scoring is safe to
  run concurrently; the decision stays in one deterministic place.
- **Bound every loop.** Handoff and group-chat patterns need maximum turns,
  token budgets and a defined exit to a human.
- **One owner per outcome.** However many agents contribute, exactly one
  component is accountable for the final decision.
- **In Microsoft Foundry**, orchestration logic belongs in code (Microsoft
  Agent Framework workflows) with Foundry providing hosting, identity and
  observability. Check current Microsoft Learn guidance before building:
  platform capabilities and retirement dates in this area change quickly.
