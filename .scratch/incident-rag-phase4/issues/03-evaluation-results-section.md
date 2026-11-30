# 03: Write the Evaluation results section from the committed records

**What to build:** Replace the hand-quoted results with an Evaluation results section built from the committed vector baseline and the committed retrieval-only comparison: eval set size and composition, a baseline table, a vector-versus-hybrid table, and the caveats. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** resolved

- [x] The section states eval set size, hash prefix and composition (factual, cross-document, unanswerable) and calls out the small sample.
- [x] A baseline table gives hit rate, MRR and per-category values (from `metrics`), and abstention and false-abstention rates, latency and cost (from `answers.metrics`), at two decimals (cost in USD at four), with its source file named; judge scores are labelled approximate with their cost reported separately. Every figure carries a `<!-- fig:baseline <path> -->` marker.
- [x] A comparison table gives vector against hybrid (hit rate, MRR, cross-document hit rate and source coverage) at three decimals, with its source file named and the half-up rounding stated. Every figure carries a `<!-- fig:comparison modes.<mode>.<path> -->` marker.
- [x] The section says exactly what was and was not measured: the comparison is retrieval-only, hybrid's effect on answers is unmeasured, and hybrid MRR varies by about 0.02 between runs. It links Phase 2 ticket 11 and ADR 0003. If ticket 11 has produced a complete record, the section uses it instead.
- [x] Every figure equals the committed record (check from 01). Nothing cites the git-ignored latest-results file.

## Answer

Replaced the stub under `## Evaluation results` in `README.md` (heading and `#evaluation-results` anchor kept; no other section touched) with a section built only from `eval/baselines/vector-baseline.json`, `eval/baselines/comparison-retrieval-only.json` and `eval/eval_set.json`. Added *False abstention* and *Judge* to `GLOSSARY.md` because the section uses them as domain terms. No code changed.

Evidence per criterion:

- Size, hash and composition: 35 questions (15 factual, 10 cross-document, 10 unanswerable; 25 answerable), SHA-256 prefix `e0525d2e`. Counts are marked from `eval_set.size` and `metrics.category_counts.*`; the composition was cross-checked by counting categories in `eval/eval_set.json` and the hash with `sha256sum` (both records carry the same hash). A bold small-sample callout states one question is 4 points of hit rate (1 in 25) and 10 points of cross-document hit rate.
- Baseline table: hit rate, MRR and per-category values (`metrics.*`), abstention and false-abstention rates, latency and cost (`answers.metrics.*`) at two decimals, cost `$0.0139`, latency `1.21s`, source file named, half-up stated. Judge means and judged count are labelled approximate (`judge.metrics.*` markers), with judge cost `$0.0052` in its own row, separate from generation cost.
- Comparison table: vector against hybrid for hit rate, MRR, cross-document hit rate and source coverage at three decimals (`modes.<mode>.metrics.*` markers), source file named, half-up rounding stated with the `0.9333…` to `0.933` example.
- Honest claims: the section says the comparison is retrieval-only, hybrid's effect on answers is unmeasured, hybrid MRR varies by about 0.02 (0.933 here, 0.953 earlier, from ADR 0003), and links [Phase 2 ticket 11](../../incident-rag-phase2/issues/11-complete-two-mode-api-eval.md), ADR 0003 and the Phase 2 acceptance report. Ticket 11 is still open (no complete two-mode record exists; the user declined a real API run), so the README uses the retrieval-only record and explains that open state.
- Figures equal records and no use of the latest-results file: `uv run pytest tests/test_readme.py tests/test_project.py` gives 25 passed, including `test_readme_evaluation_figures_match_the_committed_records` (was red). The README mentions only "the git-ignored latest-results file", to say it is never the source.

Surprises in the records: the baseline false-abstention rate is 0.12 (3 of 25), and the judge graded 23 answers, which includes one unanswerable question that did not abstain. Baseline MRR 0.9333… rounds to 0.93 at two decimals but 0.933 at three.
