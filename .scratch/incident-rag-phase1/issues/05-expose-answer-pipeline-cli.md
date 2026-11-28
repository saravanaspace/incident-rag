# 05: Expose the answer pipeline through the CLI

**What to build:** A one-question CLI experience that answers from the persistent corpus and prints a grounded response with source citations.

**Blocked by:** 04: Ingest eligible postmortems into a persistent local index

**Status:** ready-for-agent

- [ ] `make ask QUESTION="..."` answers one question per invocation.
- [ ] The CLI delegates retrieval and generation to the shared pipeline rather than implementing business logic itself.
- [ ] Output includes the answer and citations that map to source metadata.
- [ ] Unsupported questions produce an explicit abstention rather than a success-shaped unsupported answer.
- [ ] A manual API-backed smoke query can run with user-provided environment credentials and no committed secrets.
