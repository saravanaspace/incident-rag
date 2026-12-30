# Phase 3a access-control acceptance report

> Historical record: corpus counts and gate output below describe the original
> 26-document corpus. The 30-document cap was removed by
> [ADR 0006](../adr/0006-expand-corpus-to-all-list-candidates.md); run
> `make verify-corpus` for current counts.

Branch `phase3/05-document-acceptance` (merged with `phase3/access-control` at `8f35ce0`), 2026-12-18. Spec: [spec.md](../../.scratch/incident-rag-phase3-access-control/spec.md).

**Result: AC-1 to AC-8 passed. The live-provider AC-6 CLI and UI smoke checks completed successfully.**

### Explicit-denial follow-up (2026-12-19)

The original live Bob screenshots below predate the explicit-denial amendment:
they show the earlier cautious abstention. The updated behavior now returns
generic `Access denied.` for a restricted best match. Focused offline tests
verify that CLI and UI display this message without document details, that
generation is skipped, and that no-user questions still abstain before
embedding. No new live-provider screenshot was captured for this follow-up;
the original AC-6 live smoke remains historical evidence only.

## Method and limits

- Automated criteria are checked by offline tests (provider calls mocked); the exact counts are under AC-8.
- The UI walkthrough ([ticket 04](../../.scratch/incident-rag-phase3-access-control/issues/04-act-as-user-selector-in-ui.md)) first ran in Chromium with real local Chroma retrieval and a localhost-only mock for generation, then completed a live-provider retry. The initial configured credential returned HTTP 401; the later live smoke succeeded.
- The mock walkthrough remains wiring evidence only. The live-provider screenshots show model behavior for this question and run; they are not a general answer-quality evaluation.

## Corpus

`make verify-corpus`, run on this branch, printed:

```
6 documents with a recorded license; 20 with unverified reuse terms.
Approved 26 of 20 required documents (at most 30); ingestion enabled.
```

The committed manifest gives alice all 26 documents and bob all but three (`test_committed_manifest_gives_alice_everything_and_bob_all_but_three`).

## Criteria

| ID | Result | Evidence |
| --- | --- | --- |
| AC-1 | Passed | `tests/test_corpus.py`: `allowed_users` loads and round-trips; missing, null or empty lists load as nobody; malformed values fail validation with "allowed_users must be a list of non-empty strings". `make verify-corpus` above passes. |
| AC-2 | Passed | `tests/test_access.py::test_access_bounds_retrieved_chunks_citations_prompt_and_answer`, `test_hybrid_keyword_statistics_depend_only_on_permitted_chunks`: returned chunks stay permitted-only in `vector` and `hybrid`. |
| AC-3 | Passed | Same first test inspects the mocked generation call and result: no restricted citation, prompt text or answer for an unauthorized user. Also `test_non_manifest_or_rejected_sources_are_not_retrievable`. |
| AC-4 | Passed | `test_no_user_abstains_and_no_access_is_denied_without_embedding_or_generation` (pipeline): no user abstains before embedding; a named user with no permitted sources gets generic denial before embedding. `test_restricted_best_match_returns_generic_access_denial_without_generation` checks both modes and skips generation. |
| AC-5 | Passed | `test_acl_edits_grant_and_revoke_access_on_the_next_question_without_reingesting`; `test_invalid_access_manifest_fails_closed_even_after_a_successful_query` (unreadable or malformed manifest raises `AccessManifestError`, never unrestricted). |
| AC-6 | Passed | CLI: `test_cli_forwards_the_user_by_option_or_environment` and `test_cli_reports_generic_access_denial_without_document_details`; live CLI smoke for the original behavior gave Alice a cited Cloudflare answer and no user a pre-generation abstention. The historical live Bob run abstained before this amendment; the updated generic denial is covered by the focused CLI test. UI: `test_ui_user_selector_uses_manifest_and_environment_with_simulation_caveat`, `test_ui_switching_users_clears_display_history_and_forwards_only_current_question`, and `test_ui_displays_generic_access_denial_without_document_details`. The selector is labelled a simulation, not authentication. Existing live screenshots are linked below and show the pre-amendment Bob abstention; no new live-provider screenshot was captured for the generic denial. |
| AC-7 | Passed | `tests/test_eval.py`: the CLI and public scoring functions reject a missing user (validate-only still works); the user is recorded from option or environment, in results and in the run fingerprint that separates resumable progress; the UI Eval tab shows it. Retrieval-only evaluation treats `AccessDeniedError` as an empty retrieval, so the comparison records a miss instead of aborting. Real local retrieval-only run (reported by the user, on integration with the existing local index): `make eval ARGS="--retrieval-only --user alice"` completed for 35 questions in both modes and wrote `data/eval-latest.json` with `user: alice`. `uv run python -m incident_rag.eval --retrieval-only --user ""` returned exit code 1 with the expected required-user message. The full API-backed answer and judge eval was not run; retrieval-only does not call the provider. |
| AC-8 | Passed | Original integration `make test`: 259 passed. Explicit-denial follow-up `make test`: 264 passed; strict mypy passed with no issues in 24 source files; `git diff --check` is clean. README, `GLOSSARY.md` (*User*, *Access control*), and the verification guide were updated for the follow-up. |

The [access-control smoke check](../agents/verification.md#access-control-smoke-check) and live UI walkthrough completed for this question. The full answer-level and judge eval remains outside AC-6 and was not run.
