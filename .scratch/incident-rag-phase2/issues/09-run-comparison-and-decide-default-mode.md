# 09: Run the complete comparison and decide the default retrieval mode (human in the loop)

**What to build:** The complete two-mode `make eval` run on the same eval set, committed as the comparison record, and the user's decision on the project's default retrieval mode. Hybrid becomes the default only if it improves hit rate or MRR without making either worse; "no improvement" is a valid outcome. May span more than one day on the free tier. Bundle B.

**Blocked by:** 08: Add hybrid retrieval and compare it with the baseline in the eval

**Status:** ready-for-agent

- [ ] A complete two-mode run finishes with completion status complete on the same eval set (same hash) as the baseline.
- [ ] The comparison record is committed, containing both modes, the eval set hash and size, index identity, settings, models, prompt versions and timestamp.
- [ ] Results are summarised honestly for the user, including per-category differences; judge numbers are labelled approximate and do not decide the default.
- [ ] The user decides the default mode; the CLI and UI default follows it.
- [ ] If hybrid becomes the default, the decision is recorded in a new ADR in `docs/adr/` and the new default is flagged against ADR conflicts; if vector stays the default, the "no measurable gain" outcome is recorded instead.
