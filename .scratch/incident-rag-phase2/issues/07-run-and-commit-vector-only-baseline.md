# 07: Run, review and commit the vector-only baseline (human in the loop)

**What to build:** A complete vector-only `make eval` run (retrieval, answer-level and judge) against the reviewed eval set, committed as the baseline record before any hybrid code is added. Needs the user's Groq credentials, and on the free tier may span more than one day (rerun after the daily allowance resets; resume continues it). Gate between Bundle A and Bundle B.

**Blocked by:** 05: Add the approximate judge pass and resumable runs; 06: Show the latest eval results in an "Eval results" UI tab

**Status:** resolved

- [x] The user has reviewed and approved the eval set (ticket 02) before the baseline run starts.
- [x] A complete vector-only run finishes with completion status complete and no unexplained failures; any failed calls are listed.
- [x] The baseline results record is committed (separate from the gitignored latest file) with eval set hash and size, index identity, settings, models, prompt versions and timestamp.
- [x] The commit landing the baseline precedes any commit that adds hybrid code (AC-3).
- [x] The baseline numbers are summarised for the user and the "Eval results" tab is checked against the real results.

## Answer

The baseline is `eval/baselines/vector-baseline.json`, a copy of `data/eval-latest.json` from a complete vector-only run (status `complete`, no failed calls) on the full 35-question eval set (sha256 `e0525d2e…`). It records index identity, settings, models, prompt versions and timestamp. Retrieval: hit rate 0.96, MRR 0.93 (cross-document 0.90 / 0.83, source coverage 0.72; miss: x10). Answers: 9 of 10 unanswerable abstained (u01 answered), 3 of 25 answerable abstained falsely (f07, f14, x02). The run resumed 3 answers and 3 judgements from an earlier partial run with an identical configuration fingerprint. An earlier 12-question run (`eval/baselines/vector-baseline-small.json`, subset `eval/eval_set_small.json`) is kept for reference; its first attempt was discarded because `【1†…】` citations were not parsed, which inflated false abstentions, and the parser and prompt were fixed before this baseline.
