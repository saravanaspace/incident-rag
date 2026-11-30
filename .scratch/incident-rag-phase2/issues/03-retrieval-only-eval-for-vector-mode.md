# 03: Score vector retrieval with hit rate and MRR (retrieval-only eval)

**What to build:** `make eval ARGS=--retrieval-only` scores the **Retrieval** step against the eval set with no generation key, and writes a local latest results file. Prefactor: the shared pipeline exposes retrieval as its own function taking an explicit retrieval mode (only `vector` for now), so eval and the answer path share one implementation. Bundle A.

**Blocked by:** 02: Add a validated eval set of about 35 questions

**Status:** resolved

- [x] The pipeline exposes a retrieval function with an explicit mode argument (`vector` today's behaviour) that the answer function also uses; eval contains no retrieval logic of its own.
- [x] Retrieved top `TOP_K` chunks are collapsed to distinct source documents in first-occurrence order; *hit* means at least one expected source appears, *reciprocal rank* is 1 over the 1-based position of the first expected source (0 on a miss), and MRR is the mean.
- [x] Metrics are computed over answerable questions only and reported overall and for factual and cross-document; cross-document also reports source coverage; answerable and category counts are reported; unanswerable questions are listed separately and excluded.
- [x] Per-question results show the rank of the first expected source, hit or miss, and the retrieved sources.
- [x] A gitignored latest results file under the local data directory records the eval set hash and size, index identity, mode and settings, timestamp, completion status, metrics and per-question data.
- [x] Retrieval-only never invokes generation. Tests use a small synthetic eval set, real Chroma in a temporary directory and a deterministic fake embedder, with hand-checked values including duplicate chunks from one source. `make test` passes offline.

## Answer

`pipeline.retrieve(question, mode="vector")` is now the single retrieval implementation (`vector` is the only mode so far); `answer_question` calls it. `incident_rag.eval.run_retrieval_eval` calls it, collapses the top `TOP_K` chunks to distinct sources in first-occurrence order, and computes hit rate, MRR and cross-document source coverage over answerable questions only (overall, factual, cross-document, with counts). Unanswerable questions are listed separately. `make eval ARGS=--retrieval-only` prints the report with per-question rank, hit or miss and retrieved sources, never touches generation, and writes the gitignored `data/eval-latest.json` (eval set hash and size, index identity, mode and settings, timestamp, status, metrics, per-question data).

Verified by `tests/test_eval.py` with a synthetic eval set, real Chroma in a temporary directory and a deterministic fake embedder, with hand-checked values including duplicate chunks from one source, and `make test`, offline.
