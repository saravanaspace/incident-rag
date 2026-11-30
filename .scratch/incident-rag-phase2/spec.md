# Incident RAG Phase 2: Evaluation, then one improvement

**Status:** Approved (2026-11-30)
**Triage:** ready-for-agent
**Scope:** Phase 2 only. Builds on the approved [Phase 1 spec](../incident-rag-phase1/spec.md); where this spec is silent, Phase 1 rules still apply.

## Problem Statement

I can ask the Incident RAG app questions, but I have no way to tell whether its retrieval is any good, or whether a change makes it better or worse. When I look at an answer I cannot tell how long it took or what it cost. When the app has nothing to say, the abstention wording ("supporting evidence in the retrieved documents") sounds more certain than it should. And there is nowhere in the UI to see how the system performs overall.

## Solution

Add a small, human-reviewable **eval set** of about 35 questions with known source postmortems, and a `make eval` command that scores the **Retrieval** step with **hit rate** and **MRR**. Record a **baseline** with the current vector-only retrieval. Then add exactly one improvement, **hybrid search** (BM25 + vector), and compare it with the baseline on the same eval set. Each answer in the CLI and UI shows its latency and estimated cost. When evidence is insufficient, the app says "I couldn't find this in the corpus" in cautious wording. The UI gains an "Eval results" tab that shows the latest eval output.

## User Stories

1. As a developer, I want a reviewable eval set of about 35 questions, so that I can judge retrieval quality against known evidence instead of by eye.
2. As a developer, I want each eval question to list its expected source postmortems, so that retrieval can be scored automatically.
3. As a developer, I want the eval set to contain factual, cross-document and unanswerable questions, so that the measurements cover the behaviours I care about.
4. As a reviewer, I want the eval set in a plain committed file with a stable ID per question, so that I can review additions in a diff and refer to a question by ID.
5. As a developer, I want the eval set validated on load (unique IDs, known categories, expected sources that exist in the manifest, no expected sources on unanswerable questions), so that a typo cannot silently corrupt the metrics.
6. As a developer, I want the eval set to grow incrementally toward about 35 questions, so that I can start measuring before it is complete.
7. As a developer, I want `make eval` to compute retrieval hit rate over answerable questions, so that I know how often the right postmortem is retrieved.
8. As a developer, I want `make eval` to compute MRR over answerable questions, so that I know how highly the right postmortem ranks.
9. As a developer, I want a cross-document question counted as a hit when at least one expected source is retrieved, and its coverage of all expected sources reported separately, so that I can see how well multi-source questions are served.
10. As a developer, I want metrics broken down by question category, so that I can see where retrieval is weak.
11. As a developer, I want per-question results (rank of the first expected source, hit or miss, and the retrieved sources), so that I can debug individual failures.
12. As a developer, I want the baseline recorded before hybrid search exists, so that the before/after comparison is honest.
13. As a developer, I want the baseline results kept in a committed record, so that the comparison survives a rerun and can be reviewed later.
14. As a developer, I want `make eval` to run baseline and hybrid retrieval over the same eval set and print them side by side, so that I can compare them directly.
15. As a developer, I want a `--retrieval-only` option that runs just the retrieval metrics without any generation API key, so that I can get a free, fast, repeatable check.
16. As a developer, I want a plain `make eval` to run the complete eval (retrieval, answer-level and judge) for both modes, so that one command gives me every measurement.
17. As a developer, I want the answer-level eval to report the abstention rate on unanswerable questions and the false-abstention rate on answerable ones, so that I can see whether the app abstains when it should.
18. As a developer, I want an LLM-as-judge pass for correctness and faithfulness included in `make eval`, so that I get a rough quality signal alongside the retrieval metrics.
19. As a developer, I want judge results labelled "approximate" and their cost reported separately from the answer cost, so that I do not mistake them for ground truth or hide their expense.
20. As a developer, I want hybrid search (BM25 + vector) as the single retrieval improvement, so that keyword-heavy questions (error codes, product names) are served better.
21. As a developer, I want hybrid retrieval to need no re-ingestion or new persistent store, so that adopting it is cheap.
22. As a developer, I want the retrieval mode (vector or hybrid) selectable per call, so that baseline and hybrid can be compared without duplicating the pipeline.
23. As a developer, I want the CLI, UI and eval to use the same pipeline function and the same retrieval mode setting, so that the eval measures what users actually get.
24. As a developer, I want the project's default retrieval mode decided from the eval results, so that hybrid becomes the default only if it measurably helps.
25. As a user, I want to see how long each answer took, so that I can judge responsiveness.
26. As a user, I want to see an estimated cost per answer, so that I understand what asking costs.
27. As a user, I want the estimate clearly labelled as an estimate and shown as "unavailable" when pricing or token usage is missing, so that I am never shown a false number.
28. As a developer, I want prices read from environment variables with documented defaults for the default model, so that changing models does not require code changes.
29. As a user, I want a cautious "I couldn't find this in the corpus" message when evidence is insufficient, so that I am not told the incident does not exist or given a guess.
30. As a user, I want that message to avoid claiming the information does not exist anywhere, so that I understand the limit is the corpus.
31. As a user, I want latency and cost shown for abstentions too, so that every response is accounted for.
32. As a user, I want an "Eval results" tab in the UI, so that I can see how the system performs without leaving the app.
33. As a user, I want the tab to show baseline and hybrid metrics side by side with the question counts, so that I can see the improvement and how much evidence backs it.
34. As a user, I want the tab to show per-question results and mark failures, so that I can see exactly where retrieval misses.
35. As a user, I want a clear empty state telling me to run `make eval` when no results exist, so that the tab never looks broken.
36. As a user, I want the tab to show when the results were produced and which retrieval modes and models they cover, so that I can tell whether they are stale.
37. As a user, I want judge-based numbers in the tab to carry the "approximate" label, so that they are not mistaken for exact metrics.
38. As a developer, I want the "Ask" tab to keep today's behaviour (independent questions, display-only history, retrieved chunks panel with scores), so that Phase 1 guarantees still hold.
39. As a developer, I want the eval output written to a local results file that the UI reads, so that no separate application database is needed.
40. As a developer, I want `make test` to stay offline and free of credentials, with all provider calls mocked, so that the Phase 1 testing guarantee still holds.
41. As a developer, I want the retrieved-chunk scores in hybrid mode explained in the docs, so that I do not compare a fused rank score with a cosine similarity.
42. As a developer, I want an unreadable or malformed results file to produce a clear message instead of a crash, so that a bad file never takes down the UI.

## Implementation Decisions

- **Eval set.** A committed JSON file of questions. Each question has a stable ID, the question text, a category (`factual`, `cross-document` or `unanswerable`), and the canonical source URLs of its expected postmortems from the manifest. Unanswerable questions have no expected sources. Questions are written by reading the cached corpus and are reviewed by the user before the baseline is recorded. Target about 35 questions, roughly 15 factual, 10 cross-document and 10 unanswerable; it may start smaller and grow.
- **Eval module.** A new small module owns loading and validating the eval set, running it, computing metrics and reading/writing results. `make eval` (already in the Makefile) is a thin wrapper. It calls the shared pipeline's retrieval and answer functions and contains no retrieval or generation logic of its own.
- **Metrics.** Computed over answerable questions only, with the document as the unit and `TOP_K` as the cut-off. *Hit* means at least one expected source appears among the retrieved chunks. *Reciprocal rank* is 1 over the 1-based position of the first retrieved chunk from an expected source (0 on a miss). MRR is the mean. For cross-document questions, also report *source coverage*: the share of expected sources retrieved. All metrics are reported overall and per category, alongside the question counts.
- **Unanswerable questions** are excluded from retrieval metrics (there is nothing to retrieve). They are measured only by the answer-level eval, as the abstention rate.
- **Complete eval by default.** `make eval` runs everything for both retrieval modes over the whole eval set: retrieval metrics, the answer-level eval (generation, to measure abstention on unanswerable questions, false abstention on answerable ones, latency and cost) and the judge pass. It therefore needs the generation credentials. A `--retrieval-only` option skips generation and judging for a free, key-free run of the retrieval metrics only.
- **Judge.** Part of the complete eval (Phase 2 scope, decided with the user). Judges each non-abstained answer for correctness (against the question and the expected sources) and faithfulness (against the retrieved chunks), using a judge model set by its own environment variable, defaulting to `openai/gpt-oss-20b` on the same provider (decided with the user: a smaller judge model is sufficient). A separate default model gives the judge its own free-tier daily allowance (limits are per model) and avoids the generator grading its own answers. The judge's prices are configured like the generation prices. Results are labelled "approximate" wherever shown, and the judge's token cost is recorded separately from answer cost. Judge output never feeds retrieval metrics or the choice of default mode.
- **Provider errors during eval.** One failed provider call must not abort the run: it is recorded against that question and the run continues. Failed questions are excluded from the affected metric and counted and shown in the results, so a partial run is never presented as complete.
- **Rate-limit friendliness.** The Groq subscription has rate limits, so the eval must not overload it:
  - Groq's documented free-tier limits for `openai/gpt-oss-120b` (the default generation model) are 30 requests/minute, 1K requests/day, **8K tokens/minute** and **200K tokens/day**, applied per model; `openai/gpt-oss-20b` has the same limits as its own separate allowance. Each answer call carries five retrieved chunks, so one call is roughly 2–3K tokens: the 8K tokens/minute limit allows only about 2–3 calls a minute, and 200K tokens/day allows only about 70–100 calls a day. Token limits, not request limits, are the binding constraint. The user's actual limits are shown on the Groq console limits page and take precedence; the defaults below are conservative and configurable.
  - Provider calls run strictly one at a time (no parallelism) and are paced by a sliding one-minute window on both requests and tokens, using the token usage the provider reports for earlier calls and a rough size estimate (characters ÷ 4) for the next call. Defaults: 20 requests/minute and 6K tokens/minute, set by environment variables, so a call waits when it would exceed the window.
  - A daily token budget per model (default 150K, environment variable) stops the run cleanly when reached: progress is saved, the results so far are written and marked incomplete, and the message says to rerun later (the daily allowance resets). A full run may therefore span more than one day on the free tier; this is expected, not a failure.
  - Rate-limit (HTTP 429) and transient server errors are retried a small bounded number of times with backoff, honouring the provider's `Retry-After` hint. This is done through the generation client's built-in retry setting, so the UI and CLI benefit too (this closes the 429-retry item deferred in Phase 1). If retries are exhausted, the call counts as failed per the rule above.
  - Calls are minimised: within one run, if baseline and hybrid retrieve the same chunks in the same order for a question, the generated answer and its judgement are reused instead of repeated; abstained answers are not judged for correctness; each judged answer costs a single judge call (correctness and faithfulness together); and retrieval-only metrics never call the provider.
  - A run saves progress after each question, and a rerun resumes from the saved progress, skipping questions already completed in that run configuration (same eval set, modes and models), so a rate-limited run can be finished later without redoing work. A `--fresh` option discards saved progress.
  - Before a complete run starts, the eval prints the maximum number of provider calls and an estimated token total and duration, and warns when the estimate exceeds the daily budget, so the user can see the load up front.
- **Retrieval mode.** The pipeline gains one explicit retrieval mode argument with two values, `vector` (today's behaviour) and `hybrid`. This is the only swappable config added. Chunking, chunk size, overlap, top-k, the embedding model and the generation model are unchanged. The default mode is chosen at the approval gate from the measured results: hybrid becomes the default only if it improves hit rate or MRR on the same eval set without making either worse.
- **Hybrid search.** Runs BM25 over the text of the chunks already stored in the index, and the existing vector query, each to a larger candidate pool than `TOP_K`. The two rankings are merged with reciprocal rank fusion and the top `TOP_K` are returned. The BM25 structure is built in memory from the stored chunks and reused for the life of the process; no new persistent store and no re-ingestion is needed. A chunk's score in hybrid mode is its fused rank score, not a cosine similarity, and the UI and docs say so. Citation numbering stays by first retrieval, shared by the prompt, CLI and UI. Tokenisation is simple lowercase word splitting. The choice between a small BM25 library and an in-house implementation is left to implementation; either must stay within the project's small-module constraint.
- **Latency.** The pipeline result gains total latency in seconds for the call, with retrieval time reported separately from generation time.
- **Cost.** The pipeline result gains an estimated cost in USD computed from the token usage the provider returns for the answer call and per-million-token input and output prices read from environment variables, with documented defaults for the default generation model (to be verified against the provider's current price list at implementation time). Embeddings are local, so they add no cost. If usage or prices are unavailable, cost is "unavailable", never zero. Abstentions that skipped generation have zero generation cost.
- **Cautious abstention.** The user-facing abstention message changes to "I couldn't find this in the corpus", worded so it says the retrieved postmortems do not support an answer, not that the topic does not exist. It replaces the current abstention message in the pipeline, and so appears in the CLI and UI. The abstention rule itself (token or no cited source) is unchanged.
- **CLI.** Prints latency and estimated cost after the answer and after abstentions. A new option selects the retrieval mode.
- **UI.** The single page gains two tabs, "Ask" and "Eval results". "Ask" keeps today's behaviour and adds latency and cost to each answer. "Eval results" renders the latest results file through a loader in the eval module: a baseline vs hybrid metrics table with question counts, per-category breakdown, per-question results with misses marked, run timestamp, models and modes, and the "approximate" label on judge numbers. It shows an empty-state message when no file exists and a clear error when the file is malformed. Streamlit default styling.
- **Results files.** `make eval` overwrites a local "latest" results file (gitignored, under the existing local data directory). Separately, the baseline run is saved as a committed record so the before/after comparison is reproducible, and the final comparison is recorded the same way. Results records include the eval set size, the retrieval modes, models, timestamp, and the metrics and per-question data.
- **Documentation.** Update the README command table and configuration table (price variables, retrieval mode), explain the hybrid score, and record the baseline and the comparison. The glossary gains: *Eval set*, *Hit rate*, *MRR*, *Retrieval mode*, *Baseline*, *Hybrid search*. If hybrid becomes the default, record that decision in a new ADR.
- **Dependencies.** At most one small new runtime dependency (a BM25 library) if the implementation chooses one. Pacing and resume are implemented without new dependencies.

## Testing Decisions

- **What makes a good test here:** assert on observable behaviour through the two agreed seams (the eval run and its results, and the shared answer function), not on BM25 or fusion internals. Providers stay mocked; Chroma is real in a temporary directory.
- **Seam 1 (primary): the eval run.** Given a small synthetic eval set and a small indexed corpus with a deterministic fake embedder and a mocked generation client, the run returns and writes results. Tests cover: hit rate and MRR computed correctly on hand-checked cases; cross-document coverage; per-category breakdown; unanswerable questions excluded from retrieval metrics but counted in abstention rate; false-abstention rate; the eval set validator rejecting bad input; judge results labelled approximate with separate cost; and baseline vs hybrid run on the same set, where the synthetic corpus includes an exact-keyword question the fake vector ranking misses and hybrid finds, so hybrid scores strictly higher.
- **Seam 2 (existing): the shared answer function.** Tests cover: the retrieval mode argument; hybrid results having fused scores and consistent citation numbering; latency fields present; cost computed from mocked token usage and configured prices; cost "unavailable" when usage or prices are missing; the new cautious abstention message; and abstention with zero generation cost.
- **Thin layers.** CLI tests check the printed latency/cost line and the mode option. The UI is checked by a manual walkthrough with a screenshot (Ask tab with latency/cost; Eval results tab with real results; empty state), as in Phase 1. If Streamlit's test harness is already used in the repo for the page, add a basic render test for the empty and populated "Eval results" states.
- **Prior art:** `test_pipeline.py` (provider/vector-store boundary patching and mocked completions), `test_ingest.py` (real Chroma with mocked embeddings), `test_cli_ui.py` (CLI output and UI wrapper), and `test_project.py` (repo-consistency checks). Update existing Phase 1 tests that assert on the old abstention message.
- **Real provider calls** (the complete `make eval`) are a manual smoke test with user-configured credentials; automated tests mock the provider.

### Acceptance criteria and verification

| ID | Acceptance criterion | Verification |
| --- | --- | --- |
| AC-1 | The eval set is a committed, validated file of factual, cross-document and unanswerable questions (growing toward about 35), each with expected source documents that exist in the manifest. | Validator tests; user review of the file. |
| AC-2 | `make eval` reports retrieval hit rate and MRR (overall and per category) for answerable questions, plus abstention rates, latency, cost and approximate judge scores; `--retrieval-only` reports the retrieval metrics without a generation key. | Eval-run tests with hand-checked values; run `make eval` and `make eval` with `--retrieval-only`. |
| AC-3 | The vector-only baseline is recorded and committed before hybrid search is added. | Baseline record exists in an earlier commit than the hybrid change. |
| AC-4 | Hybrid search (BM25 + vector) is available through the shared pipeline's retrieval mode, needs no re-ingestion, and is the only added swappable config. | Pipeline tests; code review. |
| AC-5 | Baseline and hybrid are compared on the same eval set, with results recorded; the default mode follows the measured results. | Comparison test on synthetic data; recorded real results; user decision at the approval gate. |
| AC-6 | Each answer (including abstentions) shows latency and an estimated cost, labelled as an estimate and "unavailable" when it cannot be computed. | Pipeline and CLI tests; UI walkthrough. |
| AC-7 | When evidence is insufficient, the app says "I couldn't find this in the corpus" in cautious wording, in both CLI and UI. | Updated abstention tests; UI walkthrough. |
| AC-8 | The UI has an "Eval results" tab showing the latest eval output with baseline vs hybrid metrics, an empty state, and an error state. | Manual walkthrough with screenshot; render tests if the harness is available. |
| AC-9 | `make eval` includes judge correctness and faithfulness, labelled approximate, with judge cost reported separately; a failed provider call is recorded and does not abort the run. | Eval-run tests with a mocked judge and a mocked provider failure. |
| AC-11 | The eval does not overload the provider: calls are sequential and paced by requests and tokens per minute, 429s are retried with bounded backoff, a daily token budget stops the run cleanly with saved progress, identical baseline/hybrid retrievals reuse one answer and judgement, the expected load is printed up front, and an interrupted, budget-stopped or rate-limited run resumes without repeating completed questions. | Eval-run tests with a mocked client and a fake clock: call count, request and token pacing, budget stop, reuse, retry exhaustion and resume. Manual full run. |
| AC-10 | CLI, UI and eval share one pipeline function; `make test` (pytest and strict mypy) passes offline with no credentials. | `make test`; code review of call paths. |

## Out of Scope

- Changing chunk size, overlap, top-k, the embedding model or the generation model (chunking stays fixed; only hybrid search is evaluated as an improvement).
- A reranker, query rewriting, or any second retrieval improvement.
- A general provider or config abstraction beyond the retrieval mode needed for the comparison.
- Calibrated confidence thresholds for abstention.
- Incremental indexing, PII handling, access controls and audit logging (Phase 3).
- The final README write-up, architecture diagram and GIF (Phase 4).
- Publishing the corpus, the index or eval output derived from source text.
- Treating LLM-as-judge numbers as exact; judge scores never decide the default retrieval mode.
- Persisting eval history beyond the latest results and the committed baseline and comparison records.

## Further Notes

- Per `prompt.md` and `AGENTS.md`: after this spec is approved, implement only against it; after implementation, report each acceptance criterion as passed or not passed, show results and a UI screenshot, and wait for approval before Phase 3. Land spec edits in the same commit as the code they govern.
- The eval set is only as good as its reviewed expected sources. Draft it from the cached corpus and have the user review it before the baseline run. Quote corpus counts from `make verify-corpus`, not from docs.
- A complete run is roughly 35 questions × 2 modes × (answer + judge) ≈ 140 provider calls in the worst case, before reuse of identical retrievals and skipped judgements. At about 2–3K tokens per call that is 300K+ tokens: more than one day's free-tier allowance for one model, and over an hour at the 8K tokens/minute limit. The pacing, daily budget, separate judge model, reuse and resume rules exist for this reason; expect a full run to take a long time and possibly two days. Defaults are conservative; the user can raise them if their plan allows. Free-tier limits come from Groq's rate-limit documentation and may change; verify them on the console limits page.
- The corpus is small (about 26 postmortems), so hit rate may already be high for vector-only retrieval. If hybrid shows no measurable gain, record that honestly and keep vector as the default; "no improvement" is a valid outcome.
- Cost estimates depend on user-supplied or documented prices and on provider-reported token usage. They are estimates, not billing.
- Suggested implementation order: (1) eval set and validator; (2) eval module and `make eval` for vector retrieval; (3) latency, cost and the cautious abstention message; (4) record and commit the baseline; (5) hybrid retrieval and comparison; (6) UI tabs; (7) answer-level and judge passes in `make eval`; (8) docs and glossary.
