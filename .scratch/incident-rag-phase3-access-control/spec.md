# Incident RAG Phase 3a: Per-document access control

**Status:** Approved (2026-12-18), amended for explicit access denial (2026-12-19); tickets 01–06 implemented. Acceptance is reported in [phase3-access-control-acceptance.md](../../docs/evidence/phase3-access-control-acceptance.md).
**Triage:** ready-for-agent
**Scope:** Phase 3 split. This spec covers per-document access controls only. Incremental indexing, PII handling and audit logging are not in scope and would need their own spec. Builds on the Phase 1 and Phase 2 specs; where this spec is silent, they still apply.

## Problem Statement

Every postmortem in the index is visible to every question. If the corpus mixed documents with different audiences, a user could read, through retrieved chunks or a generated answer, material they should not see. The brief requires restricted documents never to appear in retrieved results or answers.

## Solution

Every manifest entry names the users allowed to see it. The shared pipeline restricts returned retrieval results and generated evidence to documents that list the asking user. A document with no user, an empty user list, or a malformed one is visible to nobody (deny by default). A question asked with no user gets the cautious abstention without a provider call. For a named user, the pipeline gives a generic access-denied error when no approved documents are permitted or when a denied source is a stronger vector match than the best permitted source. It never includes the denied document's title, URL or text in that message. The CLI takes `--user`, and the UI has an "Act as user" selector. That selector is a test simulation, not authentication or a production security boundary.

## User Stories

1. As a corpus maintainer, I want each manifest entry to list its allowed users, so that who may see a document is reviewable in a diff.
2. As a corpus maintainer, I want a document with no allowed users to be visible to nobody, so that forgetting to set access fails closed.
3. As a corpus maintainer, I want a malformed `allowed_users` value (not a list of non-empty strings) rejected by manifest validation, so that a typo cannot widen or silently drop access.
4. As a user, I want retrieval to return only chunks from documents I am allowed to see, so that restricted text never reaches my results.
5. As a user, I want answers and citations built only from those chunks, so that restricted documents never appear in an answer.
6. As a user, I want a question with no user to get the cautious "I couldn't find this in the corpus" message, and a named user with no access or a restricted best match to get a generic access-denied error, so the restriction is explicit without naming the document.
7. As a developer, I want returned vector and keyword rankings, fusion, and generation to use only permitted chunks, while a separate distance-only probe may classify a denied vector match, so restricted text never reaches user-visible results or the model.
8. As a developer, I want access read from the manifest at query time, so that changing a document's users takes effect without re-ingesting.
9. As a developer, I want the CLI, UI and eval to use the same pipeline function and the same user argument, so that access logic is not duplicated.
10. As a developer, I want `make ask` to take `--user` through `ARGS`, so that I can try each user.
11. As a user of the UI, I want an "Act as user" selector labelled as a test simulation, so that I can see per-user results without any login.
12. As a developer, I want `make eval` to name the user it runs as, so that scores are not silently measured against a restricted view.
13. As a developer, I want tests proving restricted documents never appear in retrieved chunks, citations, the generation prompt or the answer, for both modes, so that the guarantee is enforced.

## Implementation Decisions

- **Manifest field.** Each candidate has `allowed_users`: a list of non-empty user-name strings. Missing, `null` or empty means denied to everyone and is a valid entry that nobody can see. A wrong type (not a list of non-empty strings) fails validation as a problem found by `find_problems`; it is never silently treated as empty. User names are compared exactly and case-sensitively.
- **Source of truth.** The manifest, not the index. At query time the pipeline derives the set of source URLs the user may see from the manifest, so no chunk metadata change and no re-ingestion is needed, and an ACL edit applies on the next question. Documents denied to everyone are still ingested.
- **Corpus migration.** The existing manifest entries gain `allowed_users`. The initial assignment is a demo split chosen at implementation time and reviewed by the user: a small set of demo users (for example `alice`, `bob`) and a few restricted documents, so the demo shows different results per user. Counts are quoted from `make verify-corpus`.
- **Pipeline seam.** `retrieve` and `answer_question` gain a `user: str | None` argument. `None` or an unknown user yields no accessible documents. The user-facing vector query filters source URLs as a Chroma `where` before top-k; the keyword index is scored over permitted chunks only, so the returned vector and keyword rankings and fusion use only permitted material. For a named user, a separate Chroma query over denied URLs requests only distances (`include=["distances"]`); if its best score is higher than the best permitted vector score, retrieval raises `AccessDeniedError("Access denied.")`. This classification probe intentionally compares ranking scores across the access boundary, but never returns document text or metadata and never provides chunks to generation. A named user with no permitted approved sources gets the same generic error before opening the vector store; no user retains the zero-chunk abstention without embedding or generation. Because the cached keyword index covers the whole collection, the per-user view must be derived from it, not scored over it and filtered afterwards.
- **Only manifest-approved documents count.** A source in the index that is absent from the manifest, or rejected by corpus validation, is visible to nobody.
- **Fail closed.** If the manifest cannot be read or validated at query time, retrieval raises an error and returns nothing; it never falls back to unrestricted access.
- **Denial disclosure.** A generic `Access denied.` message intentionally signals that the user's view is restricted. It does not disclose titles, URLs or content. The no-user path remains the cautious abstention, and manifest errors do not identify restricted documents.
- **CLI.** `--user`, defaulting to the `INCIDENT_RAG_USER` environment variable, otherwise no user (so the default sees nothing).
- **UI.** An "Act as user" selector on the Ask tab, populated from the manifest's users plus a "(no user)" option, with a caption that it is a test simulation, not authentication. The selected user is passed to the shared pipeline; the UI contains no filtering logic. The display-only history is tied to the user it was asked as: switching user clears it, so one simulated user's answers are never shown to another.
- **Eval.** `make eval` takes `--user` (also `INCIDENT_RAG_USER`) and records it in the results and the run fingerprint. A run with no user is rejected with a clear message rather than scoring an empty view. When the chosen user cannot see an eval question's expected sources, the run warns with the question IDs (not titles), because those scores would reflect the restriction, not retrieval quality. Retrieval-only scoring treats `AccessDeniedError` as an empty result (a miss), not as an aborted evaluation. The committed baseline predates access control and is unaffected.
- **Documentation.** README (command and configuration tables, the simulation caveat) and glossary (*User*, *Access control*) change in the same commit as the code.

## Testing Decisions

- **Seam: the shared pipeline.** Use real Chroma with fake embeddings and a mocked generation client, as in `test_ingest.py` and `test_pipeline.py`. A synthetic manifest has a denied document that is the best vector match. Assert that a named user receives only the generic denial, with no restricted text or identifiers and no generation call, in both modes. For a query whose best match is permitted, assert that the other user's retrieved chunks, citations, prompt and answer remain permitted-only. A separate hybrid test proves restricted text cannot alter permitted keyword statistics or fusion.
- **Manifest tests** (`test_corpus.py`): valid lists, missing and empty lists load and deny, wrong types fail validation.
- **Thin layers.** CLI tests for `--user`, the environment default and `ARGS` forwarding; an eval test for the required user; the UI is checked by a manual walkthrough with a screenshot per user.
- Real provider calls remain a manual smoke test; `make test` stays offline.

### Acceptance criteria and verification

| ID | Acceptance criterion | Verification |
| --- | --- | --- |
| AC-1 | Every manifest entry carries `allowed_users`; a missing or empty list denies everyone; a malformed value fails validation. | `tests/test_corpus.py`; `make verify-corpus`. |
| AC-2 | In `vector` and `hybrid` modes, returned chunks and keyword/fusion rankings use only sources listing the user; a separate distance-only probe may classify a denied vector best match. | Pipeline tests with a restricted best-match document and a probe that requests distances only. |
| AC-3 | Restricted documents never appear in citations, the generation prompt or the answer for an unauthorized user. | Pipeline tests inspecting the mocked generation call and result. |
| AC-4 | No user gets the cautious abstention without embedding or generation. A named user with no permitted sources, or a denied vector best match stronger than every permitted match, gets generic `Access denied.` without title, URL or text and without generation. | Pipeline and CLI/UI tests. |
| AC-5 | A manifest edit changes access on the next question with no re-ingest; an unreadable manifest denies access rather than allowing it. | Pipeline tests. |
| AC-6 | The CLI (`--user`, `INCIDENT_RAG_USER`) and UI ("Act as user") use the shared pipeline argument; the UI labels the selector a simulation, not authentication, and switching user clears the display history. | CLI tests; UI walkthrough with a screenshot per user. |
| AC-7 | `make eval` requires a user and records it in results and the fingerprint. | `tests/test_eval.py`. |
| AC-8 | `make test` (pytest, strict mypy) passes offline; README and glossary are updated in the same commit. | `make test`; review. |

## Out of Scope

- Incremental indexing, PII handling and audit logging (other Phase 3 items; an audit log is kept only if a later demo needs it).
- Authentication, sessions, passwords, groups, roles or a user database; the selector is a simulation.
- Chunk-level or field-level permissions; access is per whole document.
- Preventing the generic denial from indicating that the question may match inaccessible material.
- Encrypting the index or protecting local files from someone with disk access.

## Further Notes

- Decisions made on the "deny by default" instruction: `allowed_users` is a list (one user is a list of one); access is read from the manifest at query time instead of being stored in chunk metadata; no user means no access. The explicit-denial amendment relaxes the prior identical-abstention rule for named users, and is recorded in ADR 0004.
- Because the default user is none, existing `make ask` and `make eval` calls need `--user` or `INCIDENT_RAG_USER` after this lands. That breaking change follows directly from deny by default.
