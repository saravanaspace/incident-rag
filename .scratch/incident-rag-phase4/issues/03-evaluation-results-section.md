# 03: Write the Evaluation results section from the committed records

**What to build:** Replace the hand-quoted results with an Evaluation results section built from the committed vector baseline and the committed retrieval-only comparison: eval set size and composition, a baseline table, a vector-versus-hybrid table, and the caveats. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** ready-for-agent

- [ ] The section states eval set size, hash prefix and composition (factual, cross-document, unanswerable) and calls out the small sample.
- [ ] A baseline table gives hit rate, MRR and per-category values (from `metrics`), and abstention and false-abstention rates, latency and cost (from `answers.metrics`), at two decimals (cost in USD at four), with its source file named; judge scores are labelled approximate with their cost reported separately. Every figure carries a `<!-- fig:baseline <path> -->` marker.
- [ ] A comparison table gives vector against hybrid (hit rate, MRR, cross-document hit rate and source coverage) at three decimals, with its source file named and the half-up rounding stated. Every figure carries a `<!-- fig:comparison modes.<mode>.<path> -->` marker.
- [ ] The section says exactly what was and was not measured: the comparison is retrieval-only, hybrid's effect on answers is unmeasured, and hybrid MRR varies by about 0.02 between runs. It links Phase 2 ticket 11 and ADR 0003. If ticket 11 has produced a complete record, the section uses it instead.
- [ ] Every figure equals the committed record (check from 01). Nothing cites the git-ignored latest-results file.
