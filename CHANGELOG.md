# Changelog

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
