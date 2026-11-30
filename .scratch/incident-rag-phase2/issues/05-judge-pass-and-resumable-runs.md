# 05: Add the approximate judge pass and resumable runs

**What to build:** The complete `make eval` adds an LLM-as-judge pass that gives each non-abstained answer approximate correctness and faithfulness scores, and a run that is interrupted, rate-limited or budget-stopped resumes without repeating completed provider calls. Bundle A.

**Blocked by:** 04: Run the answer-level eval without overloading the provider

**Status:** ready-for-agent

- [ ] Each non-abstained answer is judged once, for correctness and faithfulness together, from the question, answer, expected source URLs, and retrieved chunk text with source URLs (not full documents); both are validated integer scores 0–2 per the spec rubric.
- [ ] Scores are reported as means over successfully judged, non-abstained answers with the denominator and failed-judge count, labelled "approximate"; a non-abstained answer to an unanswerable question gets correctness 0 and is still judged for faithfulness.
- [ ] The judge model is set by its own environment variable (default `openai/gpt-oss-20b`), judge prices are configurable, and judge cost is recorded separately from answer cost. Judge output never feeds retrieval metrics.
- [ ] A failed provider call or invalid judge response is recorded by stage and question and excluded only from judge metrics; the run continues.
- [ ] Progress is saved after each completed question/mode stage, with retrieval, answer and judge stages persisted separately; a rerun resumes only when the run-configuration fingerprint matches (eval-set content, manifest hashes and index identity, modes and settings, model IDs and prompt versions, configured prices, result schema version), otherwise it starts a new run and preserves earlier progress; `--fresh` discards saved progress.
- [ ] Before a complete run starts, the eval prints the maximum number of provider calls, an estimated token total and duration, and warns when the estimate exceeds the daily budget.
- [ ] Tests cover rubric and output validation, separate judge cost, invalid-judge handling, abstained answers not being judged, fingerprint invalidation and completed-stage reuse. `make test` passes offline.
