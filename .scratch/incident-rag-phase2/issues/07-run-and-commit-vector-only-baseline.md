# 07: Run, review and commit the vector-only baseline (human in the loop)

**What to build:** A complete vector-only `make eval` run (retrieval, answer-level and judge) against the reviewed eval set, committed as the baseline record before any hybrid code is added. Needs the user's Groq credentials, and on the free tier may span more than one day (rerun after the daily allowance resets; resume continues it). Gate between Bundle A and Bundle B.

**Blocked by:** 05: Add the approximate judge pass and resumable runs; 06: Show the latest eval results in an "Eval results" UI tab

**Status:** ready-for-agent

- [ ] The user has reviewed and approved the eval set (ticket 02) before the baseline run starts.
- [ ] A complete vector-only run finishes with completion status complete and no unexplained failures; any failed calls are listed.
- [ ] The baseline results record is committed (separate from the gitignored latest file) with eval set hash and size, index identity, settings, models, prompt versions and timestamp.
- [ ] The commit landing the baseline precedes any commit that adds hybrid code (AC-3).
- [ ] The baseline numbers are summarised for the user and the "Eval results" tab is checked against the real results.
