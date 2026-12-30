# Incident RAG: Answer cache for repeated questions

**Status:** Spec drafted (2026-12-30); test seams confirmed by the user. Split into issues 01–03 (see the [issue map](./map.md)); none implemented yet.
**Triage:** ready-for-agent
**Source:** GitHub issue [#24 "add caching"](https://github.com/saravanaspace/incident-rag/issues/24). The issue has no body; the goal, from the user, is to cache in order to save cost and reduce latency.
**Scope:** A local cache of generation results for the shared pipeline, used by the CLI, the UI and answer-level evaluation. It does not change corpus eligibility, chunking, Retrieval modes, ranking, the evidence prompt, Abstention rules, Access control or Judge scoring.

## Problem Statement

Every answered question makes one paid, rate-limited generation call to the provider (Groq by default, [ADR 0002](../../docs/adr/0002-local-embeddings-and-groq-generation.md)). Generation dominates both the estimated cost and the latency the CLI and UI report. Retrieval is local and comparatively fast.

The same questions are asked repeatedly: during smoke tests, demos, Access-control checks, UI exploration and repeated evaluation runs. Each repeat pays again, waits again, and uses the free tier's daily token budget. A full `make eval` can already exceed one day's budget. Eval progress records avoid repeat work only within one evaluation run (resume and cross-mode reuse). A new run, a CLI question or a UI question always calls the provider again, even when the provider would receive exactly the same input.

## Solution

Add a local **answer cache**. Once permitted retrieval has finished and the exact generation request is known, the pipeline looks it up. If the same request has already succeeded, the stored provider response is reused: no provider call, no token usage, $0 incurred cost and near-zero generation latency. The result is visibly marked as cached.

The cache sits after retrieval, so every question still reads the Manifest, applies Access control, embeds the question and retrieves evidence. A cached answer is reused only when the question, permitted evidence, model, endpoint and system prompt are all identical. As a result, a cached answer can never cross Users with different permitted evidence, Retrieval modes with different evidence, corpus or Index changes, or prompt or model changes. Hybrid and vector retrieval that return identical evidence may share an entry, as evaluation already does across modes.

The cache is on by default, stays on the machine under the gitignored data directory, and can be turned off with an environment variable. A single command clears it. Answer evaluation reads and writes the cache by default; a `--no-cache` flag forces fresh generation. Judge scores are not cached.

## User Stories

1. As a CLI user, I want repeating an identical question to return almost immediately, so that I don't wait for the provider again.
2. As a CLI user, I want a repeated identical question to cost nothing, so that experimenting doesn't spend money or free-tier budget.
3. As a CLI user, I want the output to say when an answer came from the cache, so that I know the answer was not freshly generated.
4. As a CLI user, I want a cached answer to show $0 cost and its actual (near-zero) generation latency, so that reported metrics describe what this run did.
5. As a CLI user, I want the answer, citations and Abstention outcome of a cached result to match the original result, so that caching never changes what I see.
6. As a UI user, I want a repeated question to be answered from the cache, so that exploring the UI is fast and free.
7. As a UI user, I want the result metrics to show that an answer was cached, so that I can tell cached and fresh answers apart.
8. As a UI user, I want each question still answered independently, so that displayed history never becomes context or a cache key.
9. As a User, I want every question to go through Access control even when a cached answer exists, so that caching never bypasses permissions.
10. As a User, I want an answer cached for another User to be reused for me only if my permitted evidence is identical, so that I never see an answer built from evidence I may not see.
11. As a User with no permission or no User, I want the same denial or Abstention as today, so that caching does not change Access-control outcomes.
12. As a maintainer, I want changes to the corpus, Index, chunk text or citations to produce a cache miss, so that stale evidence is never reused.
13. As a maintainer, I want a different Retrieval mode to reuse an answer only when it retrieved identical evidence, so that mode comparisons stay truthful.
14. As a maintainer, I want changes to the generation model, endpoint or system prompt to produce a cache miss, so that a configuration change always gets fresh answers.
15. As a maintainer, I want model Abstentions that cost tokens to be cached too, so that repeated unanswerable questions are also free.
16. As a maintainer, I want provider failures, empty responses and malformed responses not cached, so that a transient error is retried next time.
17. As a maintainer, I want Abstentions without a provider call (no retrieved chunks, no User, denial) to behave as today, so that the cache only covers work that costs money.
18. As a maintainer, I want an environment switch that disables the cache, so that I can always force fresh generation.
19. As a maintainer, I want one command to clear the cache, so that I can reset it without knowing its file layout.
20. As a maintainer, I want an unreadable, corrupt or unwritable cache to fall back to normal generation with a safe warning, so that the cache can never break answering.
21. As a maintainer, I want a corrupt cache entry treated as a miss and replaced, so that one bad file doesn't stick.
22. As a maintainer, I want telemetry to show a skipped generation stage with reason `cache_hit`, so that traces prove no provider call was made.
23. As a maintainer, I want cache lookup and write to appear as traced stages without question, answer or User text, so that the cache's latency and failures are observable but private.
24. As a maintainer, I want a cache hit to record zero incurred cost and zero tokens, so that telemetry never double-counts spend.
25. As an evaluator, I want answer evaluation to reuse cached answers by default, so that repeated `make eval` runs fit the free-tier budget.
26. As an evaluator, I want cached answers not charged to the pacing budget, so that a mostly cached run doesn't wait or stop for budget it doesn't use.
27. As an evaluator, I want a `--no-cache` flag on evaluation, so that I can measure fresh model behaviour when I need it.
28. As an evaluator, I want evaluation results to record how many answers were cached, so that reported cost and latency are not mistaken for fresh-run figures.
29. As an evaluator, I want answer-level metrics unchanged in definition, so that cached and fresh runs remain comparable.
30. As an evaluator, I want the Judge to score every non-abstained answer as today, so that Judge behaviour is unaffected by caching.
31. As an evaluator, I want existing eval progress resume and cross-mode reuse to keep working, so that the cache complements them rather than replacing them.
32. As a maintainer, I want cache entries stored only on this machine and never committed, so that answer text and evidence do not enter version control.
33. As a maintainer, I want cache entries keyed by a hash rather than by question text, so that browsing the cache directory does not list questions.
34. As a maintainer, I want cache files created with owner-only permissions where supported, matching telemetry storage, so that other local users cannot read cached answers.
35. As a contributor, I want caching covered by offline tests with a fake provider that count actual provider calls, so that cost savings are proven without credentials.
36. As a contributor, I want existing tests to keep passing without a real cache directory, so that tests never read or write my real local data.

## Implementation Decisions

- **Glossary term.** Introduce **Answer cache**: the local store of successful generation responses, keyed by the exact generation request. Add it to the glossary when it is implemented. Speak of a "cache hit" and "cache miss"; a hit is never described as a provider call.
- **Placement.** The lookup happens inside the shared pipeline's answer function, after `retrieve` returns non-empty permitted chunks and before the generation stage. Retrieval, Access control, denial classification and the no-chunk Abstention path are unchanged and still run on every question. The CLI, UI and evaluation therefore get caching through the one shared seam, with no cache logic of their own.
- **What is cached.** Cache the provider's answer text and its reported usage (prompt, completion and total tokens) for one successful generation call, i.e. one that returns a non-empty choice. Response validation (citation parsing and Abstention detection) runs again on hit and on miss, so validation logic changes take effect immediately. Model Abstentions (`INSUFFICIENT_EVIDENCE` or no citations) are cached because they cost tokens. Do not cache exceptions, empty or missing choices, or blank content.
- **Cache key.** A SHA-256 over a canonical, versioned JSON record of everything that determines the provider request: a cache format version, generation base URL, generation model, the system prompt and the full user message (question plus formatted evidence, which includes chunk text, citation numbers, titles, companies and source URLs). The key is computed from the exact messages that would be sent, so any input change misses. The key does not include the User, the Retrieval mode, retrieval scores or the API key. The User and the mode affect the key only through the evidence they produce. The API key is never written to the cache.
- **Question normalisation.** None beyond what the pipeline already does: the question is part of the key exactly as it would be sent. Semantic or near-duplicate matching is out of scope.
- **Result contract.** Add a `cached` boolean to the answer result, defaulting to false. On a hit: `cost_usd` is `0.0` (incurred cost; an unknown cost stays `None` only on a fresh call), `total_tokens` is `0`, generation latency is the measured lookup time, and citations, retrieved chunks, answer and `abstained` match a fresh evaluation of the stored response against the current chunks. The no-provider-call Abstention paths keep `cached` false.
- **Metrics display.** The shared metrics formatter appends a cached marker when `cached` is true, e.g. `· Cached (no provider call)`, so the CLI and UI show it without separate logic. The UI must not use display history as a cache key or input.
- **Storage.** One small JSON file per entry under a new gitignored directory inside the existing data directory (for example `data/answer-cache/`). The directory is defined alongside the existing shared paths and is separate from the source-text cache. Write each entry to a temporary file, then rename it, so concurrent UI sessions or processes never see a partial entry. Create files with owner-only permissions where the platform supports it, matching telemetry storage. Each entry stores the format version, the model, the creation time (UTC), the answer text and the usage. It does not store the question, User or API key in a separate field; the evidence and question exist only inside the hashed key.
- **Bounds and expiry.** No TTL or size limit in this version. Entries are content-addressed, so a corpus, prompt or model change cannot make them stale. Growth is bounded by the number of distinct requests, and the clear command resets it. Provider-side model drift under an unchanged model ID is accepted; use the off switch or clear the cache.
- **Configuration.** `ANSWER_CACHE` set to `off` (case-insensitive; also `0`/`false`) disables both reads and writes; any other value or unset means on. Read the setting per question, like other pipeline settings. Document it in the README configuration section.
- **Clearing.** Add a `make clear-cache` target that deletes only the answer cache directory. It must not touch the source-text cache, the Index, telemetry or eval progress.
- **Failure handling.** Any cache read error, unreadable directory, corrupt JSON, unknown format version or write failure is a miss or a skipped write. Generation proceeds normally. The error emits one sanitized warning through the existing telemetry recorder, with no path contents, question, answer or exception payload, and must never change the answer outcome or the exit code. A corrupt entry is overwritten by the next successful generation.
- **Telemetry.** Add `pipeline.cache_lookup` and `pipeline.cache_write` operations under the answer root. On a hit, record `pipeline.generation` as skipped with the existing `cache_hit` reason, then run `pipeline.response_validation` normally. When the cache is disabled, record lookup and write as skipped with reason `not_applicable`. Root attributes on a hit are `answer_cost_usd: 0.0` and `answer_tokens: 0`, plus a boolean `answer_cached`. Add the new operation names and attribute to the telemetry allowlist; never record keys, question text, answer text or User names.
- **Evaluation.** Answer evaluation calls the shared pipeline, so it reads and writes the cache by default. Add a `--no-cache` flag to the eval command that disables the cache for that run only, equivalent to `ANSWER_CACHE=off`. Cached answers add no tokens to the pacing budget and never trigger pacing waits or budget stops. Persisted answer records and eval results record the `cached` flag per answer and a per-mode count of cached answers. Eval progress resume and cross-mode reuse keep their current precedence: within-run reuse is checked first, and the answer cache applies only when the pipeline is called. Record whether the cache was enabled in the persisted eval results, so that a `--no-cache` run can be told apart. Do not add it to the progress run fingerprint, which stays unchanged.
- **Judge.** Unchanged. Every non-abstained answer is judged as today, including cached answers; Judge responses are not cached.
- **Retrieval-only evaluation.** Unaffected; it makes no generation calls.
- **ADRs.** Nothing here contradicts an existing ADR. Access control ([ADR 0004](../../docs/adr/0004-generic-access-denial.md)) is preserved because the cache sits after retrieval and keys on permitted evidence. If implementation needs to relax a constraint in this spec (for example, cache before retrieval), record it as an ADR and update this spec in the same commit.

## Testing Decisions

- **What makes a good test.** Test observable behaviour through public entry points: returned results, the number of actual fake-provider calls, files in a temporary cache directory, captured telemetry JSONL and eval result records. Do not assert on private helper calls, hash algorithms or file names beyond "the cache directory is used and is the only one touched".
- **Seam 1 (primary): the shared pipeline's answer function**, with the existing fake generation client and fake retrieval fixtures. Point the cache directory at a temporary path through an autouse fixture, alongside the existing telemetry isolation, so that no test reads or writes real data. Cover:
  - same question twice gives one provider call; the second result is `cached`, at $0 with 0 tokens, with identical answer, citations and Abstention;
  - a model Abstention is cached; a provider exception, empty choices or blank content is not cached and is retried;
  - a different question, evidence, citation metadata, model, endpoint or system prompt is a miss;
  - two Users with different permitted evidence never share an entry; no-User Abstention and generic denial make no lookup and no provider call;
  - vector and hybrid share an entry only when their evidence is identical;
  - `ANSWER_CACHE=off` makes no reads or writes and calls the provider every time;
  - a corrupt or unreadable entry or directory and a write failure fall back to generation with one sanitized warning;
  - telemetry shows a `cache_hit` generation skip, lookup and write stages, `answer_cached`, and no question, answer, User or key text (reuse the sentinel approach from the existing privacy tests).
- **Seam 2: the answer evaluation entry point** with fake answer and Judge functions. Cover: a second run reuses cached answers without charging the pacing budget, while the Judge still runs on every non-abstained answer; `--no-cache` forces fresh provider calls; the cached count and per-answer flag are persisted; resume and cross-mode reuse are unchanged.
- **CLI/UI display** through the existing CLI/UI tests: the cached marker appears in formatted metrics for a cached result and not for a fresh one.
- **Clear command:** a project-level test that the clear target removes only the answer cache directory.
- **Prior art:** pipeline tests that count fake-client calls and check telemetry without payloads; Access-control tests for permitted, restricted and no-User cases in both Retrieval modes; eval tests for resume, cross-mode reuse that is not charged again, and budget pacing; telemetry storage tests for owner-only permissions and injected write failures.
- **Manual evidence:** with a live key, ask the same question twice with `make ask`. The second answer must show the cached marker, $0 and a much lower latency, and `make trace ID=<id>` must show the `cache_hit` skip. Then repeat the Access-control smoke check as alice, bob and no User to confirm that outcomes are unchanged. Record whether the provider was live or mocked.

### Clarifications (user, 2026-12-30)

- A cache hit reports $0 incurred cost; it does not report a "saved" amount.
- The cache is on by default.
- Telemetry stays in issue 02. Until issue 02 lands, a cache hit's trace will simply lack a generation stage, with no skip reason. This is accepted as a temporary gap.
- Regression reruns ("LLM answers vary") and live smoke tests run with `ANSWER_CACHE=off`, so that they observe fresh generation. The verification guide documents this.
- On a hit, retrieval still runs. A one-shot `make ask` therefore keeps its embedding-model and Index cold-start time, so the main gains are cost and warm-UI latency. This is accepted.

## Out of Scope

- Semantic, embedding-similarity or normalised-question caching.
- Caching before retrieval or bypassing Access control, Manifest reads, embedding or retrieval.
- Caching Judge responses.
- Caching question embeddings or retrieval results across processes. The in-process embedder and BM25 caches remain as they are.
- TTL, size limits, eviction policy or a shared/remote cache (Redis, provider-side prompt caching).
- Changing eval progress records, their run fingerprint, or resume semantics.
- Changing models, prompts, chunking, top-k or Retrieval-mode defaults.
- A UI control for toggling or clearing the cache.

## Further Notes

- The issue asked to "increase latency"; this spec treats the goal as reducing latency (faster repeat answers) together with saving cost.
- The answer cache is a new local content store containing answer text. It is held to the same rules as the source-text cache and the Index: local only, gitignored, never committed, and removable with one command.
- Expected benefit: on a hit, the generation call and its cost are eliminated. Retrieval latency is unchanged, so the end-to-end latency of a hit is about the retrieval time. Quote any measured speedup from a real run, not from this spec.
