# 03: Write the Evaluation results section from the committed records

**What to build:** Replace the hand-quoted results with an Evaluation results section built from the committed vector baseline and the committed retrieval-only comparison: eval set size and composition, a baseline table, a vector-versus-hybrid table, and the caveats. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** ready-for-agent

- [ ] The section states eval set size, hash prefix and composition (factual, cross-document, unanswerable) and calls out the small sample.
- [ ] A baseline table gives hit rate, MRR, per-category values, abstention and false-abstention rates, latency and cost, with its source file named; judge scores are labelled approximate with their cost reported separately.
- [ ] A comparison table gives vector against hybrid (hit rate, MRR, cross-document hit rate and source coverage), with its source file named and the rounding stated.
- [ ] The section says exactly what was and was not measured: the comparison is retrieval-only, hybrid's effect on answers is unmeasured, and hybrid MRR varies by about 0.02 between runs. It links Phase 2 ticket 11 and ADR 0003. If ticket 11 has produced a complete record, the section uses it instead.
- [ ] Every figure equals the committed record (check from 01). Nothing cites the git-ignored latest-results file.
