# 05: Expose the answer pipeline through the CLI

**What to build:** A one-question CLI experience that answers from the persistent corpus and prints a grounded response with source citations.

**Blocked by:** 04: Ingest postmortems into a persistent local index

**Status:** resolved

- [x] `make ask QUESTION="..."` answers one question per invocation.
- [x] The CLI delegates retrieval and generation to the shared pipeline rather than implementing business logic itself.
- [x] Output includes the answer and numbered citations that map to source metadata.
- [x] Unsupported questions produce an explicit `Abstained:` message rather than a success-shaped unsupported answer.
- [x] A manual API-backed smoke query runs with user-provided environment credentials and no committed secrets (recorded in issue 07).

## Answer

Implemented in [`cli.py`](../../../src/incident_rag/cli.py), tested in
[`test_cli_ui.py`](../../../tests/test_cli_ui.py). Missing credentials, a
missing or empty index, and an embedding-model mismatch print `error: ...` to
stderr and exit 1 without a traceback.
