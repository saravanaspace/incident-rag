# 05: Add the approximate judge pass and resumable runs

**What to build:** The complete `make eval` adds an LLM-as-judge pass that gives each non-abstained answer approximate correctness and faithfulness scores, and a run that is interrupted, rate-limited or budget-stopped resumes without repeating completed provider calls. Bundle A.

**Blocked by:** 04: Run the answer-level eval without overloading the provider

**Status:** resolved

- [x] Each non-abstained answer is judged once, for correctness and faithfulness together, from the question, answer, expected source URLs, and retrieved chunk text with source URLs (not full documents); both are validated integer scores 0–2 per the spec rubric.
- [x] Scores are reported as means over successfully judged, non-abstained answers with the denominator and failed-judge count, labelled "approximate"; a non-abstained answer to an unanswerable question gets correctness 0 and is still judged for faithfulness.
- [x] The judge model is set by its own environment variable (default `openai/gpt-oss-20b`), judge prices are configurable, and judge cost is recorded separately from answer cost. Judge output never feeds retrieval metrics.
- [x] A failed provider call or invalid judge response is recorded by stage and question and excluded only from judge metrics; the run continues.
- [x] Progress is saved after each completed question/mode stage, with retrieval, answer and judge stages persisted separately; a rerun resumes only when the run-configuration fingerprint matches (eval-set content, manifest hashes and index identity, modes and settings, model IDs and prompt versions, configured prices, result schema version), otherwise it starts a new run and preserves earlier progress; `--fresh` discards saved progress.
- [x] Before a complete run starts, the eval prints the maximum number of provider calls, an estimated token total and duration, and warns when the estimate exceeds the daily budget.
- [x] Tests cover rubric and output validation, separate judge cost, invalid-judge handling, abstained answers not being judged, fingerprint invalidation and completed-stage reuse. `make test` passes offline.

## Answer

`make eval` now judges every non-abstained answer once (`src/incident_rag/judge.py`): one call returns integer correctness and faithfulness 0–2 per the spec rubric, validated strictly (non-JSON, missing, out-of-range, boolean or non-integer scores are `JudgeError`s). The judge sees the question, answer, expected source URLs and retrieved chunk text with URLs. `JUDGE_MODEL` (default `openai/gpt-oss-20b`) and `JUDGE_INPUT_PRICE_PER_M`/`JUDGE_OUTPUT_PRICE_PER_M` configure it; judge cost and tokens are reported separately under `results["judge"]`, labelled "approximate", with means over judged answers, the denominator and failed-judge count. A non-abstained answer to an unanswerable question gets correctness 0 and is still judged for faithfulness. Judge output never enters `results["metrics"]`. A failed or invalid judge call is recorded with stage `judge` and the run continues (status `incomplete`).

`src/incident_rag/eval_progress.py` saves retrieval, answer and judge stages per question to `data/eval-progress.json` (gitignored) under a run fingerprint (eval-set hash, manifest hashes, index identity, modes and settings, model IDs, prompt hashes, prices, result schema version). A matching rerun reuses completed stages and retries only failed or unrun ones; a changed fingerprint starts a new run and keeps earlier progress; `--fresh` discards it. This also closes ticket 04's gap: daily token usage per model and UTC day is persisted (kept across `--fresh`), so the budget counts earlier runs. Before the run, the eval prints the maximum provider calls, estimated tokens and duration, and warns when the estimate exceeds the remaining daily budget.

`results["models"]`, `prompt_versions`, `schema_version` and `resume` are new; existing fields are unchanged, so `eval_results.py` stays compatible. Verified by `tests/test_judge.py`, `tests/test_eval.py` and `make test`, offline.
