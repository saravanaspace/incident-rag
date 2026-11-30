# 01: Add README consistency checks

**What to build:** Extend the repo-consistency tests (the single Phase 4 seam) so the README cannot drift from the repository. Write them first; they may fail against today's README for the missing sections, and that is the red state tickets 02 to 04 turn green. Bundle A.

**Blocked by:** none

**Status:** ready-for-agent

- [ ] A test requires the README to have sections for setup, architecture, evaluation results, what failed, tradeoffs and scaling further.
- [ ] A test checks every relative link and image target in the README exists in the repository.
- [ ] A test checks every `make` target named in the README exists in the Makefile.
- [ ] A test checks every environment variable in the README configuration table is read by the source or listed in `.env.example`, and every variable in `.env.example` appears in the README.
- [ ] A test checks the architecture diagram is a Mermaid block naming the shared pipeline, CLI, UI, eval, index and generation provider.
- [ ] A test checks every README image has non-empty alt text and is under a size budget.
- [ ] A test compares the README's evaluation figures (hit rate, MRR, per-category values, abstention rates, cross-document source coverage) with the committed baseline and comparison records after rounding to the README's stated precision. The README marks each figure so the test can find it without parsing prose.
- [ ] Tests are offline, read only committed files and pass or fail on drift, not on rewording. The checks are written first and seen failing locally, but the pre-push hook runs `make test`, so commit them together with 02 to 04 (one integration branch) and never leave a commit on the branch that breaks `make test`.
