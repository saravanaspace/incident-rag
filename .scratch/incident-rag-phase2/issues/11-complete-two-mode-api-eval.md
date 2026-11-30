# 11: Complete the two-mode API-backed eval and revisit the default mode

**What to build:** A complete `make eval` run (answer and judge passes for both modes) on the same 35-question eval set, committed as the comparison record, spread over as many days of free-tier budget as it needs (rerun resumes saved progress). Follow-up to tickets 09 and 10.

**Blocked by:** none

**Status:** ready-for-agent

- [ ] A complete two-mode run finishes with status complete on eval set hash `e0525d2e…`.
- [ ] The comparison record is committed with both modes, eval set hash and size, index identity, settings, models, prompt versions and timestamp.
- [ ] Answer-level results (abstention, false abstention, latency, cost) and approximate judge scores are compared between modes, and ADR 0003 is revisited if hybrid answers are worse.
- [ ] The phase 2 acceptance report's AC-5, AC-9 and AC-11 are updated from the complete run.

## Comments

2026-11-30 review remediation: the user declined a real API-backed eval run.
This follow-up remains open; AC-5, AC-9 and AC-11 remain partial. Offline
regression tests now verify judgement reuse across budget stops and judge
failures, but are not a substitute for the complete real comparison.
