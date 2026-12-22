# 03: Take the user in the CLI and eval

**What to build:** `make ask` and `make eval` name the user they act as and pass it to the shared pipeline. Spec: [spec.md](../spec.md).

**Blocked by:** 02

**Status:** resolved

- [x] The CLI accepts `--user`, defaulting to `INCIDENT_RAG_USER`, otherwise no user; `make ask QUESTION="..." ARGS="--user alice"` forwards it.
- [x] With no user the CLI prints the cautious abstention (exit code unchanged for an abstention) and makes no generation call.
- [x] `make eval` accepts `--user` and `INCIDENT_RAG_USER`, rejects a run with no user with a clear message, passes the user to the shared retrieval and answer functions, and records it in the results and the run fingerprint so a resume cannot mix users, and warns with question IDs when the user cannot see an eval question's expected sources.
- [x] The Eval results tab shows the user a run was made as when the results record one; the committed pre-access-control baseline still renders.
- [x] Tests cover the CLI option, the environment default and `ARGS` forwarding, the eval's required user, and the fingerprint change. `make test` passes offline.

## Answer

CLI and eval now take the user and pass it to the shared pipeline.

- `cli.py`: `--user` defaults to `INCIDENT_RAG_USER`, else none, and is forwarded to `answer_question`. `make ask` already appends `ARGS`. With no user the pipeline (ticket 02) returns the abstention with no generation call. Test: `test_cli_forwards_the_user_by_option_or_environment`.
- `eval.py`: `--user`/`INCIDENT_RAG_USER`; a scoring run (full or `--retrieval-only`) with no user exits 1 before scoring with a clear message, `--validate-only` stays user-independent. The default retrieve and answer calls pass the user. The user is recorded in the results and in the run fingerprint, and the manifest hash now includes `allowed_users`, so a user or permission change cannot resume stale progress. Question IDs (never titles or content) are warned on stderr when the user cannot see expected sources. Direct function calls default to `alice`. Tests: `test_main_rejects_a_scoring_run_without_a_user_but_validates_without_one`, `test_retrieval_only_records_the_user_from_option_or_environment`, `test_run_user_is_recorded_and_separates_resumable_progress`, `test_permission_edit_changes_the_run_fingerprint`, `test_main_warns_with_ids_only_when_the_user_cannot_see_expected_sources`.
- `eval_results.py`/`ui.py`: the Eval results tab shows "Run as user: X" only when recorded; the committed baseline still renders (`test_ui_eval_tab_shows_the_recorded_run_user_only_when_present`, existing baseline test).
- `make test`: 241 passed, strict mypy clean; `git diff --check` clean. No live-provider run.
