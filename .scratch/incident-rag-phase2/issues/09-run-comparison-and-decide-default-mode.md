# 09: Run the complete comparison and decide the default retrieval mode (human in the loop)

**What to build:** The complete two-mode `make eval` run on the same eval set, committed as the comparison record, and the user's decision on the project's default retrieval mode. Hybrid becomes the default only if it improves hit rate or MRR without making either worse; "no improvement" is a valid outcome. May span more than one day on the free tier. Bundle B.

**Blocked by:** 08: Add hybrid retrieval and compare it with the baseline in the eval

**Status:** resolved

- [ ] A complete two-mode run finishes with completion status complete on the same eval set (same hash) as the baseline. *Not met for answer/judge: only the retrieval-only two-mode run is complete (same hash `e0525d2e…`, 35 questions). The free-tier daily token budget stopped the full run.* (tracked in issue 11)
- [ ] The comparison record is committed, containing both modes, the eval set hash and size, index identity, settings, models, prompt versions and timestamp. *Partly met: `eval/baselines/comparison-retrieval-only.json` has both modes, hash, size, index identity, settings and timestamp; it has no models or prompt versions because it has no generation or judge.* (tracked in issue 11)
- [x] Results are summarised honestly for the user, including per-category differences; judge numbers are labelled approximate and do not decide the default.
- [x] The user decides the default mode; the CLI and UI default follow it. *The user decided on retrieval-only results: hybrid.*
- [x] If hybrid becomes the default, the decision is recorded in a new ADR in `docs/adr/` and the new default is flagged against ADR conflicts. *[ADR 0003](../../../docs/adr/0003-hybrid-default-retrieval-mode.md); no conflict with ADR 0001 or 0002.*

## Answer

**Deviation:** criterion 1 (a complete two-mode run) was met for retrieval-only only. The free-tier daily token budget stopped the full answer/judge run, so the user decided the default on retrieval-only results. Answer-level and judge comparison between modes is pending a later day's budget (`make eval`); only the vector baseline has those numbers, and they were not compared.

Retrieval-only, 35 questions (25 answerable), vector → hybrid: hit rate 0.960 → 1.000; MRR 0.933 → 0.933 (0.953 in an earlier run); cross-document hit rate 0.90 → 1.00, MRR 0.833 → 0.833 (0.883 earlier), source coverage 0.717 → 0.833; factual 1.0 both. Only vector miss: x10 (hybrid rank 1–2). x05 improves (rank 3 → 2), x07 worsens (1 → 3). Hybrid MRR varies by about ±0.02 between runs because Chroma's approximate vector candidates beyond about the top 6 differ per process; hit rate 1.0 held every run.

**Decision (user):** hybrid is the default, since it raises hit rate without lowering hit rate or MRR. `DEFAULT_RETRIEVAL_MODE = "hybrid"` in `pipeline.py`; the CLI help and the UI selector (default now the shared default, not `RETRIEVAL_MODES[0]`) follow it; `RETRIEVAL_MODE=vector` still selects vector; eval still runs both modes. Tests updated; `make test` passes. Recorded in [ADR 0003](../../../docs/adr/0003-hybrid-default-retrieval-mode.md), including the retrieval-only basis, the unverified answer-level effect, the HNSW variance and the 35-question limit.
