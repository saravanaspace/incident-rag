# 10: Document Phase 2 and report acceptance criteria

**What to build:** The README, glossary and evidence reflect the finished Phase 2 workflow, and each acceptance criterion in the spec is reported as passed or not passed, with results and UI screenshots, ready for the approval gate before Phase 3. Bundle B.

**Blocked by:** 09: Run the complete comparison and decide the default retrieval mode (human in the loop)

**Status:** resolved

- [x] The README command table covers `make eval` (including `ARGS=--retrieval-only`, `--fresh`) and the configuration table covers price variables, judge model, pacing and daily budget variables, and the retrieval mode.
- [x] The README explains that a hybrid score is a fused rank score, not comparable with a cosine similarity, and records the baseline and the comparison with the eval set size they rest on.
- [x] The glossary gains *Eval set*, *Hit rate*, *MRR*, *Retrieval mode*, *Baseline* and *Hybrid search*.
- [x] A manual UI walkthrough with screenshots under `docs/evidence/` shows the Ask tab with latency and cost, the Eval results tab with real results, and the empty state.
- [ ] A manual API-backed smoke run of the complete `make eval` is recorded. *Not met: a smoke of `make ask` and `make eval ARGS=--retrieval-only` ran; a complete API-backed `make eval` was not finished (daily token budget).* (tracked in issue 11)
- [x] Each acceptance criterion AC-1 to AC-11 is reported passed or not passed with evidence; `make test` (pytest and strict mypy) passes offline with no credentials. *AC-5, AC-9 and AC-11 are reported partial.*
- [x] Spec edits land in the same commit as the code they govern; corpus counts are quoted from `make verify-corpus`, not docs.

## Answer

README (command and configuration tables, fused-score explanation, baseline and comparison with the 35-question set size), glossary (the six terms, with the hybrid default), `docs/agents/verification.md`, and the spec are updated. Screenshots (Ask tab with latency and cost, Eval results with real retrieval-only results, empty state) were taken with headless Chromium against `make ui` and are in `docs/evidence/`. [`docs/evidence/phase2-acceptance.md`](../../../docs/evidence/phase2-acceptance.md) reports AC-1 to AC-11 (AC-5, AC-9 and AC-11 partial); corpus counts come from `make verify-corpus`.

**Not met:** the manual smoke of a *complete* API-backed `make eval` — the free-tier daily token budget stopped it, so only `make ask` and a retrieval-only eval were smoke-run. The ticket is resolved with that criterion open; rerun the complete eval on a later day's budget and revisit ADR 0003.
