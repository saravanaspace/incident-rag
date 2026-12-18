# Phase 3a access-control acceptance report

Branch `phase3/05-document-acceptance` (merged with `phase3/access-control` at `8f35ce0`), 2026-12-18. Spec: [spec.md](../../.scratch/incident-rag-phase3-access-control/spec.md).

**Result: AC-1 to AC-5, AC-7 and AC-8 passed. AC-6 passed for the CLI and for the UI with local mock generation, but is partial overall: no live-provider run passed.**

## Method and limits

- Automated criteria are checked by offline tests (provider calls mocked); the exact counts are under AC-8.
- The UI walkthrough ([ticket 04](../../.scratch/incident-rag-phase3-access-control/issues/04-act-as-user-selector-in-ui.md)) ran in Chromium with the real local Chroma index and manifest for retrieval, and a localhost-only mock for generation. It has not been signed off by the user as a substitute for a live smoke.
- The configured real provider key returned HTTP 401. **No live-provider test passed**, so no live answer quality is claimed. The mock's answers prove the wiring (what reaches the prompt and what is displayed), not model behaviour.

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
| AC-2 | Passed | `tests/test_access.py::test_access_bounds_retrieval_citations_prompt_and_answer_before_ranking`, `test_hybrid_keyword_statistics_depend_only_on_permitted_chunks`: a restricted best-match document is excluded before top-k, in `vector` and `hybrid`. |
| AC-3 | Passed | Same first test inspects the mocked generation call and result: no restricted citation, prompt text or answer for an unauthorized user. Also `test_non_manifest_or_rejected_sources_are_not_retrievable`. |
| AC-4 | Passed | `test_no_user_or_no_access_abstains_without_embedding_or_generation` (pipeline); CLI no-user behaviour in `tests/test_cli_ui.py`. |
| AC-5 | Passed | `test_acl_edits_grant_and_revoke_access_on_the_next_question_without_reingesting`; `test_invalid_access_manifest_fails_closed_even_after_a_successful_query` (unreadable or malformed manifest raises `AccessManifestError`, never unrestricted). |
| AC-6 | **Partial** | CLI: `test_cli_forwards_the_user_by_option_or_environment` passed. UI: `test_ui_user_selector_uses_manifest_and_environment_with_simulation_caveat` and `test_ui_switching_users_clears_display_history_and_forwards_only_current_question` passed; the selector is labelled a simulation, not authentication. Screenshots: [alice](phase3-04-ask-alice.png), [bob](phase3-04-ask-bob.png), [no user](phase3-04-ask-no-user.png), for "How did the leap second affect Cloudflare's DNS?": real retrieval gave alice the Cloudflare source, bob none (normal abstention) and no user an abstention before any generation request (the mock saw two requests in total). Partial, not fully passed, because generation was a local mock and the live provider failed with 401; no live-provider smoke has passed. |
| AC-7 | Passed | `tests/test_eval.py`: the CLI and public scoring functions reject a missing user (validate-only still works); the user is recorded from option or environment, in results and in the run fingerprint that separates resumable progress; the UI Eval tab shows it. Real local retrieval-only run (reported by the user, on integration with the existing local index): `make eval ARGS="--retrieval-only --user alice"` completed for 35 questions in both modes and wrote `data/eval-latest.json` with `user: alice`. `uv run python -m incident_rag.eval --retrieval-only --user ""` returned exit code 1 with the expected required-user message. The full API-backed answer and judge eval was not run because the configured real provider key returned 401; the retrieval-only run does not call the provider. |
| AC-8 | Passed | Final integration `make test`: 259 passed; strict mypy passed with no issues in 24 source files; `git diff --check` is clean. README (command and config tables, Phase 3 status), `GLOSSARY.md` (*User*, *Access control*), `.env.example` and the verification guide changed with the code. |

## Remaining gap

Rerun the [access-control smoke check](../agents/verification.md#access-control-smoke-check) with a valid provider key, and the UI walkthrough against the live provider, to close AC-6 fully.
