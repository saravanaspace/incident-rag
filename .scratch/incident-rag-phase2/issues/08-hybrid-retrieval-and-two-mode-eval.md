# 08: Add hybrid retrieval and compare it with the baseline in the eval

**What to build:** A user, CLI or eval can select `hybrid` retrieval (BM25 + vector) through the shared pipeline without re-ingesting, and `make eval` runs both modes over the same eval set and shows them side by side, in the terminal and in the Eval results tab. Bundle B.

**Blocked by:** 07: Run, review and commit the vector-only baseline (human in the loop). This edge enforces the "baseline committed first" rule rather than a technical dependency.

**Status:** resolved

- [x] The retrieval mode takes `vector` or `hybrid` and is the only added swappable config; chunking, chunk size, overlap, top-k and models are unchanged.
- [x] Hybrid runs BM25 over the stored chunk text (simple lowercase word splitting, built in memory and reused per process) and the existing vector query, each to a larger candidate pool than `TOP_K`, fuses them with reciprocal rank fusion and returns the top `TOP_K`; no new persistent store and no re-ingestion. A small BM25 library is allowed as the only new runtime dependency, otherwise an in-house implementation within the small-module constraint.
- [x] A hybrid chunk's score is its fused rank score, not cosine similarity, and the UI says so; citation numbering stays by first retrieval, shared by prompt, CLI and UI.
- [x] The CLI gains an option to select the retrieval mode; the CLI, UI and eval all use the same pipeline retrieval and answer implementations and the same mode setting.
- [x] `make eval` runs both modes over the same set and prints them side by side; if both retrieve identical chunks in the same order for a question, the answer and judgement are reused; `--retrieval-only` covers both modes without generation.
- [x] The Eval results tab shows baseline and hybrid metrics side by side with question counts.
- [x] Tests: the synthetic corpus includes an exact-keyword question the fake vector ranking misses and hybrid finds, so hybrid scores strictly higher; pipeline tests cover mode argument, fused scores, consistent citation numbering, and CLI mode option and `ARGS` forwarding. `make test` passes offline.

## Answer

Hybrid retrieval and the two-mode eval are in; the default retrieval mode is still `vector` (ticket 09 decides).

- **Pipeline (`pipeline.py`).** `retrieve(question, mode)` and `answer_question(question, mode=None)` take `vector` or `hybrid`; `RETRIEVAL_MODE` sets the default for the CLI and UI (`vector` when unset at this ticket's original implementation; ticket 09 changes it to `hybrid`). Hybrid runs an in-house BM25 (lowercase `\w+` tokens, k1 1.5, b 0.75) over the stored chunk text, cached per index location while the stored chunk IDs, text and metadata are unchanged, and the vector query, each to 20 candidates, then fuses them by reciprocal rank fusion (`1 / (60 + rank)`) and returns the top `TOP_K`. No new dependency, store or re-ingestion. A hybrid score is the fused rank score; citation numbering stays by first retrieval. `AnswerResult.retrieval_mode` records the mode.
- **CLI, UI, Make.** `--retrieval-mode`, a UI "Retrieval mode" selector (hybrid chunks show "Fused rank score … (not a cosine similarity)"), and `make ask ARGS=...` forwarding.
- **Eval (`eval.py`).** `make eval` runs both modes over the same set (`--modes` narrows it; `--retrieval-only` covers both without generation) and prints them side by side. Identical retrievals (same chunks, same order) share the answer and judgement; the plan counts them once. The run fingerprint includes the mode list and the hybrid constants. Results are one record with a `modes` section per mode.
- **Eval results tab (`eval_results.py`, `ui.py`).** Known gap fixed: the tab flattened only `metrics`. It now shows one table with a column per mode covering retrieval metrics with question counts, answer-level metrics (abstention rates, latency, cost, tokens) and judge numbers labelled "approximate" with their denominators and judge cost, plus failure counts. The single-mode shape of the committed baseline renders too.
- **Verification.** Tests: `tests/test_pipeline.py` (exact-keyword chunk missed by vector top five and found by hybrid, fused scores, citation numbering, mode argument and environment default), `tests/test_eval.py` (hybrid strictly higher on the keyword question, answer and judgement reuse, plan, resume), `tests/test_cli_ui.py` (CLI option, UI selector, hybrid score label, render tests for both-mode and baseline files), `tests/test_project.py` (`ARGS` forwarding). `make test` passes offline. A key-free `make eval ARGS=--retrieval-only` against the real index reproduced the baseline's vector numbers (hit rate 0.96, MRR 0.933) and showed hybrid at 1.000 / 0.953; that is a retrieval-only observation, not the recorded comparison.
- **Docs.** README, `.env.example`, `docs/agents/verification.md`, glossary and the spec (retrieval mode setting, results shape). No spec constraint was relaxed, so no ADR.

### Review remediation

- Same-count replacements and in-place text/metadata updates refresh BM25 from the current stored snapshot; regression tests exercise real Chroma through shared retrieval.
- Budget-stopped and failed judge stages resume with one judgement for an identical saved answer across modes. Different saved answers are judged separately, and the load plan counts those calls.
- A two-document retrieval regression across Python hash seeds replaces the private BM25/formula test. Removing deterministic term ordering makes it fail.
- Terminal and UI per-question tables use the same `eval_results.question_rows` helper, including normalized IDs, categories, missing-mode values and miss markers.
- Implementation, tests, spec and documentation are consolidated in the same Phase 2 commit as approved during review remediation.
