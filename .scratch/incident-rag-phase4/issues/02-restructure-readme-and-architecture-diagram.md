# 02: Restructure the README and add the architecture diagram

**What to build:** Reorganise the README into the spec's section order, add a short overview, prerequisites and a clone-to-first-answer setup, and add the Mermaid architecture diagram with the data-flow walkthrough. Keep existing accurate content (command and configuration tables, retrieval-mode explanation, fused-score note, corpus and discovery notes), moved rather than rewritten. Replace stale "project direction" wording with the actual state, including that Phase 3 was not attempted. Bundle A.

**Blocked by:** 01: Add README consistency checks

**Status:** ready-for-agent

- [ ] The README opens with an overview and an example question, then Quick start with prerequisites, credentials location (gitignored `.env`) and which commands need a key or network.
- [ ] The commands and configuration tables are complete and match the Makefile and the code (checks from 01).
- [ ] A Mermaid diagram shows the ingest flow, the per-question flow, CLI, UI and eval as callers of the shared pipeline, and the local/remote boundary (only the question and retrieved excerpts leave the machine), using glossary terms.
- [ ] The data-flow walkthrough sits next to the diagram and matches the current pipeline, including both retrieval modes.
- [ ] The corpus and licensing section keeps ADR 0001's stance and the never-commit rule; corpus counts come from `make verify-corpus`.
- [ ] The manual smoke test is current, and the stale project-direction text is gone.
- [ ] The consistency checks for sections, links, `make` targets, environment variables and the diagram pass.
