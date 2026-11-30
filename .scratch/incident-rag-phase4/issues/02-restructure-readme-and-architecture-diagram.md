# 02: Restructure the README and add the architecture diagram

**What to build:** Reorganise the README into the spec's section order, add a short overview, prerequisites and a clone-to-first-answer setup, and add the Mermaid architecture diagram with the data-flow walkthrough. Keep existing accurate content (command and configuration tables, retrieval-mode explanation, fused-score note, corpus and discovery notes), moved rather than rewritten. Replace stale "project direction" wording with the actual state, including that Phase 3 was not attempted. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** resolved

- [x] The README opens with an overview and an example question, then Quick start with prerequisites, credentials location (gitignored `.env`) and which commands need a key or network.
- [x] The commands and configuration tables are complete and match the Makefile and the code (checks from 01).
- [x] A Mermaid diagram shows the ingest flow, the per-question flow, CLI, UI and eval as callers of the shared pipeline, and the local/remote boundary (only the question and retrieved excerpts leave the machine), using glossary terms.
- [x] The data-flow walkthrough sits next to the diagram and matches the current pipeline, including both retrieval modes.
- [x] The corpus and licensing section keeps ADR 0001's stance and the never-commit rule; corpus counts come from `make verify-corpus`.
- [x] The manual smoke test is current, and the stale project-direction text is gone.
- [x] The consistency checks for sections, links, `make` targets, environment variables and the diagram pass.

## Answer

Rewrote `README.md` into the spec's section order (Overview; Contents; Quick start; Commands; Configuration; Architecture with Data flow and Retrieval modes; Screenshots; Evaluation results; What failed; Tradeoffs; Scaling further; Corpus and licensing; Manual smoke test; Project status and further reading). Existing command and configuration tables, the retrieval-mode and fused-score text, and the corpus and discovery notes were moved, not rewritten; the Commands table gained a "Needs" column. No application code changed. Screenshots, Evaluation results, What failed, Tradeoffs and Scaling further are one-line stubs for tickets 05 and 03/04. The old hand-quoted evaluation paragraph was removed from the README (it is in git history at `c1c6e1f`) so that ticket 03 rewrites it from the committed records with figure markers.

Evidence per criterion:

- Overview and Quick start: the README opens with a three-sentence overview and an example question (the Cloudflare leap-second postmortem is in the manifest), then prerequisites (Python 3.11, uv, Groq key), clone-to-first-answer steps, "`make test` and `make ingest` need no API key", the gitignored `.env`, and a "Needs" column for key and network. Read-through of the rendered text.
- Tables complete and matching: `test_readme_make_targets_exist_in_the_makefile`, `test_readme_config_table_variables_are_read_by_src` and `test_env_example_variables_appear_in_the_readme` pass. Every Makefile target (`ingest`, `ask`, `ui`, `verify-corpus`, `discover-corpus`, `eval`, `test`, `hooks`) is in the Commands table.
- Diagram: a fenced Mermaid `flowchart` with the ingest flow, the per-question flow, CLI, UI and Eval as three callers of the shared pipeline, and Local and Remote subgraphs (only "question and retrieved excerpts only" crosses to the generation provider; publisher pages are download only). `test_readme_architecture_diagram_is_mermaid_naming_the_components` passes. Syntax was parsed with the `mermaid` npm package (`mermaid.parse` returned `flowchart-v2`; the scratch install was deleted). The rendered picture still needs the user's review on GitHub (AC-2).
- Data-flow walkthrough: "Data flow" and "Retrieval modes" sit directly under the diagram and describe ingest, index, retrieve (vector and hybrid), generate and cite-or-abstain per `src/incident_rag/pipeline.py`.
- Corpus and licensing: keeps ADR 0001's stance and the never-commit rule; the count (26 entries, 6 with a recorded license, 20 with unverified reuse terms) was taken from `make verify-corpus`, run offline, and the unverifiable "16 publishers" claim was dropped.
- Manual smoke test and stale text: steps kept and linked to `docs/agents/verification.md`; "Project direction" is replaced by "Project status and further reading" (Phases 1 and 2 done with the ticket 11 gap, Phase 3 not attempted, Phase 4 in progress).
- Consistency checks: `uv run pytest tests/test_readme.py` gives 20 passed and 1 failed; the one failure is `test_readme_evaluation_figures_match_the_committed_records` (no figure markers until ticket 03). `uv run mypy src tests` is clean; `git diff --check` is clean.
