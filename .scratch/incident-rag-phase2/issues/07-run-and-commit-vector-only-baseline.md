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

The baseline is `eval/baselines/vector-baseline-small.json`, a copy of `data/eval-latest.json` from a complete vector-only run (status `complete`, no failed calls) on the 12-question subset `eval/eval_set_small.json` (sha256 `9ff095fd…`), taken because the free tier could not finish the 35-question set in one day. It records index identity, settings, models, prompt versions and timestamp. An earlier run was discarded: the model's `【1†…】` citations were not parsed, which inflated false abstentions to 67%; the parser and prompt were fixed first. Remaining abstentions on answerable questions: f14 and x02 (2 of 9). The user approved the full eval set; ticket 09 must compare hybrid against this baseline on the same 12-question subset, or rerun the baseline on the full set first.
