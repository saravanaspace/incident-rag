# 01: Answer repeated questions from the Answer cache

**What to build:** A User who asks the CLI or the UI a question that has already been answered, with identical permitted evidence, gets the same answer, citations and Abstention outcome almost immediately and with no provider call. The result shows $0, 0 tokens and a visible "cached" marker. Access control, Manifest reads, embedding and retrieval still run on every question. A cached answer is reused only when the exact generation request (question, formatted evidence, model, endpoint, system prompt) is identical. This is the tracer bullet through the shared pipeline, local storage and both front ends. See the [spec](../spec.md) sections "Placement", "What is cached", "Cache key", "Result contract", "Metrics display" and "Storage".

**Blocked by:** None (can start immediately).

**Note:** Telemetry for cache hits is deferred to issue 02 (user decision, 2026-12-30). Until then, a hit's trace has no generation stage. Existing telemetry tests must still pass.

**Status:** ready-for-agent

- [ ] Asking the same question twice through the shared pipeline makes exactly one fake-provider call. The second result has `cached` true, `cost_usd` 0.0 and `total_tokens` 0, and its answer, citations, retrieved chunks and `abstained` match the first.
- [ ] Response validation runs again on a hit. A model Abstention (`INSUFFICIENT_EVIDENCE` or no citations) is cached and returned as an Abstention. A provider exception, empty choices or blank content is not cached, and the next call goes to the provider again.
- [ ] A different question, chunk text, citation metadata, generation model, endpoint or system prompt is a cache miss. The API key is never written to the cache.
- [ ] Access control is unchanged in both Retrieval modes. Users with different permitted evidence never share an entry. No-User Abstention and generic denial make no cache lookup and no provider call, and keep `cached` false. Vector and hybrid share an entry only when their evidence is identical.
- [ ] Entries are content-addressed JSON files in a new gitignored directory under the data directory, separate from the source-text cache. They are written atomically (temporary file then rename) with owner-only permissions where supported, and contain no separate question, User or API-key field.
- [ ] The shared metrics formatter shows a cached marker for cached results only, so the CLI and the UI display it without separate logic. UI display history is never a cache input.
- [ ] Tests point the cache at a temporary directory through an autouse fixture; no test touches real local data. Offline tests at the shared-pipeline seam cover the criteria above using the existing fake generation client and access-control cases.
- [ ] The glossary defines **Answer cache**, the README explains cached answers and where they are stored, and `make test` passes. A live or mocked repeat of `make ask` with the same question is recorded honestly in the Answer.
