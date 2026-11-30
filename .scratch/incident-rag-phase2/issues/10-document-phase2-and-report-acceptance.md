# 10: Document Phase 2 and report acceptance criteria

**What to build:** The README, glossary and evidence reflect the finished Phase 2 workflow, and each acceptance criterion in the spec is reported as passed or not passed, with results and UI screenshots, ready for the approval gate before Phase 3. Bundle B.

**Blocked by:** 09: Run the complete comparison and decide the default retrieval mode (human in the loop)

**Status:** ready-for-agent

- [ ] The README command table covers `make eval` (including `ARGS=--retrieval-only`, `--fresh`) and the configuration table covers price variables, judge model, pacing and daily budget variables, and the retrieval mode.
- [ ] The README explains that a hybrid score is a fused rank score, not comparable with a cosine similarity, and records the baseline and the comparison with the eval set size they rest on.
- [ ] The glossary gains *Eval set*, *Hit rate*, *MRR*, *Retrieval mode*, *Baseline* and *Hybrid search*.
- [ ] A manual UI walkthrough with screenshots under `docs/evidence/` shows the Ask tab with latency and cost, the Eval results tab with real results, and the empty state.
- [ ] A manual API-backed smoke run of the complete `make eval` is recorded.
- [ ] Each acceptance criterion AC-1 to AC-11 is reported passed or not passed with evidence; `make test` (pytest and strict mypy) passes offline with no credentials.
- [ ] Spec edits land in the same commit as the code they govern; corpus counts are quoted from `make verify-corpus`, not docs.
