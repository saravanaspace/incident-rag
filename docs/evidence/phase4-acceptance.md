# Phase 4 acceptance report

> Historical record: corpus counts and gate output below describe the original
> 26-document corpus. The 30-document cap was removed by
> [ADR 0006](../adr/0006-expand-corpus-to-all-list-candidates.md); run
> `make verify-corpus` for current counts.

Branch `phase4/t06` (merged from `phase4/readme`), 2026-11-30. Spec: [spec.md](../../.scratch/incident-rag-phase4/spec.md). Docs-only phase: the README write-up, with no change to application behaviour.

`make test` (pytest and strict mypy, offline, no credentials), run in a clean worktree after `uv sync --group dev`:
179 passed, mypy clean ("Success: no issues found in 23 source files").

**Follow-up run (issue 07):** the with-key cold read was done afterwards, from a fresh clone of `phase4/readme` using only the README: `uv sync --group dev`, `make test` (179 passed), `make ingest` twice (first: 26 documents, 503 chunks; second: 26 unchanged), `make ask` (grounded, cited answer with latency and cost) and `make ui` (served, health `ok`). One gap was found and fixed (the expected CircleCI `content_sha256` warning is now explained in Quick start). The complete two-mode answer-level and judge eval ([Phase 2 ticket 11](../../.scratch/incident-rag-phase2/issues/11-complete-two-mode-api-eval.md)) was not run; the README says so.

## Keyless cold read (clean worktree, nothing from the main checkout)

The worktree had no `data/` and no `.env`.

- `uv sync --group dev`: succeeded (dependencies installed from `uv.lock`).
- `make test`: 179 passed, mypy clean.
- `make verify-corpus`: "6 documents with a recorded license; 20 with unverified reuse terms." and "Approved 26 of 20 required documents (at most 30); ingestion enabled." This matches the README's corpus counts (26, 6 and 20).
- `make eval ARGS=--validate-only`: "Eval set: 35 questions" (factual 15, cross-document 10, unanswerable 10).
- `make ingest`: **skipped.** It downloads the sources and, once, the embedding model, so it needs network and would write `data/` here.
- `make ask`, `make ui`, `make eval` (full): **not run**, no key. `make hooks` was not run because it changes the shared repository's git config.

Gaps found and fixed in the README and glossary:

- Prerequisites now list git and `make` (the commands need them) and say the project pins Python 3.11 (`>=3.11,<3.12`, from `pyproject.toml`), which `uv sync` finds or downloads.
- "Project status" still said Phase 4 was in progress; it now says implemented, pending review, and links this report. Further reading lists *False abstention* and *Judge*.
- The Eval results screenshot caption now says its hybrid MRR (0.953) comes from a local run and differs from the committed record (0.933) by the documented run-to-run variance.
- `GLOSSARY.md` defined *False abstention* and *Judge* twice (two earlier tickets each added them). The duplicate pair was removed, keeping the first, and a test (`test_glossary_defines_each_term_once`, red before the fix) now fails if a term is defined twice.

Checks run:

- Glossary terms the README uses (Postmortem, Chunk, Index, Retrieval mode, Hybrid search, Citation, Abstention, Hit rate, MRR, False abstention, Judge) are all in `GLOSSARY.md`; no term was renamed.
- No "project direction" wording remains in the README.
- The README names `data/eval-latest.json` only in the `make eval` command row (the file `make eval` writes) and to say the git-ignored latest-results file is never a source of figures; no figure comes from it.
- `git diff --check`: clean. A search of the tree for key-shaped strings (`gsk_`, `sk-…`, `OPENAI_API_KEY=<value>`) found only documentation text, no values; `git ls-files` lists no `.env` and nothing under `data/`.
- `git diff --name-only main...HEAD`, filtered for paths starting `src/`: no output, so there are no `src/` changes. The branch touches only `.scratch/` tickets and map, `GLOSSARY.md`, `README.md`, `docs/evidence/` and `tests/`.

## Criteria

| ID | Result | Evidence |
| --- | --- | --- |
| AC-1 | **Passed** (cold read by an agent following only the README; the user may repeat it) | Prerequisites, credentials location (`.env`, gitignored) and a Needs column stating which commands need a key or network are in the README. Followed cold from a fresh clone with a key in [issue 07](../../.scratch/incident-rag-phase4/issues/07-cold-read-readme-with-a-key.md): setup, `make test`, `make ingest` (idempotent on the second run), `make ask` and `make ui` all worked. Commands and settings are test-checked (`test_readme_make_targets_exist_in_the_makefile`, `test_readme_config_table_variables_are_read_by_src`, `test_env_example_variables_appear_in_the_readme`). |
| AC-2 | **Partial** | A Mermaid architecture diagram is in the README with the ingest flow, the per-question flow, CLI, UI and Eval as callers of the shared pipeline, and Local and Remote boundaries. `test_readme_architecture_diagram_is_mermaid_naming_the_components` checks presence and component names only. Ticket 02 parsed the syntax with the `mermaid` npm package. **The rendered diagram needs the user's review on GitHub.** |
| AC-3 | **Partial** | Three images are embedded under `## Screenshots` with captions and alt text: Ask answer (retrieval mode selector, answer, numbered source, latency and cost, Retrieved chunks with "Fused rank score"), an abstention, and the Eval results tab. `test_readme_images_have_alt_text_and_stay_small` checks alt text and size (15,363, 36,656 and 46,498 bytes, under 150 KB). I viewed all three images in this pass: they match the current UI and show no key or `.env` content. The Eval results image is a local retrieval-only run (hybrid MRR 0.953 in that run versus 0.933 in the committed record, which the caption states; the 0.953 is not in any committed record), so it shows no answer-level or judge rows. The user's review of the images is still needed. |
| AC-4 | Passed | `test_readme_evaluation_figures_match_the_committed_records` compares every marked figure with `eval/baselines/vector-baseline.json` and `eval/baselines/comparison-retrieval-only.json` (half-up rounding); the section reports the eval set size and composition (35: 15 factual, 10 cross-document, 10 unanswerable, hash prefix `e0525d2e`), the baseline, and the vector-versus-hybrid comparison, each naming its source. |
| AC-5 | **Partial** | The section "What was and was not measured" states: retrieval-only comparison, hybrid answer quality unmeasured, judge scores approximate with separate judge cost, hybrid MRR variance about 0.02, and a small sample (one question is 4 points of hit rate). It matches the Phase 2 acceptance report and ADR 0003 on a read-through by me; no test checks it. Needs the user's review. |
| AC-6 | **Partial** | "What failed" lists five failures, each with what was done, what remains and an evidence link. `test_readme_relative_links_and_images_exist` checks every link resolves. That the claims are accurate was checked against the cited files in ticket 04; the judgement of "real failures" is the user's. |
| AC-7 | **Partial** | A "Tradeoffs" table names gained and given up for six design choices, each with a source. Not machine-checkable; needs the user's review. |
| AC-8 | **Partial** | "Scaling further" opens with "None of this is built", marks every bullet "not built" and states the Phase 3 stretch goals were not attempted. Needs the user's review. |
| AC-9 | Passed | `tests/test_readme.py` (21 README checks and helper self-tests) passes: relative links and images resolve, every `make` target named exists in the Makefile, and every configuration-table variable is read by `src/` and every `.env.example` variable appears in the README. |
| AC-10 | Passed | Filtering `git diff --name-only main...HEAD` for paths starting `src/` gave no output; the branch touches only tickets, `GLOSSARY.md`, `README.md`, `docs/evidence/` and `tests/`. `make test`: 179 passed, mypy clean, offline with no credentials. |
| AC-11 | Passed | `git diff --check` clean; no key-shaped string or `.env` value in the tree; no `.env` or `data/` tracked; the three new images were viewed and show no secret, `.env` content or index content (only the short chunk excerpt the UI normally shows). |
| AC-12 | **Passed** | The map lists tickets 01 to 07; resolved tickets carry an Answer, ticked boxes and context pointers, enforced by `tests/test_project.py` (passes). Ticket 06's with-key box was closed by [issue 07](../../.scratch/incident-rag-phase4/issues/07-cold-read-readme-with-a-key.md). This report gives each criterion a result. |

## Needs the user

- Review the rendered Mermaid diagram on GitHub (AC-2) and the screenshots (AC-3).
- Review the "What was and was not measured", "What failed", "Tradeoffs" and "Scaling further" prose (AC-5 to AC-8).
- Approve before any merge to `main`; nothing has been pushed.
