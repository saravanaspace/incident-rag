# 03: Reuse cached answers in answer evaluation

**What to build:** An evaluator who reruns `make eval` gets answers that a previous run or CLI/UI session already produced from the Answer cache, without spending free-tier tokens or waiting on pacing. `--no-cache` forces fresh generation, and results say how many answers were cached. The Judge still scores every non-abstained answer. See the [spec](../spec.md) sections "Evaluation" and "Judge".

**Blocked by:** 01: Answer repeated questions from the Answer cache; 02: Trace, disable, clear and safely recover the Answer cache.

**Status:** ready-for-agent

- [ ] A second answer-evaluation run reuses cached answers. They add no tokens to the pacing budget and never cause pacing waits or budget stops.
- [ ] The Judge runs on every non-abstained answer, cached or fresh. Judge responses are not cached.
- [ ] `--no-cache` on the eval command disables the Answer cache for that run only (equivalent to `ANSWER_CACHE=off`), and every answer calls the provider.
- [ ] Persisted answer records include the per-answer `cached` flag. Eval results record a per-mode count of cached answers and whether the cache was enabled. The progress run fingerprint is unchanged.
- [ ] Eval progress resume and cross-mode reuse keep their precedence and accounting; the Answer cache applies only when the pipeline is called. Answer-level metric definitions are unchanged, and retrieval-only evaluation is unaffected.
- [ ] Offline tests at the answer-evaluation entry point, with fake answer and Judge functions, cover the criteria above. The README documents `--no-cache`, and `make test` passes.
