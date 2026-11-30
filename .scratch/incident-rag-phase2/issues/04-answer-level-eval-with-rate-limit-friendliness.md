# 04: Run the answer-level eval without overloading the provider

**What to build:** A plain `make eval` also runs every question through the shared answer function and reports abstention behaviour, latency and cost, while staying within the generation provider's rate limits (token limits are the binding constraint on the free tier). A failed provider call is recorded and the run continues. Bundle A.

**Blocked by:** 01: Show latency, estimated cost and a cautious abstention on every answer; 03: Score vector retrieval with hit rate and MRR (retrieval-only eval)

**Status:** resolved

- [x] The answer-level pass reports the abstention rate on unanswerable questions, the false-abstention rate on answerable ones, and answer latency and cost; the eval calls the shared answer function.
- [x] Provider calls run strictly one at a time, paced by a sliding one-minute window on requests and tokens (defaults 20 requests/minute and 6K tokens/minute, set by environment variables), using reported token usage for earlier calls and a characters ÷ 4 estimate for the next.
- [x] A per-model daily token budget (default 150K, environment variable) stops the run cleanly when reached: progress and results so far are written and marked incomplete, and the message says to rerun later.
- [x] 429 and transient server errors are retried a small bounded number of times with backoff honouring `Retry-After`, through the generation client's built-in retry setting, so the CLI and UI benefit too (closes the 429-retry item deferred in Phase 1).
- [x] One failed provider call does not abort the run: its stage and question are recorded, it is excluded only from metrics that need that answer, retrieval metrics are retained, and failures are counted and displayed so a partial run is never shown as complete.
- [x] Tests use a mocked client and a fake clock to cover call count, request and token pacing, budget stop, retry exhaustion, abstention and false-abstention rates, and failure handling. `make test` passes offline with no credentials.

## Answer

`make eval` now runs the retrieval scoring and then every question through `pipeline.answer_question`, reporting the abstention rate (unanswerable), false-abstention rate (answerable), latency, cost and tokens (`run_answer_eval`, `format_answer_report` in `src/incident_rag/eval.py`). Calls are strictly sequential and paced by `incident_rag.pacing.Pacer`: a sliding one-minute window on requests and tokens (reported usage for earlier calls, characters ÷ 4 for the next; `EVAL_REQUESTS_PER_MINUTE` 20, `EVAL_TOKENS_PER_MINUTE` 6000). `EVAL_DAILY_TOKEN_BUDGET` (150K) stops the run cleanly: results so far are written, `status` is `incomplete`, and the message says to rerun later. The budget is counted per run; persisting it across runs is left to ticket 05's resume work. The generation client now takes `max_retries` (`OPENAI_MAX_RETRIES`, default 4), so 429s and transient errors are retried with `Retry-After` for the CLI, UI and eval. A failed call is recorded with its stage and question, excluded only from answer metrics, counted and shown, and marks the run incomplete (exit code 2); retrieval metrics are kept.

`data/eval-latest.json` only gains fields (`answers`, `kind: "answer-level"` for full runs, `status` may be `incomplete`). Verified by `tests/test_pacing.py`, `tests/test_eval.py` and `tests/test_pipeline.py` with fakes and a fake clock, and `make test`, offline.
