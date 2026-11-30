# 06: Final pass and Phase 4 acceptance report

**What to build:** A cold-read check of the README, the Phase 4 acceptance report with each criterion AC-1 to AC-12 reported passed or not passed with evidence, glossary check, and the spec status header refreshed. Ready for the approval gate; no merge to `main` without the user's approval.

**Blocked by:** 02, 03, 04, 05

**Status:** ready-for-agent

- [ ] The README setup section is followed cold from a clean clone (or a clean worktree) as far as it can be without a key, and from `make ask` onward with a key; gaps are fixed.
- [ ] Any domain term the README introduces is in the glossary; no renames. *Judge* and *False abstention* are not yet defined: add them if the README uses them as domain terms.
- [ ] `make test` (pytest and strict mypy) passes offline with no credentials; `git diff --check` is clean; the branch diff touches only docs, evidence, tickets and tests.
- [ ] The acceptance report is saved under `docs/evidence/` with each of AC-1 to AC-12 reported passed or not passed with its evidence, and the spec status header points to it.
- [ ] The Phase 4 map lists every ticket; resolved tickets have an Answer, ticked boxes and context pointers.
