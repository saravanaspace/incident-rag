# 05: Document access control and report acceptance

**What to build:** The README, glossary and verification guide describe access control, and each acceptance criterion in the spec is reported passed or not passed. Spec: [spec.md](../spec.md).

**Blocked by:** 03, 04

**Status:** open

- [ ] The README command table shows `--user` and `INCIDENT_RAG_USER`, and states that the breaking default (no user sees nothing) follows from deny by default; it says the selector is a simulation, not authentication.
- [ ] The glossary gains *User* and *Access control*.
- [ ] `docs/agents/verification.md` gains an access-control smoke check: the same question as a permitted user, another user and no user.
- [ ] `docs/evidence/phase3-access-control-acceptance.md` reports AC-1 to AC-8 as passed or not passed with evidence; corpus counts are quoted from `make verify-corpus`.
- [ ] The spec status header is refreshed; `make test` (pytest and strict mypy) passes offline.
