# 05: Document access control and report acceptance

**What to build:** The README, glossary and verification guide describe access control, and each acceptance criterion in the spec is reported passed or not passed. Spec: [spec.md](../spec.md).

**Blocked by:** 03, 04

**Status:** resolved

- [x] The README command table shows `--user` and `INCIDENT_RAG_USER`, and states that the breaking default (no user sees nothing) follows from deny by default; it says the selector is a simulation, not authentication.
- [x] The glossary gains *User* and *Access control*.
- [x] `docs/agents/verification.md` gains an access-control smoke check: the same question as a permitted user, another user and no user.
- [x] `docs/evidence/phase3-access-control-acceptance.md` reports AC-1 to AC-8 as passed or not passed with evidence; corpus counts are quoted from `make verify-corpus`.
- [x] The spec status header is refreshed; `make test` (pytest and strict mypy) passes offline.

## Answer

README, glossary, `.env.example` and the verification guide document access control (`--user`/`INCIDENT_RAG_USER`, the breaking no-user default, selector is a simulation) and add the access-control smoke check. [The acceptance report](../../../docs/evidence/phase3-access-control-acceptance.md) records AC-1 to AC-8 as passed. The UI was verified in Chromium first with real local retrieval and a local mock generator, then with the live provider; the retry showed Alice's cited answer, Bob's cautious abstention and no-user's pre-generation abstention. Corpus counts come from `make verify-corpus` (6 with a recorded license, 20 with unverified reuse terms, 26 approved).
