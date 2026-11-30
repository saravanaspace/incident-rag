# 08: Add hybrid retrieval and compare it with the baseline in the eval

**What to build:** A user, CLI or eval can select `hybrid` retrieval (BM25 + vector) through the shared pipeline without re-ingesting, and `make eval` runs both modes over the same eval set and shows them side by side, in the terminal and in the Eval results tab. Bundle B.

**Blocked by:** 07: Run, review and commit the vector-only baseline (human in the loop). This edge enforces the "baseline committed first" rule rather than a technical dependency.

**Status:** ready-for-agent

- [ ] The retrieval mode takes `vector` or `hybrid` and is the only added swappable config; chunking, chunk size, overlap, top-k and models are unchanged.
- [ ] Hybrid runs BM25 over the stored chunk text (simple lowercase word splitting, built in memory and reused per process) and the existing vector query, each to a larger candidate pool than `TOP_K`, fuses them with reciprocal rank fusion and returns the top `TOP_K`; no new persistent store and no re-ingestion. A small BM25 library is allowed as the only new runtime dependency, otherwise an in-house implementation within the small-module constraint.
- [ ] A hybrid chunk's score is its fused rank score, not cosine similarity, and the UI says so; citation numbering stays by first retrieval, shared by prompt, CLI and UI.
- [ ] The CLI gains an option to select the retrieval mode; the CLI, UI and eval all use the same pipeline retrieval and answer implementations and the same mode setting.
- [ ] `make eval` runs both modes over the same set and prints them side by side; if both retrieve identical chunks in the same order for a question, the answer and judgement are reused; `--retrieval-only` covers both modes without generation.
- [ ] The Eval results tab shows baseline and hybrid metrics side by side with question counts.
- [ ] Tests: the synthetic corpus includes an exact-keyword question the fake vector ranking misses and hybrid finds, so hybrid scores strictly higher; pipeline tests cover mode argument, fused scores, consistent citation numbering, and CLI mode option and `ARGS` forwarding. `make test` passes offline.
