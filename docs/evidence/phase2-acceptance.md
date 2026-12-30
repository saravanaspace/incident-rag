# Phase 2 acceptance report

> Historical record: corpus counts and gate output below describe the original
> 26-document corpus. The 30-document cap was removed by
> [ADR 0006](../adr/0006-expand-corpus-to-all-list-candidates.md); run
> `make verify-corpus` for current counts.

Branch `phase2/hybrid-default-and-acceptance`, 2026-11-30. Spec: [spec.md](../../.scratch/incident-rag-phase2/spec.md).
`make test` after review remediation (pytest and strict mypy, offline, no credentials):
157 passed, mypy clean.

Corpus (from `make verify-corpus`): 6 documents with a recorded license, 20 with
unverified reuse terms; "Approved 26 of 20 required documents (at most 30); ingestion enabled."

**Not done:** a complete API-backed two-mode `make eval` (answer and judge passes
for both modes) was NOT finished: the free-tier daily token budget stopped it.
Answer-level and judge results exist only for the vector baseline. The default
mode was decided on retrieval-only results ([ADR 0003](../adr/0003-hybrid-default-retrieval-mode.md)).

## Smoke runs (real API, today)

- `make ask QUESTION="How did Cloudflare's leap second incident happen?"`: grounded answer, one numbered source, "Latency: 2.04 s (retrieval 0.64 s, generation 1.40 s) · Estimated cost: $0.000383" (hybrid default).
- `make ask QUESTION="What is the capital of France?"`: "Abstained: I couldn't find this in the corpus. …" with latency and cost.
- `make eval ARGS=--retrieval-only`: both modes, 35 questions, same eval set (sha256 `e0525d2e…`); hit rate 0.960 → 1.000 (vector → hybrid), MRR 0.933 → 0.953 in this run (0.933 in the committed record).
- `make ui` driven by headless Chromium (server stopped afterwards). Screenshots: [Ask tab with latency and cost](phase2-ask-tab.png), [Eval results with real retrieval-only results](phase2-eval-results-tab.png), [empty state](phase2-eval-empty-state.png).
- The Eval results screenshot shows retrieval-only rows only (no answer-level or judge rows), since that is the latest real record. The error state is covered by render tests, not a screenshot.

## Criteria

| ID | Result | Evidence |
| --- | --- | --- |
| AC-1 | Passed | `eval/eval_set.json`: 35 questions (15 factual, 10 cross-document, 10 unanswerable); validator tests in `tests/test_eval.py`; user reviewed it before the baseline. |
| AC-2 | Passed | Eval tests with hand-checked values; the baseline record has retrieval, abstention, latency, cost and approximate judge numbers; `--retrieval-only` ran above without generation. |
| AC-3 | Passed | `vector-baseline.json` landed in 327faa0 on `main`, before the hybrid implementation; the Phase 2 implementation and documentation are consolidated in a later commit. |
| AC-4 | Passed | `retrieve(question, mode)`; pipeline tests; hybrid ran on the existing index with no re-ingestion; mode is the only added setting. |
| AC-5 | **Partial** | Both modes compared on the same set with recorded results, but retrieval-only: `eval/baselines/comparison-retrieval-only.json` (hit rate 0.960 → 1.000, MRR 0.933 → 0.933 with about ±0.02 run-to-run variance, cross-document source coverage 0.717 → 0.833). The answer-level comparison is pending. The user decided at the gate to follow the retrieval-only results: hybrid is the default. |
| AC-6 | Passed | Pipeline and CLI tests; smoke runs and Ask screenshot show latency and estimated cost, including the abstention. |
| AC-7 | Passed | Abstention tests; smoke run printed the cautious wording; same text in the UI. |
| AC-8 | Passed | Eval results tab with both modes' metrics; empty state and results screenshots; error state by render tests. |
| AC-9 | **Partial** | Judge means (approximate, with denominators and separate cost) and failure handling are covered by mocked tests, and the vector baseline contains real judge results (23 of 23 non-abstained judged, 0 failed). No real two-mode judge run completed. |
| AC-10 | Passed | CLI, UI and eval use the shared pipeline; retrieval-only never calls generation (test); `make test` passes offline. |
| AC-11 | **Partial** | Pacing, 429 retry, budget stop, reuse, resume and fingerprint behaviour are covered by tests with a fake clock; the vector baseline run completed manually (resuming earlier progress). The manual complete two-mode run was not finished because of the daily budget. |

## Review remediation

- Hybrid refreshes cached keyword rankings when stored chunk IDs, text or metadata
  change, including same-count replacements and in-place updates.
- Resumed shared answers reuse one judgement after budget stops or judge failures;
  distinct saved answers retain separate judgements and accurate call planning.
- Keyword repeatability is tested through shared retrieval with real temporary
  Chroma indexes and mocked vector queries across Python hash seeds. The test
  fails if deterministic term ordering is removed; it asserts no BM25 internals.
- The terminal and UI share per-question row normalization and missing-mode values.
- The user approved squashing implementation and related documentation together,
  but declined a real API-backed eval. AC-5, AC-9 and AC-11 therefore remain partial
  and are tracked in [issue 11](../../.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md).
