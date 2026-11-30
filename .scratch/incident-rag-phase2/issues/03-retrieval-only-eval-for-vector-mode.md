# 03: Score vector retrieval with hit rate and MRR (retrieval-only eval)

**What to build:** `make eval ARGS=--retrieval-only` scores the **Retrieval** step against the eval set with no generation key, and writes a local latest results file. Prefactor: the shared pipeline exposes retrieval as its own function taking an explicit retrieval mode (only `vector` for now), so eval and the answer path share one implementation. Bundle A.

**Blocked by:** 02: Add a validated eval set of about 35 questions

**Status:** ready-for-agent

- [ ] The pipeline exposes a retrieval function with an explicit mode argument (`vector` today's behaviour) that the answer function also uses; eval contains no retrieval logic of its own.
- [ ] Retrieved top `TOP_K` chunks are collapsed to distinct source documents in first-occurrence order; *hit* means at least one expected source appears, *reciprocal rank* is 1 over the 1-based position of the first expected source (0 on a miss), and MRR is the mean.
- [ ] Metrics are computed over answerable questions only and reported overall and for factual and cross-document; cross-document also reports source coverage; answerable and category counts are reported; unanswerable questions are listed separately and excluded.
- [ ] Per-question results show the rank of the first expected source, hit or miss, and the retrieved sources.
- [ ] A gitignored latest results file under the local data directory records the eval set hash and size, index identity, mode and settings, timestamp, completion status, metrics and per-question data.
- [ ] Retrieval-only never invokes generation. Tests use a small synthetic eval set, real Chroma in a temporary directory and a deterministic fake embedder, with hand-checked values including duplicate chunks from one source. `make test` passes offline.
