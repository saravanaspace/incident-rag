# 03: Take the user in the CLI and eval

**What to build:** `make ask` and `make eval` name the user they act as and pass it to the shared pipeline. Spec: [spec.md](../spec.md).

**Blocked by:** 02

**Status:** open

- [ ] The CLI accepts `--user`, defaulting to `INCIDENT_RAG_USER`, otherwise no user; `make ask QUESTION="..." ARGS="--user alice"` forwards it.
- [ ] With no user the CLI prints the cautious abstention (exit code unchanged for an abstention) and makes no generation call.
- [ ] `make eval` accepts `--user` and `INCIDENT_RAG_USER`, rejects a run with no user with a clear message, passes the user to the shared retrieval and answer functions, and records it in the results and the run fingerprint so a resume cannot mix users, and warns with question IDs when the user cannot see an eval question's expected sources.
- [ ] The Eval results tab shows the user a run was made as when the results record one; the committed pre-access-control baseline still renders.
- [ ] Tests cover the CLI option, the environment default and `ARGS` forwarding, the eval's required user, and the fingerprint change. `make test` passes offline.
