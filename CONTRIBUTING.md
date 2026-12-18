# Contributing

Thanks for improving this reference architecture.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

## Checks

```bash
python -m unittest discover -s tests
enterprise-agents evaluate evals/cases.jsonl
ruff check src tests
```

## Guidelines

- Keep the local workflow dependency-free and offline; cloud SDKs belong in
  optional extras and deployment code.
- Decisions stay in the deterministic policy gate. New rules need a stable
  rule reference, unit tests and evaluation cases.
- New agent behaviour needs typed contracts and trace coverage.
- Documentation claims must match what the code does. If a capability is
  planned rather than implemented, say so plainly.
- Prefer small, focused pull requests with the verification steps filled in.
