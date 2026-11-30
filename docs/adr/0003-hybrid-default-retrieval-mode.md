# 0003: Make hybrid the default retrieval mode, decided on retrieval-only results

Status: accepted (2026-11-30)

## Context

Phase 2 added `hybrid` retrieval (BM25 + vector, reciprocal rank fusion) next to
`vector`. The spec says hybrid becomes the default only if it improves hit rate
or MRR on the same eval set without making either worse. The free-tier daily
token budget stopped the complete two-mode answer-level and judge run, so only
the retrieval-only comparison is complete. The user chose to decide on it
("retrieval-only-decision").

## Decision

`DEFAULT_RETRIEVAL_MODE` is `hybrid`. The CLI and the UI selector follow it;
`RETRIEVAL_MODE=vector` (or `--retrieval-mode vector`) still selects vector.
`make eval` still runs both modes by default. No earlier ADR conflicts:
ADR 0001 (license) and ADR 0002 (local embeddings, Groq generation) do not
concern retrieval modes, and hybrid adds no store, dependency or re-ingestion.

## Evidence

`eval/baselines/comparison-retrieval-only.json` (complete, 35 questions, eval set
sha256 `e0525d2e…`, same as `eval/baselines/vector-baseline.json`; 25 answerable):

| Metric | vector | hybrid |
| --- | --- | --- |
| hit rate | 0.960 | 1.000 |
| MRR | 0.933 | 0.933 (0.953 in an earlier run) |
| cross-document hit rate | 0.90 | 1.00 |
| cross-document MRR | 0.833 | 0.833 (0.883 earlier) |
| cross-document source coverage | 0.717 | 0.833 |
| factual hit rate / MRR | 1.0 / 1.0 | 1.0 / 1.0 |

The only vector miss is x10, which hybrid finds at rank 1–2. Per question,
hybrid ranks x05 at 2 vs 3 (better) and x07 at 3 vs 1 (worse).

## Consequences and limits

- **Retrieval-only basis.** Answer quality, abstention behaviour, cost and judge
  scores were not compared across modes; only the vector baseline has them. The
  answer-level effect of hybrid is unverified. Judge numbers never decide the
  default. A complete two-mode `make eval` should be run on a later day's budget
  and this decision revisited if it shows hybrid answers are worse.
- **Variance.** Hybrid MRR varies by about ±0.02 between runs: Chroma's
  approximate (HNSW) vector candidates beyond roughly the top 6 differ between
  processes for the same query embedding. Hit rate 1.0 held in every run, so the
  decision rests on hit rate; MRR was never worse than vector's.
- **Small set.** 35 questions (25 answerable) is a small sample. One question
  (x10) accounts for the whole hit-rate gain, so the gain is suggestive, not
  statistically established.
- Hybrid scores are fused rank scores, not cosine similarities, so the default
  UI shows "Fused rank score".
