# 06: Final pass and Phase 4 acceptance report

**What to build:** A cold-read check of the README, the Phase 4 acceptance report with each criterion AC-1 to AC-12 reported passed or not passed with evidence, glossary check, and the spec status header refreshed. Ready for the approval gate; no merge to `main` without the user's approval.

**Blocked by:** 02, 03, 04, 05

**Status:** resolved

- [x] The README setup section is followed cold from a clean clone (or a clean worktree) as far as it can be without a key, and from `make ask` onward with a key; gaps are fixed. The keyless part was done here; the with-key part was done in issue 07.
- [x] Any domain term the README introduces is in the glossary; no renames. *Judge* and *False abstention* are not yet defined: add them if the README uses them as domain terms.
- [x] `make test` (pytest and strict mypy) passes offline with no credentials; `git diff --check` is clean; the branch diff touches only docs, evidence, tickets and tests.
- [x] The acceptance report is saved under `docs/evidence/` with each of AC-1 to AC-12 reported passed or not passed with its evidence, and the spec status header points to it.
- [x] The Phase 4 map lists every ticket; resolved tickets have an Answer, ticked boxes and context pointers.

## Answer

Final pass done keyless in a clean worktree (no `.env`, no `data/`, no key); the report is [`docs/evidence/phase4-acceptance.md`](../../../docs/evidence/phase4-acceptance.md), and the spec status header points to it.

- **Cold read (keyless here, with a key in [issue 07](./07-cold-read-readme-with-a-key.md)):** `uv sync --group dev`, `make test`, `make verify-corpus` and `make eval ARGS=--validate-only` were run from the README; `make ingest` was skipped (it downloads the sources and the embedding model). The with-key part was run later in issue 07, so the box is now ticked. Ticket 05's live capture on 2026-11-30 covered the Ask, abstention and UI flows. Fixes: git, `make` and the pinned Python 3.11 added to the prerequisites; stale "in progress" Phase 4 status replaced; Eval results caption explains the 0.953 against 0.933 hybrid MRR; glossary terms and the Further reading list updated.
- **Glossary:** every term the README uses is defined; *False abstention* and *Judge* had been defined twice (tickets 03 and 04 each added them), so the duplicates were removed and `test_glossary_defines_each_term_once` (red first, then green) guards it. No renames.
- **Checks:** `make test` 179 passed, mypy clean; `git diff --check` clean; no `src/` path in `git diff --name-only main...HEAD`; no secret or `.env` content in the tree.
- **Report and map:** each of AC-1 to AC-12 is reported with evidence. AC-1, AC-2, AC-3, AC-5 to AC-8 are partial because they need the user's review or a with-key cold read; AC-4, AC-9 to AC-12 passed. The map lists every ticket, including follow-up 07.
