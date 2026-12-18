# Incident RAG Phase 3a: Per-document access control

**Status:** Approved (2026-12-18); tickets 01–05 implemented; acceptance reported in [phase3-access-control-acceptance.md](../../docs/evidence/phase3-access-control-acceptance.md): AC-1 to AC-5, AC-7, AC-8 passed, AC-6 partial (UI verified with real retrieval and local mock generation; live provider returned 401, no live smoke passed)
**Triage:** ready-for-agent
**Scope:** Phase 3 split. This spec covers per-document access controls only. Incremental indexing, PII handling and audit logging are not in scope and would need their own spec. Builds on the Phase 1 and Phase 2 specs; where this spec is silent, they still apply.

## Problem Statement

Every postmortem in the index is visible to every question. If the corpus mixed documents with different audiences, a user could read, through retrieved chunks or a generated answer, material they should not see. The brief requires restricted documents never to appear in retrieved results or answers.

## Solution

Every manifest entry names the users allowed to see it. The shared pipeline takes the asking **user** and restricts retrieval to documents that list that user, before ranking, in both `vector` and `hybrid` modes. A document with no user, an empty user list, or a malformed one is visible to nobody (deny by default). A question asked with no user sees nothing and gets the cautious abstention without a provider call. The CLI takes `--user`, and the UI has an "Act as user" selector. That selector is a test simulation, not authentication or a production security boundary.

## User Stories

1. As a corpus maintainer, I want each manifest entry to list its allowed users, so that who may see a document is reviewable in a diff.
2. As a corpus maintainer, I want a document with no allowed users to be visible to nobody, so that forgetting to set access fails closed.
3. As a corpus maintainer, I want a malformed `allowed_users` value (not a list of non-empty strings) rejected by manifest validation, so that a typo cannot widen or silently drop access.
4. As a user, I want retrieval to return only chunks from documents I am allowed to see, so that restricted text never reaches my results.
5. As a user, I want answers and citations built only from those chunks, so that restricted documents never appear in an answer.
6. As a user, I want a question with no user, or a user with no accessible documents, to get the cautious "I couldn't find this in the corpus" message, so that the app neither errors nor hints that restricted documents exist.
7. As a developer, I want the filter applied before ranking in both retrieval modes, so that top-k is filled from permitted chunks and restricted text never reaches the ranker or the model.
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
- **Pipeline seam.** `retrieve` and `answer_question` gain a `user: str | None` argument. `None` or an unknown user yields no accessible documents. The filter is pushed into the vector query as a Chroma `where` on `source_url`, and the keyword index is scored over the permitted chunks only, so document frequencies, vector top-k and fusion are all computed without restricted text. Because the cached keyword index covers the whole collection, the per-user view must be derived from it, not scored over it and filtered afterwards. With nothing accessible, the existing zero-chunk path returns the abstention without calling generation.
- **Only manifest-approved documents count.** A source in the index that is absent from the manifest, or rejected by corpus validation, is visible to nobody.
- **Fail closed.** If the manifest cannot be read or validated at query time, retrieval raises an error and returns nothing; it never falls back to unrestricted access.
- **No leakage in messages.** The "no access" abstention is the same cautious message as "no evidence". Errors and logs do not name restricted documents.
- **CLI.** `--user`, defaulting to the `INCIDENT_RAG_USER` environment variable, otherwise no user (so the default sees nothing).
- **UI.** An "Act as user" selector on the Ask tab, populated from the manifest's users plus a "(no user)" option, with a caption that it is a test simulation, not authentication. The selected user is passed to the shared pipeline; the UI contains no filtering logic. The display-only history is tied to the user it was asked as: switching user clears it, so one simulated user's answers are never shown to another.
- **Eval.** `make eval` takes `--user` (also `INCIDENT_RAG_USER`) and records it in the results and the run fingerprint. A run with no user is rejected with a clear message rather than scoring an empty view. When the chosen user cannot see an eval question's expected sources, the run warns with the question IDs (not titles), because those scores would reflect the restriction, not retrieval quality. The committed baseline predates access control and is unaffected.
- **Documentation.** README (command and configuration tables, the simulation caveat) and glossary (*User*, *Access control*) change in the same commit as the code.

## Testing Decisions

- **Seam: the shared pipeline.** Use real Chroma with fake embeddings and a mocked generation client, as in `test_ingest.py` and `test_pipeline.py`. A synthetic manifest has a restricted document that is the best match for the question on both vector and keyword ranking. Assert that for another user and for no user, the restricted text and source never appear in retrieved chunks, citations, the generation prompt or the answer, in both modes, and that the permitted user still gets it.
- **Manifest tests** (`test_corpus.py`): valid lists, missing and empty lists load and deny, wrong types fail validation.
- **Thin layers.** CLI tests for `--user`, the environment default and `ARGS` forwarding; an eval test for the required user; the UI is checked by a manual walkthrough with a screenshot per user.
- Real provider calls remain a manual smoke test; `make test` stays offline.

### Acceptance criteria and verification

| ID | Acceptance criterion | Verification |
| --- | --- | --- |
| AC-1 | Every manifest entry carries `allowed_users`; a missing or empty list denies everyone; a malformed value fails validation. | `tests/test_corpus.py`; `make verify-corpus`. |
| AC-2 | In `vector` and `hybrid` modes, a user's retrieved chunks come only from documents that list them, filtered before ranking. | Pipeline tests with a restricted best-match document. |
| AC-3 | Restricted documents never appear in citations, the generation prompt or the answer for an unauthorized user. | Pipeline tests inspecting the mocked generation call and result. |
| AC-4 | No user, or a user with no accessible documents, gets the cautious abstention without a generation call. | Pipeline and CLI tests. |
| AC-5 | A manifest edit changes access on the next question with no re-ingest; an unreadable manifest denies access rather than allowing it. | Pipeline tests. |
| AC-6 | The CLI (`--user`, `INCIDENT_RAG_USER`) and UI ("Act as user") use the shared pipeline argument; the UI labels the selector a simulation, not authentication, and switching user clears the display history. | CLI tests; UI walkthrough with a screenshot per user. |
| AC-7 | `make eval` requires a user and records it in results and the fingerprint. | `tests/test_eval.py`. |
| AC-8 | `make test` (pytest, strict mypy) passes offline; README and glossary are updated in the same commit. | `make test`; review. |

## Out of Scope

- Incremental indexing, PII handling and audit logging (other Phase 3 items; an audit log is kept only if a later demo needs it).
- Authentication, sessions, passwords, groups, roles or a user database; the selector is a simulation.
- Chunk-level or field-level permissions; access is per whole document.
- Hiding the existence of restricted documents beyond not returning their text, titles or citations.
- Encrypting the index or protecting local files from someone with disk access.

## Further Notes

- Decisions made on the "deny by default" instruction: `allowed_users` is a list (one user is a list of one); access is read from the manifest at query time instead of being stored in chunk metadata; no user means no access.
- Because the default user is none, existing `make ask` and `make eval` calls need `--user` or `INCIDENT_RAG_USER` after this lands. That breaking change follows directly from deny by default.
